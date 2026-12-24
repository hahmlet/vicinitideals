"""What one lot's searches read of the place a plan is drawn at, read once a
place (FOLLOWUPS 394).

A lot held YELLOW is searched for a spot that clears it many times over: once
for each hold's own search, each foundation, each form and each way the plan
may be stood. Each asks of the same few hundred spots whether the drive there
stands, whether the building is in the clear-vision area at its mouth, how far
the hose runs and what the ground does under it. On the slowest lots of
2026-12-23 more than half of those answers had been worked out before.

:func:`read` hands back the answer to exactly the same question on the same
lot (:meth:`flats.fit.searches.Searches.kept`, which is held by the lot and
gone with it). What the answer may rest on is the key: the plan's rules,
design, envelope, streets and shape, the lot, and the drawing's own rings.
Nothing that rests on the plan's other measurements (:attr:`flats.ingest.
quadfit.Screened.facts`, its colour) may be asked through it.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping
from typing import Any, TypeVar

from flats.fit.searches import Itself, rings
from flats.ingest import pdx_behind, side_drive

T = TypeVar("T")
#: The drawing's key for a drive routed over the lot past its lane
#: (:data:`flats.ingest.quadfit.STRIP_ROUTE_KEY`).
STRIP_ROUTE_KEY = "strip_route"
#: What a drawing's drive and court are read from.
DRAWN = ("building", "lane", "court", "room", side_drive.KEY)
#: What the plan was screened under.
OF_PLAN = ("rules", "design", "envelope", "lot", "street_edges")
#: What of a fit says how the plan is laid out, wherever and however tight it
#: stands.
LAID_OUT = ("angle_deg", "orientation", "across_ft", "column", "beside", "court_fix", "court_across_ft")


def read(
    s: Any, lot: Any, kind: str, ask: Callable[[], T], *also: Hashable, drawn: Mapping[str, Any] | None = None
) -> T:
    """``ask()``, a reading named ``kind`` of ``s``'s plan where it is drawn
    (or as ``drawn``), on ``lot``; ``also`` is whatever else it rests on. The
    answer is shared: nobody may change it."""
    plan = (s.drawing if drawn is None else drawn) or {}
    if pdx_behind.drives_of(plan) is not None:
        return ask()  # its drive is told by the search it is in, not the drawing
    held = getattr(lot, "searches", None)
    if held is None or getattr(s, "fit", None) is None:
        return ask()
    route = plan.get(STRIP_ROUTE_KEY)
    key = (
        *(held.one(getattr(s, name, None)) for name in OF_PLAN), held.one(lot),
        getattr(s, "front_deg", None), getattr(s, "facts", None) is None, *map(s.fit.__getattribute__, LAID_OUT),
        bool(plan.get("fits")), rings(plan, DRAWN),
        None if route is None else (rings(route, ("building", "drive")), tuple(sorted(route))), *also,
    )
    return held.kept(kind, key, ask)


def of_plan(s: Any, kind: str, ask: Callable[[], T]) -> T:
    """``ask()``, a reading named ``kind`` that rests on what ``s`` was
    screened under and not on where its plan stands."""
    held = getattr(s.lot, "searches", None)
    if held is None:
        return ask()
    return held.kept(kind, tuple(held.one(getattr(s, name, None)) for name in OF_PLAN), ask)


__all__ = ["Itself", "of_plan", "read"]
