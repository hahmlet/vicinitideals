"""The best plan the lot had in a past release, offered as one more place to
look (FOLLOWUPS 526).

The screen does not read every place a building could stand: it lists the
windows nearest the street and a thinned few of the rest, on a lattice laid
from the ground left to build on. Move that ground a few feet and the lattice
falls elsewhere. Release 31 corrected where the elevation model lies by 4 ft
(:mod:`flats.geom.ground_grid`, FOLLOWUPS 510), and of the lots it took out of
GREEN, 34 had a plan that still passed the whole screen where the last release
drew it, or a few feet over: it was never asked about. Nothing about those lots
got worse, only where the search looked.

So the plans past releases published are kept (:data:`CURRENT`), each lot's
best and of those the newest, and a lot whose finished answer is a worse colour
than its kept plan had is screened again, the whole way, with the building
asked for on that plan's spot, then within :data:`NEAR_FT` of it
(:func:`flats.ingest.stair_slide.on_spot`, as :mod:`flats.ingest.each_reading`
asks for another reading's plan). The better colour is kept.

Only where to look is taken from the past, never an answer: the plan is drawn
on today's ground from a window today's fit lists, and every check reads it as
it reads any other. A plan that was GREEN by a mistake since put right fails
the check that put it right. A lot that reads as well as it ever did is not
asked, and costs nothing.

``build`` makes the file from the screens' own answers (``lots.parquet`` of
each release, oldest first), and is run once a release is out. ``due`` lists
the lots whose kept plan had a better colour than a release gives them: the
lots a new file can move.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import shapely

from flats.designs.model import StairRoom
from flats.fit.rectangle import Orientation, only_orientation
from flats.fit.searches import Searches
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan

#: The plans the bridge reads when it is given none (committed).
CURRENT = Path(__file__).resolve().parents[2] / "data" / "flats" / "known_plans" / "known_plans.parquet"
#: The row's and the row facts' key.
KEY = "known_plan"
#: How far each way of the spot the building may stand, tried in turn: on it,
#: then a few feet about it (1N135BC01100, 12E29CC04300, 1N2E22BC  -11100: the
#: spot itself lost its ground or its steps' room, and 3 to 4 ft over passes).
#: Of 98 lots tried at 12 and 40 ft as well, none passed there that did not
#: at 4.
NEAR_FT = (0.0, 4.0)
#: What :mod:`flats.ingest.held_plan` ranks a colour.
RANK = {"green": 2, "yellow": 1}
COLUMNS = ("TLID", "design", "colour", "way", "building", "release")


def of_row(row: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The kept plans of ``row``'s lot, by design."""
    return json.loads(row.get(KEY) or "{}")


def _asked(design: Any, plan: Mapping[str, Any], near: float) -> Any:
    """``design`` asked for within ``near`` feet of ``plan``'s building."""
    ring = shapely.Polygon(plan["building"])
    ring = ring.buffer(near, join_style="mitre") if near else ring
    spot = tuple((float(x), float(y)) for x, y in ring.exterior.coords)
    return design.reserving(StairRoom(passes=fc.STAIR_PASSES, spot=spot, spot_any_angle=True))


def _afresh(lot: Any) -> Any:
    """``lot`` with no search held from the screen before: what one is allowed
    is counted there (:func:`flats.ingest.moved_plan.without`)."""
    second = lot.second and dataclasses.replace(lot.second, searches=Searches())
    return dataclasses.replace(lot, second=second, searches=Searches())


def _noted(s: Any, plan: Mapping[str, Any], near: float, first: Any) -> Any:
    facts = dict(s.foundation or {})
    facts[KEY] = {"release": plan["release"], "colour": plan["colour"], "near_ft": near,
                  "instead_of": first.signed.colour.value}
    return dataclasses.replace(s, foundation=facts)


