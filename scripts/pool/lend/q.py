"""The Factory-Sim job queue (FOLLOWUPS 529, docs/ops/factory-helpers.md).

Runs on the machine that keeps the queue, as the unprivileged `factory` user. One folder per
job under ROOT/jobs, its state in job.json; every change is made under one lock. Standard
library only. FLATS has its own queue; the two never share one.

    q.py add            (job as JSON on stdin; prints the id)
    q.py claim MACHINE CORES MEM_GB MAX_CORES MAX_MEM_GB   (free now, then the most it ever has)
    q.py beat ID ATTEMPT                 (prints go, or stop when the attempt is no longer wanted)
    q.py end ID ATTEMPT                  (outcome as JSON on stdin)
    q.py list | show ID | cancel ID
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.environ.get("FACTORY_ROOT", "/srv/factory"))
RANK = {"urgent": 0, "normal": 1, "background": 2}
DAY = 86400.0
LOST_S = 600.0  # no word from the machine for this long: the attempt is written off
ENDED = ("done", "failed", "cancelled")


@contextmanager
def locked():
    (ROOT / "jobs").mkdir(parents=True, exist_ok=True)
    with (ROOT / "jobs/queue.lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def path(job_id: str) -> Path:
    if not re.fullmatch(r"[0-9]+(-[0-9]+)*", job_id):
        raise SystemExit(f"not a job id: {job_id}")
    return ROOT / "jobs" / job_id / "job.json"


def load(job_id: str) -> dict:
    return json.loads(path(job_id).read_text("utf-8"))


def save(job: dict) -> None:
    p = path(job["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    spare = p.with_suffix(".new")
    spare.write_text(json.dumps(job, indent=1), "utf-8")
    os.replace(spare, p)


def everything() -> list[dict]:
    return [json.loads(p.read_text("utf-8")) for p in sorted((ROOT / "jobs").glob("*/job.json"))]


def rank(job: dict, now: float) -> tuple:
    r = RANK[job["priority"]]
    if r == RANK["background"] and now - job["added"] > DAY:
        r = RANK["normal"]  # background work waiting over a day moves up
    return (r, job["added"], job["id"])


def add(job: dict, now: float) -> str:
    if job["priority"] not in RANK:
        raise SystemExit(f"priority is one of {list(RANK)}")
    if not (job["cores"] > 0 and job["mem_gb"] > 0 and job["command"] and job["commit"]):
        raise SystemExit("a job needs commit, command, cores and mem_gb")
    if not re.fullmatch(r"[0-9a-f]{40}", job["commit"]):  # it names files here and in copies
        raise SystemExit("commit is the full 40-letter number")
    stamp = time.strftime("%m%d-%H%M%S", time.gmtime(now))
    n = 0
    while path(f"{stamp}-{n}").exists():
        n += 1
    job = {**job, "id": f"{stamp}-{n}", "added": now, "state": "queued", "attempts": []}
    save(job)
    return job["id"]


def write_off_lost(jobs: list[dict], now: float) -> None:
    for j in jobs:
        if j["state"] == "running" and now - j["attempts"][-1]["beat"] > LOST_S:
            j["attempts"][-1].update(outcome="lost contact with the machine", ended=now)
            j["state"] = "queued"
            save(j)


def claim(machine: str, cores: float, mem_gb: float, now: float) -> dict | None:
    """The first job in order this machine could ever take; held for it if it does not fit yet."""
    jobs = everything()
    write_off_lost(jobs, now)
    for j in sorted((j for j in jobs if j["state"] == "queued"), key=lambda j: rank(j, now)):
        if j["machines"] and machine not in j["machines"]:
            continue
        if j["cores"] > cores or j["mem_gb"] > mem_gb:
            if j["cores"] > MACHINE_MAX[0] or j["mem_gb"] > MACHINE_MAX[1]:
                continue  # never fits here
            return None  # its turn: nothing behind it overtakes
        j["state"] = "running"
        j["attempts"].append({"machine": machine, "started": now, "beat": now, "outcome": None})
        save(j)
        return j
    return None


MACHINE_MAX = (float("inf"), float("inf"))


def current(job: dict, attempt: int) -> bool:
    return job["state"] == "running" and len(job["attempts"]) == attempt


def beat(job_id: str, attempt: int, now: float) -> str:
    j = load(job_id)
    if not current(j, attempt):
        return "stop"
    j["attempts"][-1]["beat"] = now
    save(j)
    return "go"


def end(job_id: str, attempt: int, result: dict, now: float) -> str:
    """result: outcome 'done' or 'failed' ends the job; 'stopped: ...' puts it back in the queue."""
    j = load(job_id)
    if not current(j, attempt):
        return "ignored"
    j["attempts"][-1].update(result, ended=now)
    j["state"] = result["outcome"] if result["outcome"] in ENDED else "queued"
    save(j)
    return j["state"]


def main(argv: list[str]) -> None:
    global MACHINE_MAX
    now = time.time()
    op, *rest = argv
    with locked():
        if op == "add":
            print(add(json.load(sys.stdin), now))
        elif op == "claim":
            MACHINE_MAX = (float(rest[3]), float(rest[4]))
            print(json.dumps(claim(rest[0], float(rest[1]), float(rest[2]), now)))
        elif op == "beat":
            print(beat(rest[0], int(rest[1]), now))
        elif op == "end":
            print(end(rest[0], int(rest[1]), json.load(sys.stdin), now))
        elif op == "list":
            jobs = everything()
            write_off_lost(jobs, now)
            print(json.dumps(sorted(jobs, key=lambda j: rank(j, now))))
        elif op == "show":
            print(json.dumps(load(rest[0]), indent=1))
        elif op == "cancel":
            j = load(rest[0])
            if j["state"] not in ENDED:
                j["state"] = "cancelled"
                save(j)
            print(j["state"])
        else:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
