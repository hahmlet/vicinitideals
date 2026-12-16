"""Writes down, every 5 s, a pool machine's free memory and what each screener holds.

Runs on each machine of the pool beside the scan, which knows nothing of it (it
only reads ``/proc``); a line is written only while screeners are up. The lines
are what ``replay_memory.py`` plays back (FOLLOWUPS 277). Standard library only.

    systemd-run --unit=flats-memlog -p Restart=always -p Nice=15 python3 memlog.py

Each line: ``t`` (unix time), ``total``, ``avail``, ``free`` and ``swap`` (used)
in MB, and ``w``, one ``[pid, own MB, resident MB, 1 if screening]`` per worker.
"""

from __future__ import annotations

import json
import os
import time

OUT = os.environ.get("POOL_MEMLOG_DIR", "/root/pool_mem")
EVERY = 5.0


def meminfo() -> dict[str, int]:
    got = {}
    with open("/proc/meminfo", encoding="utf-8") as fh:
        for line in fh:
            key, value = line.split(":")
            got[key] = int(value.split()[0]) // 1024
    return got


def screeners() -> list[list[int]]:
    out = []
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
            out.append([int(pid), int(status["RssAnon"]) // 1024, int(status["VmRSS"]) // 1024,
                        int(b".screen" in command)])
        except (OSError, KeyError, IndexError):
            continue
    return out


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{os.uname().nodename}.jsonl")
    while True:
        began = time.time()
        workers = screeners()
        if workers:
            m = meminfo()
            line = {"t": round(began, 1), "total": m["MemTotal"], "avail": m["MemAvailable"], "free": m["MemFree"],
                    "swap": m["SwapTotal"] - m["SwapFree"], "w": workers}
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line) + "\n")
        time.sleep(max(0.5, EVERY - (time.time() - began)))


if __name__ == "__main__":
    main()
