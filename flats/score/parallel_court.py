"""The parallel court: the pod's stalls along the back of the court like
street parking, a second screen beside today's rear court (FOLLOWUPS 92;
Steph 2026-12-13, rulings.yaml ``2026-12-13-parallel-stalls-along-back-wall``:
"Yes, build it").

Three things live here.

**The design** (:func:`parallel_design`). The same pod with its row of
stalls turned to run along the aisle: each stall :data:`CURB_FT` long (the
code's "curb length", drawn as the stall's width across the lot) and
:data:`DEPTH_FT` deep, on a :data:`AISLE_FT` two-way aisle. Those figures
are what the car needs (:mod:`flats.fit.parallel`, measured 2026-12-08 in the
FOLLOWUPS 219 trial and again here): the codes' minimum curb lengths (18 to
22.5 ft) are too short for a 17 ft 3 in car to reverse into with a
neighbour at each end under the four-move rule, and a 12 ft aisle leaves no
room to leave. A code that states more raises them (:func:`parallel_rules`).

**The rules** (:func:`parallel_rules`). The zone's resolution with its
90-degree stall and aisle replaced by its parallel ones
(``parking_parallel_stall_length_ft``, ``parking_parallel_stall_width_ft``,
``parking_parallel_aisle_two_way_ft``) where it states them; where it does
not, the design's figures stand and the place is UNREAD for this court
(:func:`unread`): the lot can be YELLOW on it, never GREEN (Steph
2026-12-13, the brief: "never GREEN on an unread rule"). The alley-as-aisle
reading (``parking_alley_backout_ft``) is dropped: it is a row backing
straight out, which a parallel row does not do.

**The turning ledger** (:func:`fixes`, ``flats/config/court_turns_parallel.
json``). The same question :mod:`flats.score.turns` asks of the 90-degree
court -- can a car use every stall, each on its own, in four moves in and
four out (rulings.yaml ``2026-10-02-three-point-turn``), and if not, what
least room lets it -- asked of the parallel row by :func:`flats.fit.
parallel.usable`. Held in a ledger of its own so the 90-degree ledger's
searches and this one's never touch (the sandy-aisle lane re-solves that
one). :func:`flats.score.turns.fixes` hands any parallel shape here.

**What the ledger holds** (parallel-rungs-92, 2026-12-13, solved on 137):
every court the corpus draws, including the narrower drives' rungs a
ruling opens (Portland's 9 ft lane, :func:`flats.score.paper.
narrow_lane_rungs`) and Estacada's six-stall row; every lever asked of
every court that fails as drawn (the stalls longer and the dead end too,
not only the aisle deeper). Tandem or nose-to-tail parking is never a
stall here (rulings.yaml ``2026-12-13-tandem-not-sellable``): each car
gets in and out of its own stall with every other stall taken.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from flats.fit.parallel import is_parallel, usable
from flats.fit.turning import TURN_FT
from flats.score.turns import (
    AS_DRAWN,
    UNSEARCHED,
    Fix,
    Shape,
    Unsearched,
    paving,
    parse,
)

if TYPE_CHECKING:
    from flats.designs.model import Design
    from flats.rules.resolver import ZoneResolution

LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_turns_parallel.json"
RULING = "2026-12-13-parallel-stalls-along-back-wall"

#: The parallel stall the car needs: 26 ft along the aisle, 9 ft deep, on a
#: 24 ft two-way aisle (flats.fit.parallel's module docstring; the ledger).
CURB_FT = 26.0
DEPTH_FT = 9.0
AISLE_FT = 24.0

#: The longest row the ledger searches. Six: the most any place charges
#: that a real lot could stand in a row (Estacada's six, 156 ft of row, on a
#: 90-degree court 52 ft deep; parallel-rungs-92, 2026-12-13). Canby and
#: Sandy charge 8 and Molalla 10, rows of 208 ft and more: never searched, so
#: never offered (unsearched, the pass keeps today's answer).
MAX_STALLS = 6

#: The parallel standards a place must state for the court to be read there.
PARALLEL_FIELDS = (
    "parking_parallel_stall_length_ft",
    "parking_parallel_stall_width_ft",
    "parking_parallel_aisle_two_way_ft",
)

#: The 90-degree readings the parallel court must not take: the alley as the
#: aisle (a row backing straight out into it), and a side column along a side
#: alley (the same backing out, one stall at a time).
_NOT_PARALLEL = ("parking_alley_backout_ft",)


def parallel_design(design: "Design") -> "Design":
    """``design`` with its stalls turned parallel to the aisle: the same pod,
    the same id, the row :data:`CURB_FT` by :data:`DEPTH_FT` a stall on a
    :data:`AISLE_FT` aisle."""
    parking = design.parking.model_copy(
        update={"stall_width_ft": CURB_FT, "stall_depth_ft": DEPTH_FT, "aisle_ft": AISLE_FT}
    )
    return design.model_copy(update={"parking": parking})


def _number(rules: "ZoneResolution", name: str) -> float | None:
    held = rules.values.get(name)
    value = None if held is None else held.value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def unread(rules: "ZoneResolution") -> tuple[str, ...]:
    """The parallel standards ``rules`` does not state (:data:`PARALLEL_FIELDS`).
    Any one missing and the court is unread here: never GREEN on it."""
    return tuple(name for name in PARALLEL_FIELDS if _number(rules, name) is None)


def parallel_rules(rules: "ZoneResolution") -> "ZoneResolution":
    """``rules`` as the parallel court reads it (the module docstring): the
    stall the zone states for parallel parking as the stall (its length along
    the row, raised to the car's :data:`CURB_FT`; its width as the depth,
    which the screen raises to :data:`DEPTH_FT`), the parallel aisle as the
    aisle. Where the zone states none of them, its 90-degree stall is dropped
    so the design's figures stand, and its 90-degree aisle is kept only where
    it is wider than the design's. The interior lot's resolution likewise."""
    values = dict(rules.values)
    for name in _NOT_PARALLEL:
        values.pop(name, None)
    length = values.get("parking_parallel_stall_length_ft")
    width = values.get("parking_parallel_stall_width_ft")
    aisle = values.get("parking_parallel_aisle_two_way_ft")
    if (n := _number(rules, "parking_parallel_stall_length_ft")) is not None and length is not None:
        values["parking_stall_width_ft"] = dataclasses.replace(
            length, name="parking_stall_width_ft", value=max(n, CURB_FT)
        )
    else:
        values.pop("parking_stall_width_ft", None)
    if _number(rules, "parking_parallel_stall_width_ft") is not None and width is not None:
        values["parking_stall_depth_ft"] = dataclasses.replace(width, name="parking_stall_depth_ft")
    else:
        values.pop("parking_stall_depth_ft", None)
    if _number(rules, "parking_parallel_aisle_two_way_ft") is not None and aisle is not None:
        values["parking_aisle_two_way_ft"] = dataclasses.replace(aisle, name="parking_aisle_two_way_ft")
    elif (stated := _number(rules, "parking_aisle_two_way_ft")) is not None and stated < AISLE_FT:
        # A 90-degree aisle narrower than the car's parallel one says nothing
        # about a parallel row: the design's stands.
        values.pop("parking_aisle_two_way_ft", None)
    interior = rules.interior
    return dataclasses.replace(
        rules,
        values=values,
        interior=None if interior is None else parallel_rules(interior),
    )


class ParallelRules:
    """A rule set whose every resolution is read as the parallel court reads
    it (:func:`parallel_rules`), for one lot's second screen: the fit, the
    drawing and every check after them see the parallel row."""

    def __init__(self, rules: Any) -> None:
        self._rules = rules

    def resolve(self, *args: Any, **kwargs: Any) -> "ZoneResolution":
        return parallel_rules(self._rules.resolve(*args, **kwargs))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


# -- the turning ledger -------------------------------------------------------

#: Each way of giving a parallel court room: its :class:`Fix` field, step and
#: most, feet. The stalls longer, the aisle deeper, the aisle on past the
#: row's far end.
LEVERS: dict[str, tuple[float, float]] = {
    "aisle_ft": (1.0, 12.0),
    "stall_ft": (1.0, 6.0),
    "dead_end_ft": (1.0, 24.0),
}


@lru_cache(maxsize=256)
def every_stall(shape: Shape, fix: Fix = AS_DRAWN) -> bool:
    """Whether every stall of parallel ``shape`` given ``fix`` is usable,
    each with every other stall taken. The far end's stall first: the first
    to fail where any does."""
    court = shape.court(fix)
    order = [shape.stalls - 1, *range(shape.stalls - 1)]
    return all(usable(court, i) for i in order)


def solve(
    shape: Shape, lever: str, most: float | None = None, *, most_passes: bool = False
) -> float | None:
    """The least ``lever`` that lets the car use every stall of ``shape``: 0
    where the court as drawn does, None where not even the lever's most does.
    Searched by halving, as :func:`flats.score.turns.solve`: a value the
    lattice misses can only make the answer larger, the conservative side.
    ``most_passes``: ``most`` is already known to let the car use every stall
    (:func:`known_aisle`), so it is not driven again."""
    if every_stall(shape):
        return 0.0
    step, top = LEVERS[lever]
    top = top if most is None else most

    def given(v: float) -> Fix:
        return AS_DRAWN._replace(**{lever: v})

    if not most_passes and not every_stall(shape, given(top)):
        return None
    lo, hi = 0, round(top / step)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if every_stall(shape, given(mid * step)):
            hi = mid
        else:
            lo = mid
    return hi * step


def _data() -> dict[str, Any]:
    if not LEDGER.exists():
        return {}
    data = json.loads(LEDGER.read_text(encoding="utf-8"))
    return data if data.get("turn_ft") == TURN_FT else {}


def _load() -> dict[str, dict[str, Any]]:
    return {row["shape"]: row for row in _data().get("shapes", [])}


_LEDGER = _load()


def fixes(shape: Shape) -> tuple[Fix, ...] | Unsearched:
    """Every fix that lets a car use every stall of parallel ``shape``, least
    paving first: ``(AS_DRAWN,)`` where it needs none, empty where every
    lever was asked and none works, :data:`~flats.score.turns.UNSEARCHED`
    where the ledger does not hold the shape or asked no lever of it. A lever
    not asked is not offered: a fix too few, never one too many."""
    held = _LEDGER.get(shape.key)
    if held is None:
        return UNSEARCHED
    asked = {lever: held[lever] for lever in LEVERS if lever in held}
    if not asked:
        return UNSEARCHED
    if any(v == 0.0 for v in asked.values()):
        return (AS_DRAWN,)
    found = [Fix(**{lever: float(v)}) for lever, v in asked.items() if v is not None]
    if not found and len(asked) < len(LEVERS):
        # Some lever never asked: the court may yet be saved by it.
        return UNSEARCHED
    kept = {f for f in found if not any(g != f and all(a <= b for a, b in zip(g, f)) for g in found)}
    return tuple(sorted(kept, key=lambda fix: (paving(shape, fix), fix)))


def known_aisle(shape: Shape, rows: dict[str, dict[str, Any]] | None = None) -> float | None:
    """The least whole-foot deepening of ``shape``'s aisle already known to
    let the car use every stall: the ledger holds the same court with that
    deeper aisle as usable as drawn. ``shape`` given ``Fix(aisle_ft=k)`` IS
    that court (:meth:`flats.score.turns.Shape.court`), so the answer is
    measured, not guessed -- and it bounds the aisle search from above (a
    Portland 20 ft aisle is the held 22 ft one two feet deeper). None where
    the ledger holds no such court within the aisle lever's most."""
    rows = _LEDGER if rows is None else rows
    step, top = LEVERS["aisle_ft"]
    k = step
    while k <= top:
        held = rows.get(shape._replace(aisle_ft=shape.aisle_ft + k).key)
        if held is not None and (held.get("as_drawn") or any(held.get(v) == 0.0 for v in LEVERS)):
            return k
        k += step
    return None


