"""A width row that names its line is read on that line (FOLLOWUPS 232, blindspots-3).

Fairview and unincorporated Multnomah define "lot width" midway between the
front and rear lot lines, and s4 measured them there. But their width ROWS name
another line: Fairview's Table 19.30.030.A row 5 is "Minimum Lot Width at Front
Property Line" (``or/multnomah/fairview/19.30/19.30.030.txt#L134``), and every
Multnomah zone stating a width prints "minimum lot width at the building line"
(``or/multnomah/_unincorporated/39/39.4990.txt#L11``). A lot narrow at the street
and wide behind it passed a row it fails.

s4 now takes the named line as a second width, and the bridge reads the
NARROWER of the two (:data:`flats.ingest.quadfit.WIDTH_LINES`): exact on the
row, and the strict side of the definition for the standards that say plain
"lot width". Either width unmeasured holds the lot; neither ever passes it.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import lot_widths  # noqa: E402
from flats.score.screen import LotFacts, Triage  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402

from flats.tests.test_average_width import check, rules, run  # noqa: E402

pytestmark = pytest.mark.unit

FAIRVIEW = "or/multnomah/fairview"
MULTNOMAH = "or/multnomah/_unincorporated"


def row(jurisdiction: str, own: float | None, **more: float | None) -> dict:
    return {
        "jurisdiction": jurisdiction,
        "lot_width_ft": own,
        "lot_widths_json": json.dumps(more) if more else None,
    }


def screened(where: str, minimum: float, width: float | None):
    zone = dataclasses.replace(rules(min_lot_width_ft=minimum), jurisdiction=where)
    lot = LotFacts(
        lot_sqft=12000,
        frontage_ft=60.0,
        lot_width_ft=width,
        driveway_spacing="clear",
    )
    return run(zone, lot)


# --- the bridge -----------------------------------------------------------


def test_fairview_reads_the_narrower_of_midway_and_the_front_line() -> None:
    # Narrow at the street, wide midway: the street wins.
    assert lot_widths(row("fairview", 55.0, front_line=25.3)) == (25.3, None)
    # Pinched behind a wide street: the middle wins (the definition's line).
    assert lot_widths(row("fairview", 40.0, front_line=70.0)) == (40.0, None)
    # The front line not taken: unmeasured, held -- never the midway alone.
    assert lot_widths(row("fairview", 55.0)) == (None, None)
    assert lot_widths(row("fairview", 55.0, front_line=None)) == (None, None)


def test_multnomah_reads_the_narrower_of_midway_and_the_building_line() -> None:
    assert lot_widths(row("multnomah_unincorporated", 55.0, building_line=37.0)) == (37.0, None)
    assert lot_widths(row("multnomah_unincorporated", 50.0, building_line=60.0)) == (50.0, None)
    # No building line (no front setback to place it): held.
    assert lot_widths(row("multnomah_unincorporated", 55.0, building_line=None)) == (None, None)
    assert lot_widths(row("multnomah_unincorporated", None, building_line=60.0)) == (None, None)


# --- the screen: the lot narrow at the street now fails --------------------


@pytest.mark.parametrize(
    ("where", "jurisdiction", "minimum", "line", "taken"),
    [
        # Fairview R-6: 30 ft at the front property line (19.30.030.txt#L134-L135).
        (FAIRVIEW, "fairview", 30.0, "front_line", 25.3),
        # Multnomah MR-4: 45 ft at the building line (39/39.4990.txt#L11).
        (MULTNOMAH, "multnomah_unincorporated", 45.0, "building_line", 37.0),
    ],
)
def test_a_lot_narrow_at_the_named_line_but_wide_midway_fails(
    where: str, jurisdiction: str, minimum: float, line: str, taken: float
) -> None:
    midway = 55.0
    # Before: the screen read midway only, and the lot passed.
    before = screened(where, minimum, midway)
    assert check(before, "min_lot_width_ft").verdict is Verdict.passes

    # Now: the bridge hands the screen the narrower line, and the lot fails.
    width, _avg = lot_widths(row(jurisdiction, midway, **{line: taken}))
    assert width == taken
    after = screened(where, minimum, width)
    assert check(after, "min_lot_width_ft").verdict is not Verdict.passes
    assert after.triage is not Triage.green


def test_a_lot_wide_on_both_lines_still_passes() -> None:
    width, _ = lot_widths(row("fairview", 55.0, front_line=48.0))
    ok = screened(FAIRVIEW, 30.0, width)
    assert check(ok, "min_lot_width_ft").verdict is Verdict.passes
    assert ok.triage is Triage.green
