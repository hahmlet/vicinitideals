"""The ways a building may stand square to a street of the lot, whichever of
its streets the doors may face (FOLLOWUPS 399).

The search turns a building by whole degrees, and through the exact directions
it is handed. A building as wide as its envelope stands at one of those only:
80 ft between yards 80.3 ft apart is lost a quarter of a degree off, so the
exact ones are what finds it. Those were the directions of the streets the
DOORS may face (:func:`flats.ingest.quadfit.door_bearings`), and two searches
lost plans by it:

* the side-door search, whose doors are free, was handed none of them;
* since FOLLOWUPS 386 a street the doors may not face left the list, and with
  it the angle that stands a building square to that street -- end-on to it
  and facing the transit street, its doors where the code wants them.

Which way the doors may look is held apart from this
(:meth:`flats.fit.rectangle.Fitter.facing`): an angle here opens no plan that
rule refuses.

A search for another spot for a plan that already stands is handed none of
them (:func:`first_look`). It tries so many spots and no more, and these spend
them: 1S105AB01400 lost the spot that made it GREEN.
"""

from __future__ import annotations

from typing import Any

from flats.geom.edges import EdgeClass, LotEdges


def line_bearings(edges: LotEdges | None, min_ft: float) -> tuple[float, ...]:
    """The direction of every street lot line at least ``min_ft`` long, the
    doors' street or not, never an alley's."""
    if edges is None:
        return ()
    return tuple(
        dict.fromkeys(
            float(e.bearing_deg)
            for e in edges.edges
            if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley and e.length_ft >= min_ft
        )
    )


def first_look(lot: Any) -> bool:
    """Whether ``lot`` is screened for a plan at all, not for another spot for
    the one it has (:class:`flats.ingest.drive_elsewhere.DriveTry`). A court
    opened straight on the front is a new plan, and looks everywhere."""
    asked = getattr(lot, "drive_try", None)
    return asked is None or bool(asked.court)


__all__ = ["first_look", "line_bearings"]
