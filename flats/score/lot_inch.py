"""A lot short of a minimum length by an inch or less, or short of its minimum
area by no more than that inch is worth (FOLLOWUPS 384).

The county map draws a lot line to within feet, not inches, so a lot that
measures 89.98 ft where the code asks 90 has not been shown to miss: only a
survey can say. Such a miss is a question, held YELLOW with "have it
surveyed", never a wall and never a pass (rulings.yaml
``2026-12-23-lot-short-by-an-inch-yellow``, a coordinator call that extends
Steph's ``2026-12-14-steps-inch-not-a-failure``). Past it the lot is RED as
before.

Two kinds of measure, both read off the lot's own lines on the county map:

* the four LENGTHS between them (width, average width, depth and street
  frontage): one inch;
* the lot's AREA: one inch times its longest side (:func:`longest_side_ft`),
  what the area gains when that one line is an inch out. A lot with no side
  measured has no allowance.

Not here: the depth-to-width ratio, and the townhouse form's home lots, one
home wide by design, not measured.

A lot-of-record relief is asked first and still lets a short lot off whole.
"""

from __future__ import annotations

from typing import Any

from flats.score.slack import CheckResult, Verdict

#: The allowance, feet.
INCH_FT = 1.0 / 12.0
#: The minimum lengths measured between the lot's own lines on the county map.
LOT_LENGTHS = frozenset(
    {"min_lot_width_ft", "min_average_lot_width_ft", "min_lot_depth_ft", "min_frontage_ft"}
)
LOT_AREA = "min_lot_area_sqft"
REASON = "LOT_SHORT_BY_AN_INCH"
SHORT_FLAG = "LOT-SHORT-BY-AN-INCH"


def longest_side_ft(lot: Any) -> float:
    """The longest of the lot's width, its depth and each of its street lines
    alone (never a corner's two added up), of those measured; 0 where none is."""
    sides = (lot.lot_width_ft, lot.lot_depth_ft, *lot.street_lines_ft)
    return max((float(x) for x in sides if x is not None), default=0.0)


def allowance(check: str, lot: Any) -> float | None:
    """How far short, in the check's own units, ``check`` is a question for
    the survey on ``lot`` (:class:`flats.score.screen.LotFacts`); None for a
    check that has no such allowance."""
    if check in LOT_LENGTHS:
        return INCH_FT
    if check == LOT_AREA:
        return INCH_FT * longest_side_ft(lot)
    return None


def short(check: CheckResult) -> bool:
    """Whether ``check`` is a lot measure missed within the allowance."""
    return (check.check in LOT_LENGTHS or check.check == LOT_AREA) and check.verdict is Verdict.tolerated


__all__ = ["INCH_FT", "LOT_AREA", "LOT_LENGTHS", "REASON", "SHORT_FLAG", "allowance", "longest_side_ft", "short"]
