"""Two facing rows of stalls on one aisle behind the building (FOLLOWUPS 282).

Where a city charges more than four stalls, the rear court's one row gets
long: Molalla's ten at 8.5 ft are 85 ft across, Canby's eight 68 ft, wider
than the pod's end and its lane, and a lot that holds the building end-on
can still miss on the row. A parking designer folds that row in two: a FAR
row behind the aisle, as before, and a NEAR row between the aisle and the
building beside the lane, its cars facing the far row's across the same
aisle. The court is one stall's depth deeper and about half as wide.

**When it is drawn.** Never in the catalog and never first: the screen
tries it only as its last try, on a plan still RED after every other
(:func:`flats.ingest.quadfit.two_rows_checked`), and keeps it only where the
whole screen run again on it is strictly better. The design is the same
design with :attr:`flats.designs.model.Parking.rows` at two
(:func:`two_row_design`); every check the one-row court answers --
stalls, aisle, the court's depth and width in the fit, its standoff, the
street setback, landscaping, fire reach -- is answered again on it, by the
same code, the rows read off the design (:func:`flats.score.paper.court_across`,
:func:`flats.score.paper.court_depth`, :func:`flats.score.paper.paved`).

**How the stalls are split** (:func:`split`). The far row's right end stands
against the lane's outer edge, as the one row's does; the near row's against
the lane's inner edge, so the near row is beside the lane, not under it. The
court is as wide as the longer of the far row and the near row plus the
lane: the near count is the one that makes that least, the fewer near stalls
on a tie (each near stall is the harder one to swing into, beside the lane).

**Room to turn.** The same car, the same search and the same four-move rule
as the one row (Steph 2026-10-02, rulings.yaml ``2026-10-02-three-point-turn``;
:mod:`flats.fit.two_rows`), asked once per court shape into its own ledger,
``flats/config/court_turns_two_rows.json`` (``python -m flats.score.two_rows``).
The same three ways of giving room, each alone: the aisle deeper, every
stall wider, the aisle run on past the longer row's far end. A shape the
ledger does not hold is :data:`flats.score.turns.UNSEARCHED`; the screen then
leaves the court unchecked (never GREEN on it), and the last try does not
keep a two-row court the car was not asked about
(:func:`flats.ingest.quadfit.two_rows_drawn`). A deeper standoff (the stair
room's re-placement) is not carried here: its shape is not held, so it is
not kept.

**What is not drawn two-row.** A court fed from an alley, or at its end off a
side street: only a lane down the building's flank feeds the two rows
(:func:`flats.score.paper.court_across` charges any other a court no car can
use, so the last try never keeps it).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import NamedTuple

from flats.fit.turning import TURN_FT
from flats.fit.two_rows import TwoRowCourt, hardest_first, usable
from flats.score.turns import AS_DRAWN, LEVERS, UNSEARCHED, Fix, Unsearched

LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_turns_two_rows.json"


class TwoShape(NamedTuple):
    """A two-row rear court as the car sees it, fed by a lane down the
    building's flank."""

    far: int
    near: int
    stall_w_ft: float
    stall_d_ft: float
    aisle_ft: float
    lane_ft: float
    gap_ft: float

    @property
    def stalls(self) -> int:
        return self.far + self.near

    @property
    def key(self) -> str:
        head = f"{self.far}+{self.near}"
        return "|".join([head, *(f"{v:g}" for v in self[2:])])

    def court(self, fix: Fix = AS_DRAWN) -> TwoRowCourt:
        return TwoRowCourt(
            far=self.far,
            near=self.near,
            stall_w_ft=self.stall_w_ft + fix.stall_ft,
            stall_d_ft=self.stall_d_ft,
            aisle_ft=self.aisle_ft + fix.aisle_ft,
            gap_ft=self.gap_ft,
            lane_ft=self.lane_ft,
            extra_ft=fix.dead_end_ft,
        )