def corpus_shapes(*, rungs: bool = True) -> set[Shape]:
    """Every parallel court the active designs draw, read as the parallel
    court reads each encoded zone (:func:`parallel_rules`): lane-fed, fed at
    its end, and at each narrower drive a ruling lets the second screen try
    -- :func:`flats.score.turns.corpus_shapes` for the parallel row. Not one
    whose lane stands outside its near end: that court is never asked, and is
    drawn with the two in line or not at all (FOLLOWUPS 563).
    ``rungs=False`` leaves out the narrower drives' courts."""
    from flats.designs.model import load_catalog
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet
    from flats.score.paper import court_shape, narrow_lane_rungs
    from flats.score.turns import end_fed_shapes

    layers = load_rules()
    rules = RuleSet(layers)
    designs = [parallel_design(d) for d in load_catalog().active()]
    out: set[Shape] = set()
    for layer_id, layer in sorted(layers.items()):
        for zone in layer.zones:
            try:
                resolved = parallel_rules(rules.resolve(layer_id, zone))
            except Exception:  # noqa: BLE001 -- a zone that does not resolve draws no court
                continue
            for design in designs:
                if (shape := court_shape(design, resolved)) is not None:
                    out.add(shape)
                out |= end_fed_shapes(design, resolved)
                for rung in narrow_lane_rungs(design, resolved) if rungs else ():
                    if (shape := court_shape(design, rung)) is None:
                        break
                    out.add(shape)
                    found = fixes(shape)
                    if isinstance(found, Unsearched) or found:
                        break
    return {s for s in out if is_parallel(s.stall_w_ft, s.stall_d_ft) and s.stalls <= MAX_STALLS and not s.inset_ft}


