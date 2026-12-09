"""FOLLOWUPS 219 trial: would another parking arrangement open the near-miss reds?

PROTOTYPE, OFF BY DEFAULT. Nothing here runs unless the environment variable
``FLATS_PARKING_TRIAL`` names a mode, so merging this module moves no colour.
It exists to measure one question for Steph (2026-12-07 "GO" on the trial):
would a lot-by-lot parking layout builder turn a real number of reds green,
correctly? The answer and its numbers are in the trial's hand-off; this is the
code that measured them, kept so the measurement can be repeated.

**How it measures.** A mode swaps what the bridge's workers screen with --
the catalog design and the rule set -- for a variant, and the bridge then runs
its whole, unchanged screen on that variant: the fit, the drawing, the turning
ledger, the fire route, the strips, the sight triangles, the driveway spacing.
Nothing is skipped and nothing is passed that the screen would not pass. A lot
counts as opened only where the variant's colour is GREEN and the standard
run's is not.

Modes (``FLATS_PARKING_TRIAL``):

- ``bare`` -- the building with no parking at all (the floor set to zero). Not
  a plan anyone would build: the CEILING. A lot whose building does not fit
  its envelope even with no parking cannot be opened by any parking layout.
- ``parallel`` -- the four stalls parallel to the rear wall instead of nosed
  in at 90 degrees: a 0-degree row, each stall as long as the code's parallel
  stall or 26 ft if longer (:data:`TURNABLE_CURB_FT`) and as deep as its
  width, on the code's two-way aisle or 24 ft if wider
  (:data:`TURNABLE_AISLE_FT`): at the code's minimums the car could not use
  every stall under the four-move rule. It saves depth
  (8-9 ft of stall where the 90-degree row takes 16-18.5) and costs width
  (four stalls of 20-22.5 ft where the row took four of 8.5-9). Only the
  jurisdictions whose parallel stall has been read (:data:`PARALLEL`) get it;
  every other lot screens on its ordinary 90-degree figures, unchanged.

**Turning.** The parallel court is the ordinary :class:`flats.fit.turning.Court`
frame with the stall long side along the aisle; what differs is how the car
sits in it: heading along the row, either way (:func:`parallel_usable`), under
the same four-move rule (Steph 2026-10-02, "THREE POINT is acceptable for now")
and the same four-way search, so a "no" errs toward refusing. The answers are
held in ``flats/config/parking_trial_turns.json``; a parallel shape not held
there is UNSEARCHED and its lot cannot be green, exactly as for the ledger.

**What it does not try, and why** (the hand-off has the numbers):

- Tandem (two stalls nose to tail). The floor is one stall per home
  (pod80x25.yaml ``stalls_per_unit.floor: 1.0``), so a tandem pair parks two
  households' cars one behind the other; and a tandem pair is deeper than the
  row (36 ft of stall), so it cannot help a lot short of depth, and the row of
  four stalls (36 ft) is never wider than the building end and its lane (25 +
  12 ft or more), so it cannot help a lot short of width either.
- A smaller stall band. The colour is already charged at the floor, four
  stalls (rulings.yaml 2026-09-18, "4 is enough to sell").
- Angled rows (30-60 degrees). Their narrow aisles are ONE-WAY (Portland Table
  266-4 12-16 ft, Washington County 413-3 12-14.5 ft): a dead-end court off one
  lane has no one-way circuit, and on the two-way aisle an angled row is no
  shallower than the 90-degree one.
- Court beside, the L, the alley as aisle, the side-alley column, the corner's
  side-street feed, every placement and angle: the screen already tries them
  (:func:`flats.score.screen.fit_for`).
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

if TYPE_CHECKING:  # pragma: no cover
    from flats.designs.model import Design
    from flats.rules.resolver import ZoneResolution

#: The switch. Unset or empty: off, and nothing in this module is consulted.
ENV = "FLATS_PARKING_TRIAL"
MODES = ("bare", "parallel")
#: Where a parallel run lists the shapes its ledger did not hold (optional).
SHAPES_ENV = "FLATS_PARKING_TRIAL_SHAPES"

LEDGER_PATH = Path(__file__).resolve().parents[1] / "config" / "parking_trial_turns.json"


def mode() -> str:
    """The trial mode the environment asks for, or ``""`` (off)."""
    got = os.environ.get(ENV, "").strip().lower()
    if got and got not in MODES:
        raise ValueError(f"{ENV}={got!r}: expected one of {MODES} or empty")
    return got


@dataclass(frozen=True, slots=True)
class ParallelRow:
    """One jurisdiction's parallel (0-degree) stall and the aisle serving it."""

    #: Length of the stall along the aisle (the curb length).
    curb_ft: float
    #: Depth of the stall away from the aisle (the stall's width).
    width_ft: float
    #: Two-way aisle for a parallel row.
    aisle_ft: float
    cite: str
    #: Where the figures are printed (path under flats/provenance/docs).
    quote: str
    #: Set where a figure is a reading rather than printed for this row.
    judgement: str = ""


