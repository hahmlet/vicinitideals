"""Would the pool's memory rule have changed a scan? (FOLLOWUPS 277)

Plays the memory each machine recorded during a scan (``memlog.py``) through the
rule the pool uses (:class:`flats.ingest.pool.MemoryWatch`) and says, per machine:

- each dip under the reserve: how long, how deep, and whether the rule would have
  acted in it, with how much still free and how long before the machine reached
  the line where Ray kills;
- workers that vanished within a minute of that line (Ray's kills);
- the memory left idle: how many more workers of the size then running would have
  fitted above the reserve, up to the machine's cores.

The record is of a scan the rule did not touch, so after the first act of a dip
the rest of it is what happened without the rule, not with it.

    python scripts/pool/replay_memory.py /root/pool_mem --cores lot-analysis=14 --since 2026-12-16T10:00
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from flats.ingest.pool import MACHINE_RESERVE_GB, RAY_KILL_SHARE, MemoryWatch

#: Readings further apart than this, in seconds, are two sittings.
GAP_SECONDS = 60.0


def read(path: Path, since: float = 0.0, until: float = float("inf")) -> list[dict[str, Any]]:
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # cut short by a restart
        if isinstance(row, dict) and since <= row.get("t", 0.0) <= until:
            out.append(row)
    return out


def replay(readings: Sequence[Mapping[str, Any]], *, cores: int | None = None, reserve: float = MACHINE_RESERVE_GB,
           patience: float | None = None, all_working: bool = False) -> dict[str, Any]:
    """What the rule would have done with one machine's readings.

    ``all_working`` takes every recorded worker as working: records made before
    2026-12-17 read that off the process title, which says 0 of them."""
    if not readings:
        return {"readings": 0}
    if all_working:
        readings = [{**r, "w": [[*w[:3], 1] for w in r["w"]]} for r in readings]
    total = readings[0]["total"] / 1024
    line = RAY_KILL_SHARE * total
    watch = MemoryWatch(total_gb=total, reserve_gb=reserve)
    if patience is not None:
        watch.patience = patience
    dips: list[dict[str, Any]] = []
    dip: dict[str, Any] | None = None
    killed = 0
    spare: list[int] = []
    busy_counts: list[int] = []
    fall = 0.0
    near_line = float("-inf")
    before: Mapping[str, Any] | None = None
    for row in readings:
        t, free = row["t"], row["avail"] / 1024
        if before is not None and t - before["t"] > GAP_SECONDS:
            before, dip = None, None
            watch.since = None
        acts = watch.see(free, t)
        if free <= line + 0.1:
            near_line = t
        if before is not None:
            fall = max(fall, (before["avail"] / 1024 - free) / max(t - before["t"], 1.0))
            gone = {w[0] for w in before["w"]} - {w[0] for w in row["w"]}
            if gone and t - near_line <= GAP_SECONDS:
                killed += len(gone)
        if free < reserve:
            if dip is None:
                dip = {"at": t, "seconds": 0.0, "lowest_gb": free, "acted_at_gb": None, "line_after": None}
                dips.append(dip)
            dip["seconds"] = t - dip["at"]
            dip["lowest_gb"] = min(dip["lowest_gb"], free)
            if acts and dip["acted_at_gb"] is None and sum(1 for w in row["w"] if w[3]) > 1:
                dip["acted_at_gb"], dip["acted"] = free, t
            if free <= line and dip["acted_at_gb"] is not None and dip["line_after"] is None:
                dip["line_after"] = t - dip["acted"]
        else:
            dip = None
        if acts:
            watch.acted(t)
        working = [w[1] / 1024 for w in row["w"] if w[3]]
        busy_counts.append(len(working))
        if working:
            size = max(statistics.mean(working), 0.5)
            more = int(max(0.0, free - reserve) // size)
            spare.append(min(more, max(0, cores - len(working))) if cores else more)
        before = row
    acted = [d for d in dips if d["acted_at_gb"] is not None]
    return {
        "readings": len(readings),
        "hours": round(sum(min(b["t"] - a["t"], GAP_SECONDS) for a, b in zip(readings, readings[1:], strict=False)) / 3600, 2),
        "total_gb": round(total, 1),
        "lowest_free_gb": round(min(r["avail"] for r in readings) / 1024, 2),
        "median_free_gb": round(statistics.median(r["avail"] for r in readings) / 1024, 2),
        "fastest_fall_gb_per_s": round(fall, 3),
        "dips": len(dips),
        "dips_the_rule_lets_pass": len(dips) - len(acted),
        "dips_the_rule_acts_in": len(acted),
        "reached_rays_line": sum(1 for d in dips if d["lowest_gb"] <= line),
        "reached_it_before_the_rule_acted": sum(1 for d in dips if d["lowest_gb"] <= line and d["line_after"] is None),
        "workers_gone_near_the_line": killed,
        "mean_workers_busy": round(statistics.mean(busy_counts), 2),
        "mean_more_that_would_fit": round(statistics.mean(spare), 2) if spare else None,
        "detail": [{k: round(v, 2) if isinstance(v, float) else v for k, v in d.items() if k != "acted"} for d in acted],
    }


def main(argv: Iterable[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("where", type=Path, help="the directory of <machine>.jsonl files, one per machine")
    ap.add_argument("--cores", action="append", default=[], metavar="HOST=N", help="cores a machine could lend")
    ap.add_argument("--since", type=datetime.fromisoformat, help="local time the scan began")
    ap.add_argument("--until", type=datetime.fromisoformat)
    ap.add_argument("--reserve", type=float, default=MACHINE_RESERVE_GB)
    ap.add_argument("--patience", type=float)
    ap.add_argument("--all-working", action="store_true", help="for records made before 2026-12-17")
    args = ap.parse_args(list(argv) if argv is not None else None)
    cores = {k: int(v) for k, _, v in (x.partition("=") for x in args.cores)}
    since = args.since.timestamp() if args.since else 0.0
    until = args.until.timestamp() if args.until else float("inf")
    for path in sorted(args.where.glob("*.jsonl")):
        got = replay(read(path, since, until), cores=cores.get(path.stem), reserve=args.reserve, patience=args.patience,
                     all_working=args.all_working)
        print(json.dumps({"machine": path.stem, **got}, indent=1))


if __name__ == "__main__":
    main()
