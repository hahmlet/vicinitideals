"""A scan's work and its finish, for compute.ketch.media (FOLLOWUPS 286).

A scan's progress is counted in work, not lots: the bridge deals the
costliest lots first, so on rel20 79% of the lots done was 93% of the work
(2026-12-17), and a finish guessed from lots or batches done per hour was a
day too gloomy early on.

A lot's work is what it cost the last time any run screened it -- the
standing lot times (``flats.ingest.batch.LotTimes``, one table that outlives
run folders) -- times the cost ratio: what this run's lots have taken (its
own book, ``<cache>/book.parquet``) over what the same lots took last time.
The ratio is read on the lots done most recently (those of the last hour,
and at least :data:`RATIO_MIN_LOTS`; 1.0 until that many are done): it is
not one number across a run (rel20 against rel19, 2026-12-17: 2.38 on the
lots that took over 20 s, 1.4 on those under 5 s, 1.26 on the last 5,000
done), and the lots left are the cheapest, like the latest done. Read over
the same lots as the pace, the finish is the work left in last-time seconds
over the last-time seconds done per hour, whatever this run's clock says. A
lot the table does not hold is estimated from its area, as the bridge does.
A lot this run has done counts what it took.

- work total, done and left, in work-hours;
- the pace: work-hours done per hour over the last hour (and the last
  :data:`SHORT_WINDOW` seconds), from when each part was written;
- the finish: work left over the pace, with a range.

Run on 137 with the bridge's own Python (pandas and pyarrow), by the
dashboard every few minutes::

    python forecast.py --out OUT --cache CACHE --s4 S4_LOTS [--tlid-file LIST]
        [--lot-times TABLE] [--to-screen N] [--state STATE.json]

and prints one JSON object. Reading only. ``--state`` keeps which lots each
part holds, so a refresh reads only the parts written since.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

#: The bridge's estimate of a lot no table holds (flats.ingest.batch.cost):
#: seconds = SECONDS_FLOOR + SECONDS_PER_ACRE * acres.
SECONDS_FLOOR = 0.3
SECONDS_PER_ACRE = 10.0
SQFT_PER_ACRE = 43_560.0
#: A lot whose area moved by more than this share is a new lot (batch.BOOK_AREA_TOLERANCE).
AREA_TOLERANCE = 0.02

#: Lots done, held by both the run's book and the standing table, before the
#: cost ratio is measured rather than taken as 1.0.
RATIO_MIN_LOTS = 2000
#: The pace is read over the last hour, and over this shorter window for the range.
WINDOW = 3600.0
SHORT_WINDOW = 1200.0
#: A pace read over less than this (a run just started) is not given.
MIN_WINDOW = 600.0
#: The finish's range: the work left this much under and over, at the faster
#: and slower of the two paces. A sum of past lot times strays 7-11% over
#: 500-5,000 lots and 2% over 50,000 (rel19 -> rel20), but the ratio drifts
#: as the lots get cheaper, and the last chunks leave slots idle: wider late.
SPREAD_LOW = 0.10
SPREAD_HIGH = 0.20
#: ... and the run's last chunks, which leave slots idle, add up to this, in seconds.
TAIL_SECONDS = 900.0

Times = Mapping[str, tuple[float, float]]  # TLID -> (acres, seconds)


def _same_lot(a: float, b: float) -> bool:
    return abs(a - b) <= AREA_TOLERANCE * max(a, b)


def _held(times: Times, tlid: str, acres: float) -> float | None:
    got = times.get(tlid)
    return got[1] if got is not None and _same_lot(got[0], acres) else None


def estimate(
    listed: Iterable[tuple[str, float]],
    standing: Times,
    own: Times,
    done_at: Mapping[str, float],
    now: float,
    to_screen: int | None = None,
) -> dict[str, Any]:
    """The work of a scan's ``listed`` lots (TLID, acres) and its finish.

    ``done_at`` is when each lot done was written (its part's time);
    ``own`` the run's book; ``to_screen``, the lots the bridge said it
    screens, when it has said (lots the answer cache held are not screened,
    and a full scan leaves some lots of its list out)."""
    past: dict[str, float] = {}  # lot -> its last time, or its area estimate
    known: dict[str, bool] = {}
    area: dict[str, float] = {}
    for tlid, acres in listed:
        tlid = str(tlid)
        area[tlid] = acres
        last = _held(standing, tlid, acres)
        known[tlid] = last is not None
        past[tlid] = last if last is not None else SECONDS_FLOOR + SECONDS_PER_ACRE * acres
    done = [t for t in past if t in done_at]
    took = {t: _held(own, t, area[t]) for t in done}
    both = sorted((t for t in done if known[t] and took.get(t) is not None), key=lambda t: done_at[t])
    ratio = 1.0
    if len(both) >= RATIO_MIN_LOTS:
        recent = sum(1 for t in both if now - done_at[t] <= WINDOW)
        both = both[-max(RATIO_MIN_LOTS, recent):]
        before = sum(past[t] for t in both)
        if before > 0:
            ratio = sum(took[t] for t in both) / before  # type: ignore[misc]

    def work(t: str) -> float:
        got = took.get(t)
        return got if got is not None else past[t] * ratio

    left_lots = [t for t in past if t not in done_at]
    done_s = sum(work(t) for t in done)
    # Lots the run will not screen (cache answers, lots the bridge leaves out)
    # stay in the list: the bridge's own count of what is left wins. A lot no
    # run has ever timed goes first -- a lot every scan leaves out (rel20: 12,432
    # institutional lots of a full scan's list) is never timed -- then the
    # rest in proportion.
    due = max(0, to_screen - len(done)) if to_screen is not None else len(left_lots)
    if due < len(left_lots):
        timed = [t for t in left_lots if known[t]]
        if due <= len(timed):
            left_lots, scale = timed, due / len(timed) if timed else 0.0
        else:
            untimed = [t for t in left_lots if not known[t]]
            left_lots, scale = timed + untimed[: due - len(timed)], 1.0
    else:
        scale = 1.0
    left_s = sum(past[t] for t in left_lots) * ratio * scale
    left_count = min(due, len(left_lots))

    first = min(done_at.values()) if done_at else None

    def pace(window: float) -> float | None:
        span = min(window, now - first) if first is not None else 0.0
        if span < MIN_WINDOW:
            return None
        return sum(work(t) for t in done if now - done_at[t] <= span) / span  # work-seconds per second

    rate, short = pace(WINDOW), pace(SHORT_WINDOW)
    out: dict[str, Any] = {
        "at": now,
        "lots_listed": len(past),
        "lots_done": len(done),
        "lots_left": left_count,
        "lots_estimated_from_area": sum(1 for t in left_lots if not known[t]),
        "ratio": round(ratio, 3),
        "ratio_lots": len(both),
        "work_done_h": done_s / 3600.0,
        "work_left_h": left_s / 3600.0,
        "work_total_h": (done_s + left_s) / 3600.0,
        "rate_h_per_h": rate,
        "rate_short_h_per_h": short,
        "seconds_left": None,
        "seconds_left_low": None,
        "seconds_left_high": None,
    }
    if rate:
        rates = [r for r in (rate, short) if r]
        out["seconds_left"] = left_s / rate
        out["seconds_left_low"] = left_s * (1 - SPREAD_LOW) / max(rates)
        out["seconds_left_high"] = left_s * (1 + SPREAD_HIGH) / min(rates) + (TAIL_SECONDS if left_count else 0.0)
    return out


# ---------------------------------------------------------------- files


def _times(path: Path | None) -> dict[str, tuple[float, float]]:
    if path is None or not path.exists():
        return {}
    import pandas as pd

    frame = pd.read_parquet(path, columns=["TLID", "acres", "seconds"])
    return {str(t): (float(a), float(s)) for t, a, s in zip(frame["TLID"], frame["acres"], frame["seconds"])}


def _listed(s4: Path, tlid_file: Path | None) -> list[tuple[str, float]]:
    import pandas as pd

    frame = pd.read_parquet(s4, columns=["TLID", "area_sqft"])
    frame = frame.drop_duplicates("TLID")
    if tlid_file is not None:
        wanted = {ln.strip() for ln in tlid_file.read_text(encoding="utf-8", errors="replace").splitlines()}
        frame = frame[frame["TLID"].astype(str).isin(wanted - {""})]
    area = pd.to_numeric(frame["area_sqft"], errors="coerce").fillna(0.0).clip(lower=0.0)
    return list(zip(frame["TLID"].astype(str), area / SQFT_PER_ACRE))


def _done_at(parts: Path, state: dict[str, Any]) -> dict[str, float]:
    """When each lot done was written: its part's time. ``state["parts"]``
    keeps each part's lots, read once."""
    import pyarrow.parquet as pq

    seen: dict[str, list[Any]] = state.setdefault("parts", {})  # part -> [mtime, its lots]
    now_names = set()
    if parts.is_dir():
        for entry in os.scandir(parts):
            stem = entry.name.split(".", 1)[0]
            if not (entry.name.endswith(".parquet") and stem.isdigit()):
                continue
            now_names.add(entry.name)
            mtime = entry.stat().st_mtime
            if entry.name not in seen or seen[entry.name][0] != mtime:
                try:
                    tlids = [str(t) for t in pq.read_table(entry.path, columns=["TLID"]).column(0).to_pylist()]
                except Exception:  # noqa: BLE001 -- a part being written is read next time
                    continue
                seen[entry.name] = [mtime, tlids]
    for gone in set(seen) - now_names:
        del seen[gone]
    done: dict[str, float] = {}
    for mtime, tlids in seen.values():
        for t in tlids:
            done[t] = max(done.get(t, 0.0), mtime)
    return done


def forecast(out: Path, cache: Path, s4: Path, tlid_file: Path | None, lot_times: Path | None,
             to_screen: int | None, state_path: Path | None, now: float | None = None) -> dict[str, Any]:
    state: dict[str, Any] = {}
    if state_path is not None and state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if state.get("out") != str(out):
                state = {}
        except Exception:  # noqa: BLE001 -- a broken state is rebuilt
            state = {}
    state["out"] = str(out)
    done_at = _done_at(out / "parts", state)
    result = estimate(_listed(s4, tlid_file), _times(lot_times), _times(cache / "book.parquet"), done_at,
                      time.time() if now is None else now, to_screen)
    result["lot_times"] = str(lot_times) if lot_times is not None and lot_times.exists() else None
    if state_path is not None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_name(f".{state_path.name}.tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, state_path)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="the bridge's --out")
    ap.add_argument("--cache", type=Path, required=True, help="the bridge's cache dir (its book.parquet)")
    ap.add_argument("--s4", type=Path, required=True, help="the bridge's --s4 (the lots and their areas)")
    ap.add_argument("--tlid-file", type=Path, help="the scan's list, for a scoped scan")
    ap.add_argument("--lot-times", type=Path, help="the standing lot times")
    ap.add_argument("--to-screen", type=int, help="the lots the bridge said it screens")
    ap.add_argument("--state", type=Path, help="where to keep the parts already read")
    args = ap.parse_args(argv)
    got = forecast(args.out, args.cache, args.s4, args.tlid_file, args.lot_times, args.to_screen, args.state)
    json.dump(got, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
