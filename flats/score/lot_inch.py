"""A lot short of a minimum length by an inch or less (FOLLOWUPS 384).

The county map draws a lot line to within feet, not inches, so a lot that
measures 89.98 ft where the code asks 90 has not been shown to miss: only a
survey can say. Such a miss is a question, held YELLOW with "have it
surveyed", never a wall and never a pass (rulings.yaml
``2026-12-23-lot-short-by-an-inch-yellow``, a coordinator call after Steph's
``2026-12-14-steps-inch-not-a-failure``). Past an inch the lot is RED as
before.

Only the four lengths taken between the lot lines of the county map: width,
average width, depth and street frontage. Not here:

* the lot's AREA, which is not a length: no equivalent has been ruled;
* the depth-to-width ratio, which is not one either;
* the townhouse form's home lots, one home wide by design, not measured.

A lot-of-record relief is asked first and still lets a short lot off whole.
"""

from __future__ import annotations

from flats.score.slack import CheckResult, Verdict

#: The allowance, feet.
INCH_FT = 1.0 / 12.0
#: The minimum lengths measured between the lot's own lines on the county map.
LOT_LENGTHS = frozenset(
    {"min_lot_width_ft", "min_average_lot_width_ft", "min_lot_depth_ft", "min_frontage_ft"}
)
REASON = "LOT_SHORT_BY_AN_INCH"
FLAG = "LOT-SHORT-BY-AN-INCH"


def allowance(check: str) -> float | None:
    """How far short, in feet, ``check`` is a question for the survey; None
    for a check that has no such allowance."""
    return INCH_FT if check in LOT_LENGTHS else None


def short(check: CheckResult) -> bool:
    """Whether ``check`` is a lot length missed within the allowance."""
    return check.check in LOT_LENGTHS and check.verdict is Verdict.tolerated


__all__ = ["FLAG", "INCH_FT", "LOT_LENGTHS", "REASON", "allowance", "short"]
