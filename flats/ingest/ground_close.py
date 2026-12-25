"""A GREEN whose ground clears a limit by less than the ground map can tell
(FOLLOWUPS 518; COORDINATOR CALL 2026-12-24, rulings.yaml
``2026-12-24-ground-inside-the-maps-error``).

The climb's limits here are the 30 percent a lot is RED over and the grades a
city prints; the ground under the building, lane and parking, the 15 percent.

A search for a gentler spot stops at the first one that passes, so some stand
a hair inside: 1S1E15CD  -09500 at 14.9 percent. :func:`noted` asks a GREEN
the two questions of :mod:`flats.ingest.climb` and :mod:`flats.ingest.
ground_barred` once more with the ground taken ``ground_error_ft``
(``flats/config/climb.yaml``) worse. Where it would then be held it carries the
note GROUND-CLOSE with the numbers read. **The colour never moves.**

Steep ground is read over ``run_m``, so that error is worth about 2 points of
grade there, and as much off a bank's height. Not asked again on the 10 m
model, whose own error is far larger."""

from __future__ import annotations

import dataclasses
from typing import Any

from flats.fit.slope import FINE, FT_PER_M, load_rules
from flats.ingest import climb, ground_barred
from flats.score import flags as flag_plan
from flats.score.screen import GROUND_CLOSE_NOTED, Screening

FLAG = "GROUND-CLOSE"
RULING = "coordinator call, rulings.yaml 2026-12-24-ground-inside-the-maps-error"


def near_pct(error_ft: float) -> float:
    """The grade read that may really be the slope ruling's limit."""
    ruled = load_rules()
    return ruled.steep_over_pct - error_ft / (ruled.run_m * FT_PER_M) * 100.0


def _nearly_steep(lot: Any, terrain: Any, error_ft: float) -> Any:
    """``lot`` with the ground that may be too steep taken as too steep."""
    got = terrain.steep(lot.lot_geom, near_pct(error_ft), min_bank_ft=load_rules().min_bank_ft - error_ft)
    if got is None or got.source not in FINE or got.sqft <= 0:
        return lot
    return dataclasses.replace(lot, steep=got.geom)


def close(s: Any, lot: Any, terrain: Any, roads: Any = None) -> tuple[str, ...]:
    """What of ``s``'s plan clears its limit by less than the map's error."""
    error_ft = climb.ground_error_ft()
    near = _nearly_steep(lot, terrain, error_ft)
    limit = f"{near_pct(error_ft):.0f} percent or more, against {load_rules().steep_over_pct:g}"
    said = [f"the drawn {name} is on {sqft:,.0f} sq ft of ground of {limit}" for name, _, sqft in ground_barred.over(s, near)]
    got = climb.read(s, near, terrain, roads, off_ft=error_ft)
    if got is not None and got.held:
        said.append(f"the way in from the street to the parking: {got.said}")
    return tuple(said)


def noted(s: Any, lot: Any, terrain: Any, roads: Any = None) -> Any:
    """``s``, a finished answer, with the note where it is GREEN that closely
    (module docstring)."""
    from flats.ingest import quadfit as q

    if terrain is None or not q._shown_green(s):
        return s
    if not (said := close(s, s.screened_on or lot, terrain, roads)):
        return s
    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, GROUND_CLOSE_NOTED,
        source=f"{'; '.join(said)}. Inside the ground map's own error of {climb.ground_error_ft():g} ft: confirm by survey ({RULING})",
    )

    def add(x: Screening) -> Screening:
        return x if any(f.code == FLAG for f in x.flags) else dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


__all__ = ["FLAG", "close", "near_pct", "noted"]
