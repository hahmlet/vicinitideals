"""Runs Factory-Sim jobs on a lent machine while FLATS is not using it (FOLLOWUPS 529).

One per machine, as the unprivileged `factory` user inside its own systemd service: lowest CPU
priority, hard memory cap, own Python. It takes jobs from the queue (q.py), gives each its own
copy of the job's commit and its own cgroup, and stops them all within seconds when a FLATS
scan's slots appear here. If it cannot tell whether a scan is on, it does not run. A stopped
job goes back to the queue with the reason written on the attempt. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(os.environ.get("FACTORY_ROOT", "/srv/factory"))
LOOK_S = 5.0
BEAT_S = 60.0
ASK_S = 15.0
QUIET_S = 60.0  # FLATS must have been gone this long before a job starts
RAY_OWN = ("ray::DashboardAgent", "ray::RuntimeEnvAgent")
FLATS_BIG_MB = 400  # a root process this big that is not Ray's own machinery is FLATS work


def processes() -> list[tuple[int, int, str]]:
    """(uid, resident MB, command) of every process on the machine."""
    got = []
    page = os.sysconf("SC_PAGE_SIZE") / 1e6
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
                rss = int((p / "statm").read_text().split()[1]) * page
                got.append((p.stat().st_uid, int(rss), cmd.strip()))
            except (OSError, IndexError, ValueError):
                continue  # it ended while we looked
    return got


def flats_here(procs: list[tuple[int, int, str]]) -> str | None:
    """Why Factory must keep off this machine now, or None."""
    if not any("raylet/raylet" in cmd for _, _, cmd in procs):
        return "cannot tell: the FLATS pool service is not running here"
    for uid, mb, cmd in procs:
        if cmd.startswith("ray::") and not cmd.startswith(RAY_OWN):
            return "a FLATS scan is using this machine"
        if uid == 0 and mb > FLATS_BIG_MB and "raylet" not in cmd:
            return "a FLATS job is using this machine"
    return None


class Queue:
    def __init__(self, host: str | None):
        self.host = host  # None: the queue is on this machine
        self.ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host] if host else []

    def ask(self, *args: object, data: str = "") -> str:
        cmd = [*self.ssh, f"{ROOT}/bin/python", f"{ROOT}/bin/q.py", *map(str, args)]
        r = subprocess.run(cmd, input=data, capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise OSError(r.stderr.strip()[-300:] or f"queue answered {r.returncode}")
        return r.stdout.strip()

    def fetch(self, name: str) -> Path:
        """The snapshot of a commit, copied here once."""
        here = ROOT / "commits" / name
        if not here.exists():
            here.parent.mkdir(exist_ok=True)
            spare = here.with_suffix(".part")
            src = f"{self.host}:{here}"
            subprocess.run(["scp", "-q", "-o", "BatchMode=yes", src, spare], check=True, timeout=300)
            os.replace(spare, here)
        return here

    def deliver(self, folder: Path, job_id: str) -> None:
        if self.host:
            dest = f"{self.host}:{ROOT}/jobs/{job_id}/"
            subprocess.run(["rsync", "-a", str(folder), dest], check=True, timeout=1800)


def cgroup() -> Path:
    """This service's own cgroup, with the runner moved to a leaf so jobs can have theirs."""
    base = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().split("::")[1].strip()[1:]
    if base.name == "runner":
        return base.parent
    (base / "runner").mkdir(exist_ok=True)
    (base / "runner/cgroup.procs").write_text(str(os.getpid()))
    (base / "cgroup.subtree_control").write_text("+cpu +memory")
    return base


def as_checkout(tree: Path, note: Path, sha: str) -> None:
    """Make the snapshot a checkout of its one commit, with no history. The commit's own number
    comes out only if every file is exactly as committed, so this also proves the copy."""

    def git(*args: str, data: bytes | None = None) -> str:
        cmd = ["git", "-c", "core.autocrlf=false", *args]
        r = subprocess.run(cmd, cwd=tree, input=data, capture_output=True, check=True)
        return r.stdout.decode().strip()

    git("init", "-q")
    git("add", "-A", "-f")
    text = note.read_bytes()
    want = text.split(b"\n", 1)[0].decode().removeprefix("tree ")
    if (got := git("write-tree")) != want:
        raise OSError(f"the snapshot is not commit {sha}: tree {got}, not {want}")
    git("hash-object", "-t", "commit", "-w", "--stdin", data=text)
    (tree / ".git/shallow").write_text(sha + "\n")
    git("update-ref", "--no-deref", "HEAD", sha)
    if git("rev-parse", "HEAD") != sha or git("status", "--porcelain"):
        raise OSError(f"the snapshot is not a clean commit {sha}")


def environment(tree: Path) -> Path:
    """The packages the commit's uv.lock names, installed once per lock file."""
    lock = (tree / "uv.lock").read_bytes()
    env = ROOT / "venvs" / hashlib.sha256(lock).hexdigest()[:16]
    if not (env / "ready").exists():
        settings = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(env)}
        python = str((ROOT / "bin/python").resolve())
        cmd = [f"{ROOT}/bin/uv", "sync", "-q", "--frozen", "--no-install-project", "-p", python]
        subprocess.run(cmd, cwd=tree, env=settings, check=True, timeout=1200)
        (env / "ready").touch()
    return env


