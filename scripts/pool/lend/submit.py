"""Send Factory-Sim jobs to the lent machines, from the PC (docs/ops/factory-helpers.md).

    python submit.py add --repo PATH --commit REF [--cores 6] [--mem 4] [--priority normal]
                         [--on treehouse] [--name TEXT] -- COMMAND
    python submit.py list | show ID | log ID | cancel ID
    python submit.py get ID FOLDER       copy a job's attempts (logs, results, output files)

COMMAND runs in a fresh copy of that commit, with `python` being 3.13.11 and the packages of its
uv.lock, and src/ importable. It writes what should come back to $FACTORY_OUT. Only committed
files are sent. The queue's address is the ssh alias `factory-queue` in ~/.ssh/config.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HOST = "factory-queue"
ROOT = "/srv/factory"


def ssh(command: str, data: bytes = b"") -> bytes:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", HOST, command], input=data, capture_output=True)
    if r.returncode:
        raise SystemExit(r.stderr.decode("utf-8", "replace").strip() or f"ssh: {r.returncode}")
    return r.stdout


def q(args: str, data: bytes = b"") -> str:
    return ssh(f"{ROOT}/bin/python {ROOT}/bin/q.py {args}", data).decode("utf-8").strip()


def send_commit(repo: str, ref: str) -> str:
    git = ["git", "-C", repo, "-c", "core.autocrlf=false"]  # files as committed, not Windows' copies
    sha = subprocess.run(
        [*git, "rev-parse", "--verify", f"{ref}^{{commit}}"], check=True, capture_output=True, text=True
    ).stdout.strip()
    at = f"{ROOT}/commits/{sha}.tar"
    if ssh(f"test -s {at} && echo yes || echo no").strip() == b"no":
        tar = subprocess.run([*git, "archive", "--format=tar", sha], check=True, capture_output=True)
        note = subprocess.run([*git, "cat-file", "commit", sha], check=True, capture_output=True)
        made = f"{ROOT}/commits/{sha}.commit"
        ssh(f"umask 077; cat > {made}.$$ && mv {made}.$$ {made}", note.stdout)
        ssh(f"umask 077; cat > {at}.$$ && mv {at}.$$ {at}", tar.stdout)
    return sha


def job_id(text: str) -> str:
    """A job's number, and nothing else: it goes into a command on the other machine."""
    if not re.fullmatch(r"[0-9]+(-[0-9]+)*", text):
        raise argparse.ArgumentTypeError(f"not a job number: {text!r}")
    return text


def line(j: dict) -> str:
    last = j["attempts"][-1] if j["attempts"] else {}
    if last:
        mins = ((last.get("ended") or time.time()) - last["started"]) / 60
        where = f"{last['machine']} {mins:.0f} min, try {len(j['attempts'])}: "
        where += last["outcome"] or "going"
        if "cpu_hours" in last:
            where += f", {last['cpu_hours']} CPU-hours, {last['peak_gb']} GB"
    else:
        where = "waiting"
    name = j.get("name") or j["command"][:50]
    return f"{j['id']}  {j['state']:9} {j['priority']:10} {j['commit'][:8]}  {name}  [{where}]"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="op", required=True)
    a = sub.add_parser("add")
    a.add_argument("--repo", default=".")
    a.add_argument("--commit", required=True)
    a.add_argument("--cores", type=float, default=6)
    a.add_argument("--mem", type=float, default=4)
    a.add_argument("--priority", default="normal", choices=("urgent", "normal", "background"))
    a.add_argument("--on", action="append", default=[], help="only this machine; may repeat")
    a.add_argument("--name", default="")
    a.add_argument("command", nargs="+")
    sub.add_parser("list")
    for op in ("show", "log", "cancel"):
        sub.add_parser(op).add_argument("id", type=job_id)
    g = sub.add_parser("get")
    g.add_argument("id", type=job_id)
    g.add_argument("folder")
    o = ap.parse_args()
    if o.op == "add":
        job = {
            "commit": send_commit(o.repo, o.commit), "command": " ".join(o.command),
            "cores": o.cores, "mem_gb": o.mem, "priority": o.priority, "machines": o.on,
            "name": o.name,
        }  # fmt: skip
        print(q("add", json.dumps(job).encode()))
    elif o.op == "list":
        for j in json.loads(q("list")):
            print(line(j))
    elif o.op == "log":
        j = json.loads(q(f"show {o.id}"))
        at = f"{ROOT}/jobs/{job_id(j['id'])}/attempt-{len(j['attempts'])}/log.txt"
        text = ssh(f"test -f {at} && tail -n 60 {at} || true").decode("utf-8", "replace")
        sys.stdout.write(text or f"nothing back yet from {line(j)}\n")
    elif o.op == "get":
        j = json.loads(q(f"show {o.id}"))
        Path(o.folder).mkdir(parents=True, exist_ok=True)
        subprocess.run(["scp", "-q", "-r", f"{HOST}:{ROOT}/jobs/{job_id(j['id'])}", o.folder], check=True)
        print(line(j))
    else:
        print(q(f"{o.op} {o.id}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
