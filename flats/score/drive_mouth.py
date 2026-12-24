"""Where a drive narrower than the aisle may meet a court fed at its end
(FOLLOWUPS 376).

The turning ledger's end-fed court (:class:`flats.fit.turning.Court`,
``lane_ft == 0``) runs its aisle out of the row's near end aisle-wide. The
drive a corner lot's side street is given is the code's drive, 12 ft in most
places beside a 20 to 27 ft aisle, so where the court is drawn no wider than
its row the first stall stands at the drive's own mouth and a car may have no
room to swing into it. The same car, the same search and the same rule (Steph
2026-10-02, *"THREE POINT is acceptable for now"*) are asked here of the drive
at its own width, at several places across the aisle; the answers are kept in
``flats/config/court_drive_mouth.json``.

An offset is feet from the aisle's far side (the side away from the stalls)
to the drive's near edge. A drive may stand at an offset that was searched and
found usable by every stall, or between two such neighbours. A court or a
width the ledger does not hold has no place for a drive: unread is never a
pass.

``python -m flats.score.drive_mouth 4 9 18 27 0 12`` searches one court
(stalls, stall width and depth, aisle, dead end, drive width; minutes to an
hour) and adds it.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
from pathlib import Path
from typing import Any

from flats.fit.turning import END_RUN_FT, REAR_OVERHANG_FT, Court, Pose, usable

LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_drive_mouth.json"
#: Where across the aisle's spare width the drive is asked about.
PLACES = (0.0, 0.25, 0.5, 0.75, 1.0)

#: Stalls, stall width, stall depth, aisle, dead end past the row, drive width.
Key = tuple[float, float, float, float, float, float]


def mouth(court: Court, drive_ft: float, off_ft: float) -> Court:
    """``court``, fed at its end, its aisle left by a drive ``drive_ft`` wide
    standing ``off_ft`` from the aisle's far side instead of aisle-wide."""
    import shapely

    low = court.gap_ft + off_ft

    class Mouth(Court):
        __slots__ = ()

        def ground(self, i: int) -> Any:
            left = -self.stalls * self.stall_w_ft - self.extra_ft
            aisle = shapely.box(left, self.gap_ft, 0.0, self.gap_ft + self.aisle_ft)
            return shapely.union_all([aisle, shapely.box(-1.0, low, END_RUN_FT + 10.0, low + drive_ft), self.stall(i)])

        def street_end(self) -> Pose:
            return Pose(END_RUN_FT - REAR_OVERHANG_FT - 1.0, low + drive_ft / 2, math.pi)

        def exit_toward(self) -> tuple[float, float]:
            return (END_RUN_FT - 2.0, low + drive_ft / 2)

    return Mouth(
        court.stalls, court.stall_w_ft, court.stall_d_ft, court.aisle_ft, court.gap_ft, 0.0, court.lane_len_ft,
        court.extra_ft,
    )


@functools.cache
def _held() -> dict[Key, tuple[tuple[float, bool], ...]]:
    if not LEDGER.exists():
        return {}
    rows = json.loads(LEDGER.read_text(encoding="utf-8"))["courts"]
    return {
        tuple(float(v) for v in r["court"]): tuple(sorted((float(at), bool(ok)) for at, ok in r["offsets_ft"]))  # type: ignore[misc]
        for r in rows
    }


def places(key: Key) -> tuple[tuple[float, float], ...]:
    """The runs of offsets, first to last, a drive may stand at: each a
    place every stall was found usable from, or two or more side by side."""
    runs: list[list[float]] = []
    on = False
    for at, ok in _held().get(tuple(map(float, key)), ()):  # type: ignore[arg-type]
        if ok:
            if on:
                runs[-1][1] = at
            else:
                runs.append([at, at])
        on = ok
    return tuple((lo, hi) for lo, hi in runs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("court", type=float, nargs=6, help="stalls, stall width, depth, aisle, dead end, drive width")
    key = parser.parse_args(argv).court
    stalls, wide, deep, aisle, dead, drive = key
    court = Court(int(stalls), wide, deep, aisle, 0.0, 0.0, extra_ft=dead)
    found = []
    for share in PLACES:
        at = (aisle - drive) * share
        found.append([at, all(usable(mouth(court, drive, at), i) for i in range(int(stalls)))])
        print(at, found[-1][1], flush=True)
    data = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"courts": []}
    data["courts"] = sorted(
        [r for r in data["courts"] if r["court"] != key] + [{"court": key, "offsets_ft": found}], key=lambda r: r["court"]
    )
    LEDGER.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