class Running:
    def __init__(self, job: dict, queue: Queue, groups: Path):
        self.job, self.n = job, len(job["attempts"])
        self.cores, self.mem = job["cores"], job["mem_gb"]
        self.work = ROOT / "work" / f"{job['id']}-{self.n}"
        self.out = ROOT / "jobs" / job["id"] / f"attempt-{self.n}"
        self.beat = time.time()
        self.group = groups / f"job-{job['id']}-{self.n}"
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir(parents=True)
        self.out.mkdir(parents=True, exist_ok=True)
        with tarfile.open(queue.fetch(job["commit"] + ".tar")) as t:
            t.extractall(self.work, filter="data")
        as_checkout(self.work, queue.fetch(job["commit"] + ".commit"), job["commit"])
        env = environment(self.work)
        self.group.mkdir()
        (self.group / "cpu.max").write_text(f"{int(self.cores * 100000)} 100000")
        (self.group / "memory.max").write_text(str(int(self.mem * 1e9)))
        joins = str(self.group / "cgroup.procs")

        def join() -> None:
            with open(joins, "w") as f:
                f.write("0")

        settings = {
            "PATH": f"{env}/bin:/usr/local/bin:/usr/bin:/bin",
            "HOME": str(ROOT / "home"),
            "LANG": "C.UTF-8",
            "PYTHONPATH": str(self.work / "src"),
            "FREECADCMD": "/usr/local/bin/freecadcmd",  # tools.sh puts it there
            "FACTORY_OUT": str(self.out),
            "FACTORY_COMMIT": job["commit"],
            "FACTORY_CORES": str(int(self.cores)),
        }
        with (self.out / "log.txt").open("w") as log:
            self.p = subprocess.Popen(
                ["bash", "-c", job["command"]], cwd=self.work, env=settings, stdin=subprocess.DEVNULL,
                stdout=log, stderr=log, preexec_fn=join, start_new_session=True,
            )  # fmt: skip

    def figures(self) -> dict:
        def number(name: str, key: str) -> int:
            for line in (self.group / name).read_text().splitlines():
                if line.startswith(key + " "):
                    return int(line.split()[1])
            return 0

        return {
            "cpu_hours": round(number("cpu.stat", "usage_usec") / 3.6e9, 4),
            "peak_gb": round(int((self.group / "memory.peak").read_text()) / 1e9, 2),
            "memory_kills": number("memory.events", "oom_kill"),
        }

    def finish(self, queue: Queue, why: str | None) -> None:
        """why: set when we stopped it. Everything the job started dies with its cgroup."""
        (self.group / "cgroup.kill").write_text("1")
        code = self.p.wait()
        got = self.figures()
        if why:
            got["outcome"] = f"stopped: {why}"
        else:
            got["outcome"] = "done" if code == 0 and not got["memory_kills"] else "failed"
            got["exit"] = code
        (self.out / "result.json").write_text(json.dumps(got, indent=1))
        for _ in range(50):
            try:
                self.group.rmdir()
                break
            except OSError:
                time.sleep(0.1)
        queue.deliver(self.out, self.job["id"])
        queue.ask("end", self.job["id"], self.n, data=json.dumps(got))
        shutil.rmtree(self.work, ignore_errors=True)
        say(f"{self.job['id']} attempt {self.n}: {got}")


def say(text: str) -> None:
    print(text, flush=True)


def main() -> None:
    cfg = json.loads((ROOT / "etc/machine.json").read_text())
    queue, groups = Queue(cfg["queue"]), cgroup()
    running: list[Running] = []
    owed: list[tuple[Running, str | None]] = []  # ended, but the queue could not be told yet
    clear_since, asked, last = None, 0.0, ""
    while True:
        now = time.time()
        why = flats_here(processes()) if cfg["yields"] else None
        if (ROOT / "etc/pause").exists():
            why = why or "paused by hand"
        clear_since = None if why else (clear_since or now)
        if (why or "clear") != last:
            say(f"state: {why or 'clear'}")
            last = why or "clear"
        for r in list(running):
            stop = why
            if not stop and r.p.poll() is None and now - r.beat > BEAT_S:
                r.beat = now
                try:
                    if queue.ask("beat", r.job["id"], r.n) == "stop":
                        stop = "no longer wanted"
                except (OSError, subprocess.SubprocessError) as e:
                    say(f"queue not reached: {e}")
            if stop:
                (r.group / "cgroup.kill").write_text("1")  # first free the machine, then report
            if stop or r.p.poll() is not None:
                running.remove(r)
                owed.append((r, stop))
        for r, stop in list(owed):
            try:
                if r.group.exists():
                    r.finish(queue, stop)
                else:
                    result = (r.out / "result.json").read_text()
                    queue.deliver(r.out, r.job["id"])
                    queue.ask("end", r.job["id"], r.n, data=result)
                owed.remove((r, stop))
            except (OSError, subprocess.SubprocessError) as e:
                say(f"{r.job['id']} not reported yet: {e}")
        if clear_since and now - clear_since >= QUIET_S and now - asked >= ASK_S:
            asked = now
            cores = cfg["cores"] - sum(r.cores for r in running)
            mem = cfg["mem_gb"] - sum(r.mem for r in running)
            job = None
            try:
                got = queue.ask("claim", cfg["name"], cores, mem, cfg["cores"], cfg["mem_gb"])
                job = json.loads(got)
                if job:
                    say(f"{job['id']}: {job['command']}")
                    running.append(Running(job, queue, groups))
                    asked = 0.0  # there may be room for another
            except (OSError, subprocess.SubprocessError, tarfile.TarError) as e:
                say(f"could not start: {e}")
                if job:
                    bad = json.dumps({"outcome": "failed", "error": f"could not start: {e}"[:500]})
                    queue.ask("end", job["id"], len(job["attempts"]), data=bad)
        time.sleep(LOOK_S)


if __name__ == "__main__":
    sys.exit(main())
