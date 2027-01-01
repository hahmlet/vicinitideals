"""A plan with its parking beside the building, open straight on the street,
held YELLOW on where it stands alone: stood elsewhere on its lot, the other way
round among the rest (FOLLOWUPS 658).

No search before this one moves such a plan. Each takes a plan with a lane
beside the building, or a court off a side street, and this has neither: its
court runs out to the street itself. So where the ground under it is too steep,
or its way in stands too near another street, it stayed YELLOW though the same
plan mirrored passes. FOLLOWUPS 657 taught the search for a building off a main
power line to stand it (:attr:`flats.ingest.drive_elsewhere.DriveTry.beside`);
here the holds of its spot are asked the same.

Asked last, of a lot's finished answer, and only of a YELLOW one
(:func:`may_clear`): a GREEN is never searched, so none moves. The lot is
screened again whole, its plan stood by :func:`flats.ingest.all_holds.
spot_checked` where every hold of its spot clears at once, and the answer is
taken only where it is GREEN outright on each reading of the lot
(:func:`flats.ingest.all_holds.passes`). Nothing is waived.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.slope import load_rules as slope_rules
from flats.geom import others_way
from flats.ingest import all_holds, drive_elsewhere
from flats.ingest import foundation_cap as fc
from flats.score.flags import Colour

KEY = "mirror_last"


def beside_street(s: Any, lot: Any) -> bool:
    """Whether ``s`` draws a court beside the building with no lane to it, on
    a lot with one street: on a corner both flanks are drawn already."""
    plan = s.drawing or {}
    return bool(
        s.fit is not None and s.fit.beside and plan.get("fits") and plan.get("court") and not plan.get("lane")
        and not lot.facts.corner and not lot.facts.landlocked
    )


def may_clear(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    """Whether ``s``, a lot's finished answer, is such a plan, YELLOW on
    readings of its spot alone (:data:`flats.ingest.all_holds.SPOT_FLAGS`),
    one or more, a site fact nobody observed aside
    (:func:`flats.ingest.all_holds.spot_asks`). Held on its drive, the lot has
    to hold a stretch of street that reads clear."""
    if s.signed.colour is not Colour.yellow or not beside_street(s, lot):
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    on = all_holds.spot_asks(s.signed)
    if not on or not on <= all_holds.SPOT_FLAGS or (others_way.HOLD in on and lot.others_way.hold):
        return False
    return not on & drive_elsewhere.DRIVE_HELD or drive_elsewhere.worth_trying(
        s, lot, by, drive_elsewhere.own_drive_ft(s)
    )


def _ways(s: Any, fronts: Sequence[float]) -> list[tuple[str, str, Any]]:
    return [("stood elsewhere, either way round", "", None)]


SEARCH = drive_elsewhere.Search(KEY, may_clear, _ways, all_holds.passes, all_holds.spent)


def level(terrain: Any) -> Callable[[Any], bool]:
    """Whether the building and the court ``here`` draws stand on ground the
    slope ruling grades GREEN: asked of a spot before it is screened, which
    grades it again. Ground nothing measured is not level."""
    def asked(here: Any) -> bool:
        from shapely.geometry import Polygon

        if terrain is None:
            return False
        got = terrain.grade([Polygon(here.drawing[k]) for k in ("building", "court")])
        return got is not None and slope_rules().band(float(got.pct), got.source) == "green"

    return asked


def checked(
    s: Any,
    lot: Any,
    *,
    by: drive_elsewhere.DriveTry,
    again: Callable[[Any, Any], Any | None],
) -> Any:
    """``s``, or the GREEN plan ``again``, the whole screen, finds of ``lot``
    with the search on. ``by`` holds the screen's own tests of a spot."""
    (got,) = drive_elsewhere.replaced(
        lot, [s], by=dataclasses.replace(by, beside=True), run=again, fronts=lambda _s: (),
        fronting=_no_front, search=SEARCH,
    )
    return got


def _no_front(_front: Any) -> Any:
    raise AssertionError("no other front is asked for")


__all__ = ["KEY", "SEARCH", "beside_street", "checked", "level", "may_clear"]