#: The curb length the trial draws: the code's parallel stall is a MINIMUM,
#: and at the minimum (20-22.5 ft) the car does not get in under the
#: four-move rule -- measured 2026-12-08 on the 4|22.5|9|20|12|5 and
#: 4|22|9|24|12|5 shapes (stalls 0, 1: not usable); a middle stall of 26 ft
#: on a 24 ft aisle was (4|26|9|24|12|5 stall 1). So every row is drawn at
#: the longer of the code's figure and this one.
TURNABLE_CURB_FT = 26.0

#: And the aisle: Portland's 20 ft two-way aisle (Table 266-4) is a minimum
#: too, and with it the end stall of a 26 ft row was not usable (stall 3 of
#: every 4|26|9|20|... shape, 2026-12-08), where on 24 ft every stall of every
#: shape met was. So the aisle is drawn at the wider of the code's and this.
TURNABLE_AISLE_FT = 24.0

#: And the depth: the shapes solved are 9 ft deep; Beaverton's 8 ft and
#: Clackamas's 8.5 ft rows were not driven, so they are drawn at 9 ft (wider
#: than the code's minimum: costs a foot of room, never passes a court the
#: car was not seen to use).
TURNABLE_DEPTH_FT = 9.0

#: Read 2026-12-08 for the trial. Keyed by layer id; a lot in any other
#: jurisdiction keeps its 90-degree figures. Stored as printed.
PARALLEL: dict[str, ParallelRow] = {
    "or/multnomah/portland": ParallelRow(
        curb_ft=22.5,
        width_ft=9.0,
        aisle_ft=20.0,
        cite=(
            "PCC 33.266.130 Table 266-4, 0 deg (Parallel): width 8 ft, curb length 22 ft 6 in, "
            "2-way aisle 20 ft; PCC 33.266.120.D.1: a space at least 9 by 18 ft"
        ),
        quote=(
            "or/multnomah/portland/33.266/33.266.130.txt#L127; "
            "33.266.120 D.1 (portland.yaml parking_stall_width_ft)"
        ),
        judgement=(
            "Width charged 9 ft, the wider of 33.266.120.D.1's 9 ft and the table's 8 ft; "
            "the 20 ft 2-way aisle is the table's, adopted for the fourplex by Steph "
            "2026-09-30 for the 90-degree row (portland.yaml parking_aisle_two_way_ft)"
        ),
    ),
    "or/washington/_unincorporated": ParallelRow(
        curb_ft=22.0,
        width_ft=9.0,
        aisle_ft=24.0,
        cite=(
            "Washington County CDC 413-3.4: parallel spaces 9 by 22 feet; aisles 12 feet "
            "one-way and 24 feet two-way"
        ),
        quote="or/washington/_unincorporated/413/413-3.txt#L44-L46",
    ),
    "or/washington/beaverton": ParallelRow(
        curb_ft=20.0,
        width_ft=8.0,
        aisle_ft=24.0,
        cite=(
            "BDC 60.30.15 note 8(a): middle housing parallel spaces at least 8 by 20 feet, "
            "in a driveway at drive-aisle width; note 5: 24 ft two-way aisle"
        ),
        quote="or/washington/beaverton/60.30/60.30.15.txt#L27-L30,L20",
        judgement=(
            "Aisle charged 24 ft (note 5) everywhere; note 8(c)'s 22 ft holds only in "
            "RMA/RMB/RMC/CM-RM, so the wider is the cautious side elsewhere and costs a "
            "little room there"
        ),
    ),
    "or/clackamas/_unincorporated": ParallelRow(
        curb_ft=22.0,
        width_ft=8.5,
        aisle_ft=24.0,
        cite=(
            "ZDO 1015.02(A)(2): parallel spaces at least 8.5 feet wide and 22 feet long; "
            "Roadway Standard Drawing P100 (parallel 22 ft)"
        ),
        quote="or/clackamas/_unincorporated/1015/1015.02.txt#L9",
        judgement=(
            "P100's aisle for the parallel row is drawn, not legible in the held text: "
            "the 90-degree two-way 24 ft (clackamas yaml parking_aisle_two_way_ft) is "
            "charged, the widest aisle the drawing gives"
        ),
    ),
}