def _write(rows: dict[str, dict[str, Any]]) -> None:
    LEDGER.write_text(
        json.dumps(
            {
                "rule": "Steph 2026-10-02: THREE POINT is acceptable for now; "
                "Steph 2026-12-13: parallel stalls along the back wall, each car on its own",
                "ruling": RULING,
                "turn_ft": TURN_FT,
                "fields": list(Shape._fields),
                "levers": list(LEVERS),
                "shapes": [rows[k] for k in sorted(rows, key=lambda k: parse(k))],
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    """``python -m flats.score.parallel_court [--list] [--levers ...]``:
    every corpus parallel court the ledger does not hold, asked first as
    drawn (a court the car uses as drawn needs nothing more), then, where it
    fails, each of ``--levers`` (all three by default: on 137 a failing try
    is about three minutes, a passing one up to half an hour). The aisle
    search starts below the least deepening the ledger already shows works
    (:func:`known_aisle`). The ledger is written after every answer, so a
    run that dies keeps what it found. One process: the searches are the
    box's to share (``--only`` and ``--shapes`` split the work)."""
    parser = argparse.ArgumentParser(description="Solve the parallel court ledger")
    parser.add_argument("--list", action="store_true", help="print the corpus shapes and stop")
    parser.add_argument("--no-rungs", action="store_true", help="leave out the narrower drives' courts")
    parser.add_argument("--levers", nargs="*", default=list(LEVERS), choices=list(LEVERS))
    parser.add_argument("--shapes", nargs="*", default=[], help="shape keys to solve besides the corpus's")
    parser.add_argument("--only", action="store_true", help="solve the --shapes alone, not the corpus's")
    args = parser.parse_args(argv)
    asked = {parse(k) for k in args.shapes}
    shapes = sorted(asked if args.only else corpus_shapes(rungs=not args.no_rungs) | asked)
    rows = dict(_load())
    if args.list:
        for s in shapes:
            print(s.key, "held" if s.key in rows else "UNSEARCHED")
        return 0
    # The courts most likely usable as drawn first (a wide lane, the full
    # 24 ft aisle, the pod's four stalls): each passes in about half an
    # hour on one core here, and the ledger fills before the narrow
    # aisles' and lanes' failing searches (about 50 minutes a try) begin.
    shapes.sort(key=lambda s: (0 < s.lane_ft < 12, s.aisle_ft < AISLE_FT, -s.stalls, s.key))
    for shape in shapes:
        row = rows.get(shape.key)
        if row is None:
            ok = every_stall(shape)
            row = rows[shape.key] = {"shape": shape.key, "as_drawn": ok}
            if ok:
                row.update(dict.fromkeys(LEVERS, 0.0))
            _write(rows)
            print(shape.key, "as drawn", ok, flush=True)
        if any(row.get(v) == 0.0 for v in LEVERS):
            continue
        for lever in args.levers:
            if lever in row:
                continue
            bound = known_aisle(shape, rows) if lever == "aisle_ft" else None
            row[lever] = solve(shape, lever, bound, most_passes=bound is not None)
            _write(rows)
            print(shape.key, lever, row[lever], flush=True)
    _write(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