def screened(
    lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]],
    plans: Mapping[str, Mapping[str, Any]],
) -> list[Any]:
    """``run(lot, designs)``, each answer of a worse colour than its design's
    plan in ``plans`` had put beside the screen of the lot at that plan's spot,
    and the first of the better colour kept (module docstring)."""
    out = []
    for design, s in zip(designs, run(lot, designs), strict=True):
        plan, first = plans.get(design.key), s
        for near in NEAR_FT if plan is not None else ():
            if held_plan.rank(s) >= RANK.get(plan["colour"], 0):
                break
            with only_orientation(Orientation(plan["way"])):
                (other,) = run(_afresh(lot), [_asked(design, plan, near)])
            if held_plan.rank(other) > held_plan.rank(s):
                # The lot's own design, as every other answer of it carries it,
                # but for the room its steps were kept.
                s = _noted(other, plan, near, first)
        out.append(s)
    return out


def _best(frames: Iterable[tuple[str, Any]]) -> dict[tuple[str, str], tuple[Any, ...]]:
    best: dict[tuple[str, str], tuple[Any, ...]] = {}
    for release, frame in frames:
        for tlid, design, colour, way, drawing in frame.itertuples(index=False):
            rank = RANK.get(colour, 0)
            held = best.get((tlid, design))
            drawn = isinstance(drawing, str) and isinstance(way, str)  # a null is a float off a parquet column
            if not rank or not drawn or (held is not None and RANK[held[2]] > rank):
                continue
            plan = json.loads(drawing) or {}
            if plan.get("building") and plan.get("fits"):
                best[(tlid, design)] = (tlid, design, colour, way, json.dumps(plan["building"]), release)
    return best


def _read(path: Path) -> Any:
    import pandas as pd

    kept = [("colour", "in", list(RANK))]
    return pd.read_parquet(path, columns=["TLID", "design", "colour", "fit_orientation", "drawing"], filters=kept)


def build(releases: Sequence[tuple[str, Path]], out: Path) -> int:
    """Write each lot's best plan of ``releases`` (name, ``lots.parquet``), of
    those as good the last named, to ``out``; how many there are."""
    import pandas as pd

    best = _best((name, _read(path)) for name, path in releases)
    frame = pd.DataFrame([best[k] for k in sorted(best)], columns=list(COLUMNS))
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False, compression="zstd")
    return len(frame)


def read(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    """The kept plans by lot, then by design."""
    import pandas as pd

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for tlid, design, colour, way, building, release in pd.read_parquet(path)[list(COLUMNS)].itertuples(index=False):
        out.setdefault(tlid, {})[design] = {
            "colour": colour, "way": way, "building": json.loads(building), "release": release,
        }
    return out


def with_plans(rows: Sequence[dict[str, Any]], path: Path | None) -> int:
    """Each row's kept plans put on it under :data:`KEY`; how many have any.
    Put on after the rows' marks are written (:func:`flats.ingest.batch.
    write_row_marks`): a plan is where to look on a lot that reads worse, not
    something measured of the lot, and :func:`due` lists what it can move."""
    plans = read(path) if path is not None else {}
    held = 0
    for row in rows:
        mine = plans.get(str(row["TLID"]))
        if mine:
            row[KEY] = json.dumps(mine, sort_keys=True)
            held += 1
    return held


def due(path: Path, answers: Path) -> list[str]:
    """The lots whose kept plan in ``path`` had a better colour than the
    release ``answers`` (its ``lots.parquet``) gives them."""
    now = {(t, d): RANK[c] for t, d, c, *_ in _read(answers).itertuples(index=False)}
    return sorted({
        tlid for tlid, designs in read(path).items() for design, plan in designs.items()
        if RANK[plan["colour"]] > now.get((tlid, design), 0)
    })


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The past releases' best plans, as places to look (FOLLOWUPS 526).")
    ap.add_argument("releases", nargs="*", metavar="NAME=LOTS_PARQUET", help="oldest first; without any, only --due")
    ap.add_argument("--out", type=Path, default=CURRENT)
    ap.add_argument("--due", type=Path, metavar="LOTS_PARQUET", help="print the lots the plans can lift there")
    args = ap.parse_args(argv)
    if args.releases:
        named = [(name, Path(path)) for name, _, path in (r.partition("=") for r in args.releases)]
        print(f"{build(named, args.out):,} plans in {args.out}", file=sys.stderr)
    if args.due:
        print("\n".join(due(args.out, args.due)))
    return 0


__all__ = ["CURRENT", "KEY", "NEAR_FT", "build", "due", "of_row", "read", "screened", "with_plans"]

if __name__ == "__main__":
    raise SystemExit(main())