def parallel_row(layer_id: str) -> ParallelRow | None:
    return PARALLEL.get(layer_id)


def designs(catalog: Sequence["Design"]) -> list["Design"]:
    """The catalog the trial mode screens in its place."""
    m = mode()
    if not m:
        return list(catalog)
    out = []
    for d in catalog:
        if m == "bare":
            bands = d.parking.stalls_per_unit.model_copy(
                update={"floor": 0.0, "target": 0.0, "preferred": 0.0}
            )
            parking = d.parking.model_copy(update={"stalls_per_unit": bands})
        else:
            # parallel: the design carries the row's figures, because every
            # reader raises the zone's stall depth to the design's (max), so a
            # 9 ft row only draws where the design's own depth is no deeper.
            # Every lot outside PARALLEL gets the design's 90-degree figures
            # back through rules() (:func:`_restore`).
            _NINETY[d.id] = (
                d.parking.stall_width_ft, d.parking.stall_depth_ft, d.parking.aisle_ft
            )
            parking = d.parking.model_copy(
                update={
                    "stall_width_ft": TURNABLE_CURB_FT,
                    "stall_depth_ft": TURNABLE_DEPTH_FT,
                    "aisle_ft": TURNABLE_AISLE_FT,
                }
            )
        out.append(d.model_copy(update={"id": f"{d.id}-{m}", "parking": parking}))
    return out


#: The catalog designs' own 90-degree (stall width, depth, aisle), by design
#: id, kept by :func:`designs` in parallel mode for :func:`_restore`.
_NINETY: dict[str, tuple[float, float, float]] = {}


def _ninety() -> tuple[float, float, float]:
    """The 90-degree figures to restore: the widest of every catalog design."""
    if not _NINETY:
        from flats.designs.model import load_catalog

        for d in load_catalog().active():
            _NINETY[d.id] = (
                d.parking.stall_width_ft, d.parking.stall_depth_ft, d.parking.aisle_ft
            )
    w, dp, a = zip(*_NINETY.values(), strict=True)
    return max(w), max(dp), max(a)


