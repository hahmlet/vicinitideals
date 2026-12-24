"""Whether a car can use a court fed at its end when the drive to it is
narrower than its aisle (FOLLOWUPS 385).

The turning ledger's end-fed court (:class:`flats.fit.turning.Court`,
``lane_ft == 0``) runs its aisle out of the row's near end aisle-wide for
:data:`flats.fit.turning.END_RUN_FT`. The drive a corner lot's side street is
given is the code's drive, 12 ft in most places beside a 20 to 31 ft aisle, so
where the court is drawn no longer than its row the first stall stands at the
drive's own mouth and a car may have no room to swing into it. The same car,
the same search and the same rule (Steph 2026-10-02, *"THREE POINT is
acceptable for now"*) are asked here of the drive as it is drawn: ``drive_ft``
wide, standing ``offset_ft`` from the aisle's far side (the side away from the
stalls), and widening over its last ``flare_ft`` to the aisle's whole width
where it meets the court. The answers are kept in
``flats/config/court_drive_mouth.json``, each place asked of on its own: one
that was not asked is never a pass.

``python -m flats.score.drive_mouth 4 9 18 27 0 12 7.5 10`` asks of one court
(stalls, stall width and depth, aisle, dead end past the row) and one drive
(width, offset, flare), minutes to an hour, and adds the answer.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
from pathlib import Path
from typing import Any, NamedTuple

import shapely

from flats.fit import parallel, turning
from flats.fit.turning import END_RUN_FT, REAR_OVERHANG_FT, Court, Pose

LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_drive_mouth.json"

#: Stalls, stall width, stall depth, aisle, dead end past the row, feet.
Key = tuple[float, float, float, float, float]


class Drive(NamedTuple):
    """A drive as it meets a court's end: how wide it is at the street, how
    far it stands from the aisle's far side, and over how much of its length,
    from the court's end out, it narrows from the aisle's width to its own."""

    drive_ft: float
    offset_ft: float
    flare_ft: float


def mouth(court: Court, drive: Drive) -> Court:
    """``court``, fed at its end, its aisle left by ``drive`` instead of
    aisle-wide."""
    low = court.gap_ft + drive.offset_ft
    high = low + drive.drive_ft

    class Mouth(Court):
        __slots__ = ()

        def ground(self, i: int) -> Any:
            left = -self.stalls * self.stall_w_ft - self.extra_ft
            near, far = self.gap_ft, self.gap_ft + self.aisle_ft
            paved = [
                shapely.box(left, near, 0.0, far),
                shapely.box(-1.0, low, END_RUN_FT + 10.0, high),
                self.stall(i),
            ]
            if drive.flare_ft:
                out = drive.flare_ft
                paved.append(shapely.Polygon([(-1.0, near), (0.0, near), (out, low), (out, high), (0.0, far), (-1.0, far)]))
            return shapely.union_all(paved)

        def street_end(self) -> Pose:
            return Pose(END_RUN_FT - REAR_OVERHANG_FT - 1.0, (low + high) / 2, math.pi)

        def exit_toward(self) -> tuple[float, float]:
            return (END_RUN_FT - 2.0, (low + high) / 2)

    return Mouth(
        court.stalls, court.stall_w_ft, court.stall_d_ft, court.aisle_ft, court.gap_ft, 0.0, court.lane_len_ft,
        court.extra_ft,
    )


def every_stall(key: Key, drive: Drive) -> bool:
    """Whether a car can use every stall of the court off ``drive``: the
    first and the last asked about before the rest. A stall along the aisle
    is parked in along it (:mod:`flats.fit.parallel`)."""
    stalls, wide, deep, aisle, dead = key
    court = mouth(Court(int(stalls), wide, deep, aisle, 0.0, 0.0, extra_ft=dead), drive)
    usable = parallel.usable if parallel.is_parallel(wide, deep) else turning.usable
    last = int(stalls) - 1
    return all(usable(court, i) for i in dict.fromkeys((0, last, *range(1, last))))


@functools.cache
def _held() -> dict[Key, tuple[tuple[Drive, bool], ...]]:
    if not LEDGER.exists():
        return {}
    return {
        tuple(float(v) for v in row["court"]): tuple((Drive(*map(float, d[:3])), bool(d[3])) for d in row["drives"])  # type: ignore[misc]
        for row in json.loads(LEDGER.read_text(encoding="utf-8"))["courts"]
    }


def passing(key: Key) -> tuple[Drive, ...]:
    """The drives every stall of the court was found usable off, the least
    widened first; empty where the court is not held."""
    return tuple(sorted((d for d, ok in _held().get(tuple(map(float, key)), ()) if ok), key=lambda d: (d.flare_ft, d.drive_ft)))  # type: ignore[arg-type]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("court", type=float, nargs=8, help="stalls, stall width, depth, aisle, dead end; drive, offset, flare")
    asked = parser.parse_args(argv).court
    key, drive = asked[:5], Drive(*asked[5:])
    ok = every_stall(tuple(key), drive)  # type: ignore[arg-type]
    print(drive, ok)
    data = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"courts": []}
    rows = {tuple(r["court"]): r["drives"] for r in data["courts"]}
    rows[tuple(key)] = sorted([d for d in rows.get(tuple(key), []) if d[:3] != list(drive)] + [[*drive, ok]])
    write(rows)
    return 0


def write(rows: dict[tuple[float, ...], list[Any]]) -> None:
    """The ledger, one line to a court."""
    lines = [json.dumps({"court": list(k), "drives": v}) for k, v in sorted(rows.items())]
    LEDGER.write_text('{"courts": [\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