def parse(key: str) -> TwoShape:
    """The shape a ledger key names."""
    head, *rest = key.split("|")
    far, near = head.split("+")
    return TwoShape(int(far), int(near), *(float(v) for v in rest))


def width(far: int, near: int, stall_ft: float, lane_ft: float) -> float:
    """How wide the two rows stand across the lot, the lane included: the
    far row from the lane's outer edge, or the near row beside the lane.
    No near row is the one row, as wide as its stalls."""
    if not near:
        return far * stall_ft
    return max(far * stall_ft, near * stall_ft + lane_ft)


def split(stalls: int, stall_ft: float, lane_ft: float) -> tuple[int, int]:
    """``(far, near)``: ``stalls`` in two facing rows, the near count the one
    that makes the court narrowest, the fewer on a tie (the module
    docstring). One stall is one row: ``(1, 0)``."""
    if stalls < 2:
        return (stalls, 0)
    best = min(
        range(1, stalls // 2 + 1),
        key=lambda k: (round(width(stalls - k, k, stall_ft, lane_ft), 6), k),
    )
    return (stalls - best, best)


def paving(shape: TwoShape, fix: Fix) -> float:
    """The court's paving given ``fix``, in square feet: the stalls, the
    aisle across both rows and the lane beside the near row -- the order
    :func:`fixes` offers them in."""
    stall = shape.stall_w_ft + fix.stall_ft
    across = width(shape.far, shape.near, stall, shape.lane_ft) + fix.dead_end_ft
    aisle = shape.aisle_ft + fix.aisle_ft
    return shape.stalls * stall * shape.stall_d_ft + aisle * across


def every_stall(shape: TwoShape, fix: Fix = AS_DRAWN) -> bool:
    """Whether every stall of ``shape`` given ``fix`` is usable, the ones
    likeliest to fail first (:func:`flats.fit.two_rows.hardest_first`)."""
    court = shape.court(fix)
    return all(usable(court, i) for i in hardest_first(court))


def solve(shape: TwoShape, lever: str, *, as_drawn: bool | None = None) -> float | None:
    """The least ``lever`` (a :class:`Fix` field, in its own steps) that lets
    the car use every stall: 0 where the court as drawn does, ``None`` where
    not even the lever's most does. Halving, as
    :func:`flats.score.turns.solve`: the answer is always one the car was
    seen to drive. ``as_drawn``, where already asked, is not asked again."""
    if as_drawn is None:
        as_drawn = every_stall(shape)
    if as_drawn:
        return 0.0
    step, top = LEVERS[lever]
    if not every_stall(shape, Fix(**{lever: top})):
        return None
    lo, hi = 0, round(top / step)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if every_stall(shape, Fix(**{lever: mid * step})):
            hi = mid
        else:
            lo = mid
    return hi * step


def _data() -> dict[str, object]:
    if not LEDGER.exists():
        return {}
    data = json.loads(LEDGER.read_text(encoding="utf-8"))
    return data if data.get("turn_ft") == TURN_FT else {}


def _load() -> dict[str, dict[str, object]]:
    return {
        row["shape"]: {lever: row[lever] for lever in LEVERS if lever in row}
        for row in _data().get("shapes", [])  # type: ignore[union-attr]
    }


_LEDGER = _load()


def fixes(shape: TwoShape) -> tuple[Fix, ...] | Unsearched:
    """Every fix that lets a car use every stall of ``shape``, least paving
    first: ``(AS_DRAWN,)`` where the court needs none, empty where none
    works, :data:`~flats.score.turns.UNSEARCHED` where the ledger does not
    hold the shape. A lever the ledger was not asked about is not offered."""
    held = _LEDGER.get(shape.key)
    if held is None:
        return UNSEARCHED
    if any(held.get(lever) == 0.0 for lever in LEVERS):
        return (AS_DRAWN,)
    found = [Fix(**{lever: held[lever]}) for lever in LEVERS if held.get(lever) is not None]
    return tuple(sorted(found, key=lambda fix: (paving(shape, fix), fix)))


def corpus_shapes() -> set[TwoShape]:
    """Every two-row court the last try would draw in an encoded zone: each
    active design's lane-fed court where two rows stand narrower than one
    (:func:`flats.score.paper.two_rows_narrower`)."""
    from flats.designs.model import load_catalog
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet
    from flats.score.paper import court_across, two_rows_narrower

    layers = load_rules()
    rules = RuleSet(layers)
    designs = load_catalog().active()
    out: set[TwoShape] = set()
    for layer_id, layer in sorted(layers.items()):
        for zone in layer.zones:
            try:
                resolved = rules.resolve(layer_id, zone)
            except Exception:  # noqa: BLE001 -- a zone that does not resolve draws no court
                continue
            for design in designs:
                if not two_rows_narrower(design, resolved):
                    continue
                shape = court_across(two_row_design(design), resolved, turning=False).turn_shape
                if isinstance(shape, TwoShape):
                    out.add(shape)
    return out


def two_row_design(design: object) -> object:
    """``design`` with its rear court drawn as two facing rows."""
    parking = design.parking.model_copy(update={"rows": 2})  # type: ignore[attr-defined]
    return design.model_copy(update={"parking": parking})  # type: ignore[attr-defined]


def _solved(task: tuple[TwoShape, str]) -> tuple[TwoShape, str, float | None]:
    shape, lever = task
    if lever == "as_drawn":
        return shape, lever, 0.0 if every_stall(shape) else None
    return shape, lever, solve(shape, lever, as_drawn=False)


def _write(rows: list[dict[str, object]]) -> None:
    LEDGER.write_text(
        json.dumps(
            {
                "rule": "Steph 2026-10-02: THREE POINT is acceptable for now",
                "court": "two facing rows on one aisle (FOLLOWUPS 282)",
                "turn_ft": TURN_FT,
                "fields": list(TwoShape._fields),
                "levers": list(LEVERS),
                "shapes": rows,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--processes", type=int, default=2)
    parser.add_argument("--fresh", action="store_true", help="search every shape again")
    parser.add_argument("--list", action="store_true", help="print the corpus shapes, search nothing")
    parser.add_argument(
        "--shapes", type=Path, action="append", default=[], help="a file of shape keys, one a line, searched too"
    )
    args = parser.parse_args(argv)
    found = set(corpus_shapes())
    for path in args.shapes:
        found |= {parse(line.strip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
    shapes = sorted(found)
    if args.list:
        for s in shapes:
            print(s.key)
        return 0
    from multiprocessing import Pool

    known: dict[str, dict[str, object]] = {} if args.fresh else _load()

    def rows() -> list[dict[str, object]]:
        return [{"shape": s.key, **known[s.key]} for s in shapes if s.key in known]

    with Pool(max(1, args.processes)) as pool:
        # The court as drawn first, once a shape; the levers only where it
        # fails. Written after every answer: a search that dies keeps what
        # it found.
        drawn = [(s, "as_drawn") for s in shapes if s.key not in known]
        for shape, _, answer in pool.imap_unordered(_solved, drawn):
            if answer == 0.0:
                known[shape.key] = dict.fromkeys(LEVERS, 0.0)
                _write(rows())
            print(shape.key, "as drawn", "passes" if answer == 0.0 else "fails", flush=True)
        todo = [
            (s, lever)
            for s in shapes
            for lever in LEVERS
            if lever not in known.get(s.key, {})
        ]
        for shape, lever, answer in pool.imap_unordered(_solved, todo):
            held = known.setdefault(shape.key, {})
            held[lever] = answer
            _write(rows())
            print(shape.key, lever, answer, flush=True)
    _write(rows())
    print(f"{len(rows())} shapes")
    return 0


if __name__ == "__main__":
    # Run as the imported module, not ``__main__``: the shapes
    # :func:`flats.score.paper.court_across` builds are that module's
    # :class:`TwoShape`, and the pool's workers unpickle them from it.
    from flats.score import two_rows as _module

    raise SystemExit(_module.main())