def _restore(got: "ZoneResolution") -> "ZoneResolution":
    """``got`` outside PARALLEL: its 90-degree court exactly as the standard
    run draws it, though the trial design carries the row's figures. A
    figure the zone states is kept (a stated width and aisle govern, and a
    stated depth is raised to the design's 18 ft, as the readers do); one it
    does not state is added at the design's own figure."""
    values = dict(got.values)
    if not values:
        return got
    template = next(iter(values.values()))
    width, depth, aisle = _ninety()
    prov = template.prov.model_copy(
        update={"cite": "trial: the design's 90-degree figure", "quote": ""}
    )
    for name, number in (
        ("parking_stall_width_ft", width),
        ("parking_stall_depth_ft", depth),
        ("parking_aisle_two_way_ft", aisle),
    ):
        held = values.get(name)
        if held is None:
            values[name] = dataclasses.replace(
                template, name=name, value=number, prov=prov, origin="trial-design", when=()
            )
        elif name == "parking_stall_depth_ft" and isinstance(held.value, (int, float)):
            values[name] = dataclasses.replace(held, value=max(float(held.value), depth))
    interior = got.interior
    if interior is not None:
        interior = _restore(interior)
    return dataclasses.replace(got, values=values, interior=interior)


def _override(got: "ZoneResolution", row: ParallelRow) -> "ZoneResolution":
    """``got`` with its stall and aisle figures read off the parallel row."""
    values = dict(got.values)
    template = next(
        (
            values[n]
            for n in (
                "parking_stall_width_ft",
                "parking_stall_depth_ft",
                "parking_aisle_two_way_ft",
                "parking_min_per_unit",
            )
            if n in values
        ),
        None,
    )
    if template is None:
        # No parking figure to carry the provenance shape from: the zone's
        # 90-degree court, the standard run's answer.
        return _restore(got)
    prov = template.prov.model_copy(update={"cite": row.cite, "quote": row.quote})
    for name, number in (
        ("parking_stall_width_ft", max(row.curb_ft, TURNABLE_CURB_FT)),
        ("parking_stall_depth_ft", max(row.width_ft, TURNABLE_DEPTH_FT)),
        ("parking_aisle_two_way_ft", max(row.aisle_ft, TURNABLE_AISLE_FT)),
    ):
        base = values.get(name, template)
        values[name] = dataclasses.replace(
            base, name=name, value=number, prov=prov, origin="trial", when=()
        )
    interior = got.interior
    if interior is not None:
        interior = _override(interior, row)
    return dataclasses.replace(got, values=values, interior=interior)


