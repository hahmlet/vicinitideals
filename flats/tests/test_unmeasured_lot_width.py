"""A stated lot width (or depth) nobody measured holds the lot, in every city (FOLLOWUPS 234).

Until 2026-11-29 a zone's minimum lot width (``min_lot_width_ft``) or
average width (``min_average_lot_width_ft``) on a lot s4 had not measured was
skipped: listed as unchecked, holding nothing, so the lot could read GREEN on a
standard nobody applied. Wilsonville alone held it (rel14-b, FOLLOWUPS 232).
Now every city holds it YELLOW (``FACT_UNOBSERVED``, flag
MEASURE-LOT-WIDTH-LINE), and where the width could be measured it is:

* seven more cities have a ``lot_width_measure`` in quadfit's config, read
  from their own definitions or table headings (Beaverton, Canby, Hillsboro,
  Sherwood, Tigard, Washington County; Cornelius and King City name no line
  and stay held);
* s4 takes a SECOND width where a city prints two rows on two lines
  (``extra_width_measures``): West Linn's front lot line, Wilsonville's mean;
* the bridge routes each width to the row it answers (:data:`WIDTH_LINES`).
West Linn's s4 column was its average row and was being read against the
front-line row; it now answers the average row.

A lot whose width IS measured is untouched: it passes or fails as before.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import WIDTH_LINES, lot_widths  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, LotFacts, Triage  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402

from flats.tests.test_average_width import FIELD, check, rules, run  # noqa: E402

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"


def placed(where: str, **overrides):
    return dataclasses.replace(rules(**overrides), jurisdiction=where)


def parcel(*, width: float | None, mean: float | None = None) -> LotFacts:
    return LotFacts(
        lot_sqft=12000,
        frontage_ft=60.0,
        lot_width_ft=width,
        avg_lot_width_ft=mean,
        driveway_spacing="clear",
    )


# --- the screen -----------------------------------------------------------


@pytest.mark.parametrize("where", [HILLSBORO, "or/clackamas/canby", "or/washington/king-city"])
def test_a_stated_width_nobody_measured_is_held_outside_wilsonville(where: str) -> None:
    held = run(placed(where, min_lot_width_ft=40), parcel(width=None))

    assert "min_lot_width_ft" in held.unchecked
    assert held.triage is not Triage.green and held.triage is not Triage.red
    assert FACT_UNOBSERVED in held.reasons
    assert any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in held.flags)


def test_a_stated_average_nobody_measured_is_held() -> None:
    held = run(placed(HILLSBORO, min_lot_width_ft=40, **{FIELD: 40}), parcel(width=60.0))

    assert check(held, "min_lot_width_ft").verdict is Verdict.passes
    assert FIELD in held.unchecked
    assert held.triage is not Triage.green and held.triage is not Triage.red


def test_a_measured_lot_is_unchanged() -> None:
    """The control: measured wide, it passes and stays GREEN; measured narrow,
    it fails as it always did. No hold either way."""
    wide = run(placed(HILLSBORO, min_lot_width_ft=40), parcel(width=60.0))
    assert check(wide, "min_lot_width_ft").verdict is Verdict.passes
    assert wide.triage is Triage.green
    assert not any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in wide.flags)

    narrow = run(placed(HILLSBORO, min_lot_width_ft=40), parcel(width=30.0))
    assert check(narrow, "min_lot_width_ft").verdict is not Verdict.passes
    assert narrow.triage is not Triage.green
    assert not any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in narrow.flags)


def test_a_zone_that_states_no_width_holds_nothing() -> None:
    result = run(placed(HILLSBORO, min_lot_width_ft=None), parcel(width=None))

    assert result.triage is Triage.green
    assert not any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in result.flags)


# --- the bridge -----------------------------------------------------------


def row(jurisdiction: str, own: float | None, **more: float | None) -> dict:
    return {
        "jurisdiction": jurisdiction,
        "lot_width_ft": own,
        "lot_widths_json": json.dumps(more) if more else None,
    }


def test_west_linn_reads_its_average_on_the_average_row() -> None:
    """s4's West Linn column is "Average minimum lot width" (side midpoints);
    the front lot line is s4's second width."""
    assert lot_widths(row("west_linn", 82.0, front_line=47.5)) == (47.5, 82.0)
    # The front line not taken: the front-line row is unmeasured (held), and
    # the average is never read against it.
    assert lot_widths(row("west_linn", 82.0)) == (None, 82.0)


def test_wilsonville_reads_the_mean_as_its_average() -> None:
    assert lot_widths(row("wilsonville", 36.0, mean_width=50.0)) == (36.0, 50.0)
    assert lot_widths(row("wilsonville", 36.0)) == (36.0, None)


def test_every_other_city_reads_s4s_one_width() -> None:
    assert lot_widths(row("hillsboro", 61.0)) == (61.0, None)
    assert lot_widths(row("hillsboro", None)) == (None, None)
    assert lot_widths({"jurisdiction": "portland", "lot_width_ft": float("nan")}) == (None, None)


def test_every_second_width_the_bridge_reads_is_one_s4_takes() -> None:
    """The bridge's table and quadfit's config name the same lines, or a
    width would be read that s4 never wrote (and the row held for good)."""
    from pathlib import Path

    import yaml

    path = Path(__file__).resolve().parents[2] / "Lot Analysis" / "quadfit" / "config" / "rules.yaml"
    if not path.exists():
        pytest.skip("quadfit's rules.yaml is not in this checkout")
    juris = yaml.safe_load(path.read_text(encoding="utf-8"))["jurisdictions"]
    for city, lines in WIDTH_LINES.items():
        j = juris[city]
        # A tuple is two lines read as the narrower (Fairview, Multnomah,
        # FOLLOWUPS 232 blindspots-3); None is a row the city does not print.
        names = [
            n
            for value in lines.values()
            if value is not None
            for n in (value if isinstance(value, tuple) else (value,))
        ]
        for name in names:
            if name == "lot_width_ft":
                assert j.get("lot_width_measure"), city
            else:
                assert name in (j.get("extra_width_measures") or []), (city, name)


# --- lot depth: the same rule (coordinator 2026-11-29) ---------------------


def deep(depth: float | None) -> LotFacts:
    return dataclasses.replace(parcel(width=60.0), lot_depth_ft=depth)


def test_a_stated_depth_nobody_measured_is_held() -> None:
    held = run(placed(HILLSBORO, min_lot_depth_ft=90), deep(None))

    assert "min_lot_depth_ft" in held.unchecked
    assert held.triage is not Triage.green and held.triage is not Triage.red
    assert FACT_UNOBSERVED in held.reasons
    assert any(f.code == "MEASURE-LOT-DEPTH" for f in held.flags)


def test_a_measured_depth_is_unchanged() -> None:
    ok = run(placed(HILLSBORO, min_lot_depth_ft=90), deep(120.0))
    assert check(ok, "min_lot_depth_ft").verdict is Verdict.passes
    assert ok.triage is Triage.green
    short = run(placed(HILLSBORO, min_lot_depth_ft=90), deep(70.0))
    assert check(short, "min_lot_depth_ft").verdict is not Verdict.passes
    assert short.triage is not Triage.green
    assert not any(f.code == "MEASURE-LOT-DEPTH" for f in short.flags)


def test_a_zone_that_states_no_depth_holds_nothing_on_it() -> None:
    result = run(placed(HILLSBORO), deep(None))

    assert result.triage is Triage.green
    assert not any(f.code == "MEASURE-LOT-DEPTH" for f in result.flags)
