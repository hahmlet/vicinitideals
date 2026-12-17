"""Writes down, every second, a pool machine's free memory and what each screener holds.

Runs on each machine of the pool beside the scan, which knows nothing of it (it
only reads ``/proc``); a line is written only while screeners are up. The lines
are what ``replay_memory.py`` plays back (FOLLOWUPS 277). Standard library only.

    systemd-run --unit=flats-memlog -p Restart=always -p Nice=15 python3 memlog.py

Each line: ``t`` (unix time), ``total``, ``avail``, ``free`` and ``swap`` (used)
in MB, and ``w``, one ``[pid, own MB, resident MB, 1 if working]`` per worker.
Working is read from the CPU it used since the last line, never from its process
title: a memory-meter call resets the title mid-batch.
"""

from __future__ import annotations

import json
import os
import time

OUT = os.environ.get("POOL_MEMLOG_DIR", "/root/pool_mem")
EVERY = 1.0  # memory was seen to fall 2 GB in 5 s (rel20)
#: Below this share of one CPU since the last reading, a worker is waiting.
WORKING_SHARE = 0.25


def meminfo() -> dict[str, int]:
    got = {}
    with open("/proc/meminfo", encoding="utf-8") as fh:
        for line in fh:
            key, value = line.split(":")
            got[key] = int(value.split()[0]) // 1024
    return got


def working(pid: int, ticks: int, now: float, seen: dict[int, tuple[int, float]], hz: int = 100) -> bool:
    """Whether ``pid`` used its CPU since ``seen`` last heard of it (a new one is taken as working)."""
    before = seen.get(pid)
    seen[pid] = (ticks, now)
    if before is None:
        return True
    return (ticks - before[0]) / hz >= WORKING_SHARE * max(now - before[1], 0.001)


def screeners(seen: dict[int, tuple[int, float]]) -> list[list[int]]:
    out = []
    hz = os.sysconf("SC_CLK_TCK")
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                command = fh.read()
            if not command.startswith(b"ray::_Screener"):
                continue
            with open(f"/proc/{pid}/status", encoding="utf-8") as fh:
                status = {x.split(":")[0]: x.split()[1] for x in fh if x.startswith(("VmRSS", "RssAnon"))}
            with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
                after = fh.read().rsplit(")", 1)[1].split()
            ticks = int(after[11]) + int(after[12])  # utime + stime
            out.append([int(pid), int(status["RssAnon"]) // 1024, int(status["VmRSS"]) // 1024,
                        int(working(int(pid), ticks, time.monotonic(), seen, hz))])
        except (OSError, KeyError, IndexError, ValueError):
            continue
    for gone in seen.keys() - {w[0] for w in out}:
        del seen[gone]
    return out


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{os.uname().nodename}.jsonl")
    seen: dict[int, tuple[int, float]] = {}
    while True:
        began = time.time()
        workers = screeners(seen)
        if workers:
            m = meminfo()
            line = {"t": round(began, 1), "total": m["MemTotal"], "avail": m["MemAvailable"], "free": m["MemFree"],
                    "swap": m["SwapTotal"] - m["SwapFree"], "w": workers}
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line) + "\n")
        time.sleep(max(0.5, EVERY - (time.time() - began)))


if __name__ == "__main__":
    main()