class TrialRules:
    """A rule set whose every answer carries the parallel row where one is read.

    Delegates everything else to the rule set it wraps, so every caller of
    ``resolve`` -- the bridge has a dozen -- sees one consistent court."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def resolve(self, layer_id: str, zone: str, *args: Any, **kwargs: Any) -> Any:
        got = self._inner.resolve(layer_id, zone, *args, **kwargs)
        if not getattr(got, "values", None):
            return got
        row = parallel_row(layer_id)
        return _restore(got) if row is None else _override(got, row)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def rules(ruleset: Any) -> Any:
    """The rule set the trial mode screens with."""
    return TrialRules(ruleset) if mode() == "parallel" else ruleset


# -- Turning in a parallel stall ------------------------------------------------


def is_parallel(shape: Any) -> bool:
    """A court shape whose stall is longer along the aisle than it is deep:
    only a parallel row draws one (a 90-degree stall is 8.5-10 by 16-20)."""
    return shape.stall_w_ft > shape.stall_d_ft


@lru_cache(maxsize=1)
def _ledger() -> dict[str, Any]:
    if not LEDGER_PATH.exists():
        return {}
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8")).get("shapes", {})


def parallel_fixes(shape: Any) -> Any:
    """:func:`flats.score.turns.fixes` for a parallel shape: the court as
    drawn where every stall was found usable, nothing where one was not,
    UNSEARCHED where the trial ledger does not hold it."""
    from flats.score.turns import AS_DRAWN, UNSEARCHED

    held = _ledger().get(shape.key)
    if held is None:
        met = os.environ.get(SHAPES_ENV, "").strip()
        if met:
            # One line per worker call: the trial's list of shapes to solve.
            with open(met, "a", encoding="utf-8") as fh:
                fh.write(shape.key + "\n")
        return UNSEARCHED
    return (AS_DRAWN,) if held.get("usable") else ()


def _parked_parallel(stall: Any, heading: float) -> Any:
    from flats.fit.turning import FRONT_OVERHANG_FT, WHEELBASE_FT, Pose, bodies, facing

    def ok(p: Pose) -> bool:
        if not facing(p.heading, heading, 3.0):
            return False
        import numpy as np

        return bool(
            stall.contains(bodies(np.array([p.x]), np.array([p.y]), np.array([p.heading]))[0])
        )

    from flats.fit.turning import CAR_LENGTH_FT

    x0, y0, x1, y1 = stall.bounds
    # The rear axle placed so the car sits centred along the stall, mid-depth:
    # the body's centre is this far ahead of the rear axle.
    centre_to_axle = (WHEELBASE_FT + FRONT_OVERHANG_FT) - CAR_LENGTH_FT / 2
    ax = (x0 + x1) / 2 - math.cos(heading) * centre_to_axle
    pose = Pose(ax, (y0 + y1) / 2, heading)
    return ok, pose


def parallel_usable(shape: Any, i: int) -> bool:
    """Whether stall ``i`` of a parallel court can be used under the four-move
    rule: in by at most four moves and out by at most four, parked along the
    row either way round. The same searches as :func:`flats.fit.turning.usable`."""
    from flats.fit.turning import BACK_IN, DRIVE_IN, DRIVE_OUT, THREE_POINT, finds

    court = shape.court()
    stall = court.stall(i)
    ground = court.ground(i)
    for heading in (math.pi, 0.0):
        ok, pose = _parked_parallel(stall, heading)
        if not ok(pose):
            continue
        arrived = any(
            finds(ground, court.street_end(), ok, phases, toward=(pose.x, pose.y))
            for phases in (DRIVE_IN, BACK_IN)
        )
        if not arrived:
            continue
        if any(
            finds(ground, pose, court.gone, phases, toward=court.exit_toward())
            for phases in (THREE_POINT, DRIVE_OUT)
        ):
            return True
    return False


def solve(shape: Any) -> dict[str, Any]:
    """Every stall of a parallel shape asked; the ledger row."""
    stalls = [parallel_usable(shape, i) for i in range(shape.stalls)]
    return {"usable": all(stalls), "stalls": stalls}


def _solve_key(key: str) -> tuple[str, dict[str, Any]]:
    from flats.score.turns import parse

    return key, solve(parse(key))


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m flats.score.parking_trial SHAPES.txt [--processes N]``:
    asks the car about every parallel shape a trial bridge run met (its
    ``turn_shapes.txt``) and adds the answers to the trial ledger."""
    import argparse
    from multiprocessing import Pool

    from flats.score.turns import parse

    ap = argparse.ArgumentParser()
    ap.add_argument("shapes", type=Path)
    ap.add_argument("--processes", type=int, default=2)
    args = ap.parse_args(argv)
    keys = [
        k.strip()
        for k in args.shapes.read_text(encoding="utf-8").splitlines()
        if k.strip() and is_parallel(parse(k.strip()))
    ]
    held = dict(_ledger())
    todo = [k for k in keys if k not in held]
    with Pool(args.processes) as pool:
        for key, row in pool.imap_unordered(_solve_key, todo):
            held[key] = row
            print(key, row, flush=True)
    LEDGER_PATH.write_text(
        json.dumps(
            {
                "note": (
                    "FOLLOWUPS 219 trial only (FLATS_PARKING_TRIAL=parallel): parallel "
                    "court shapes, stall i usable under the four-move rule. Read by "
                    "flats.score.parking_trial.parallel_fixes; nothing reads it when the "
                    "switch is off."
                ),
                "shapes": dict(sorted(held.items())),
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    _ledger.cache_clear()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
