"""No home within the porch distance of the street (Oregon City South End).

OCMC 17.22.050.A, in the South End Concept Plan area (17.22.020): "Residences
within twenty feet of the public sidewalk or front property line, whichever
is closer, shall contain a front porch" of at least eighty square feet, no
dimension under six feet, covered (``oregon-city/17.zoning.txt``). The pod has
no porch (rulings.yaml ``2026-11-08-no-porch-end-door``) and Steph ruled the
standard RED (2026-11-28, ``2026-11-28-oregon-city-south-end-porch-red``), so
a plan whose building stands within the distance is one the code forbids.

:func:`porch_gap` measures the drawn building: its nearest distance to any
street line the lot has (front, street side, and the far street of a through
lot, never an alley), less the road strip the envelope gave up there
(:func:`flats.ingest.quadfit.dedicated`, the line the lot keeps) and any
sidewalk easement the lot carries -- a sidewalk on the lot is nearer than the
line. Every street line, not only the front one: "the public sidewalk" runs
along each street, and the nearer of the two is the one the code reads.
:func:`porch_checked` re-screens the plan on that distance and, where it is
within, looks for another placement the fit allows that is not (the same
search the glass check uses, :func:`flats.ingest.wall_openings.
stood_elsewhere`). A plan with no such placement keeps its drawing and fails
the check: RED.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from shapely.geometry import LineString, Polygon

from flats.geom.edges import EdgeClass


def porch_gap(s: Any, drawing: dict[str, Any] | None = None) -> float | None:
    """The drawn building's nearest distance to a street line, less the
    strip given up there and the lot's sidewalk easement, feet; None where no
    fitting building is drawn or the lot has no street line."""
    from flats.ingest import quadfit as q

    drawing = s.drawing if drawing is None else drawing
    drawing = drawing or {}
    ring = drawing.get("building")
    held = getattr(s, "street_edges", None) or getattr(s.lot, "edges", None)
    if not (drawing.get("fits") and ring and len(ring) >= 4) or held is None:
        return None
    cut = s.envelope is not None and s.envelope.source == "flats"
    if cut:
        held = q.dedicated(held, s.rules, s.lot.zone)
    streets = [
        e
        for e in held.edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    ]
    if not streets:
        return None
    building = Polygon(ring)
    eased = float(getattr(s.lot, "sidewalk_easement_ft", None) or 0.0)
    near = min(
        building.distance(LineString([(e.x1, e.y1), (e.x2, e.y2)]))
        - (e.dedication_ft if cut else 0.0)
        for e in streets
    )
    return round(near - eased, 2) + 0.0  # never -0.0


def _screened(s: Any, gap: float | None, *, policy: Any, relief: Any) -> Any:
    """``s`` screened again with the measured distance in its facts (and the
    glass check's distance measured again, where it was, for a plan that
    moved)."""
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import wall_opening_gap

    facts = dataclasses.replace(s.facts, front_porch_gap_ft=gap, front_porch_tried=True)
    if facts.wall_opening_tried:
        facts = dataclasses.replace(facts, wall_opening_gap_ft=wall_opening_gap(s))
    result = q.screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = q._if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def porch_checked(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """``s`` re-screened on how near its building stands to the street, where
    the zone asks a front porch of a home that near; stood elsewhere first
    where the drawn spot is that near and another is not (module docstring).
    Called after the glass check, before the plan's distance from the street
    is measured again (:func:`flats.ingest.quadfit.moved_checked`)."""
    from flats.ingest.wall_openings import _red, gap_ft, stood_elsewhere, _street_edges
    from flats.score.screen import FRONT_PORCH_PAST_FT, porch_within_ft, wall_glass_floor

    if s.facts is None:
        return s
    within = porch_within_ft(s.rules)
    if within is None:
        return s
    floor = within + FRONT_PORCH_PAST_FT
    gap = porch_gap(s)
    if gap is not None and gap < floor and fitter is not None and not _red(s):
        glass = wall_glass_floor(s.rules)
        edges = s.lot.edges.edges if s.lot.edges is not None else ()
        streets = _street_edges(s)

        def keep(at: Any, drawn: dict[str, Any]) -> bool:
            got = porch_gap(at, drawn)
            if got is None or got < floor:
                return False
            ring = drawn.get("building")
            return glass is None or (bool(ring) and gap_ft(ring, edges, streets) >= glass)

        moved = stood_elsewhere(
            s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        if moved is not None:
            return _screened(moved, porch_gap(moved), policy=policy, relief=relief)
    return _screened(s, gap, policy=policy, relief=relief)
