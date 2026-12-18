"""Forest Grove and Molalla lot width, measured on the line each code names (fg-molalla-width).

Until 2026-12-14 neither city had a width measure in quadfit's config, so s4
measured no width there and every lot whose zone states one was held
(MEASURE-LOT-WIDTH-LINE). The rel19 bound found every Forest Grove and Molalla
yellow held on it.

* Forest Grove R-5, R-7, RM, RH: Tables 3-3 and 3-4, footnote [1], "Lot width
  is measured at the front building line" -- s4's ``building_line`` at the
  zone's front setback (17.3.130 B: "a minimum width at the front setback line
  is required"). Depth: midpoint to midpoint (17.12.210 L.j).
* Forest Grove CC: Table 3-9 has no footnote, so the glossary's average across
  the building envelope answers it, read on its bounds (least, most).
* Molalla: lot width is defined nowhere, so its row is read on its bounds.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import WIDTH_BOUNDS, ZONE_WIDTH_LINES, lot_dim_bounds, lot_widths  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "flats" / "provenance" / "docs" / "or"


def row(city: str, zone: str, own: float | None, **more: float | None) -> dict:
    return {
        "jurisdiction": city,
        "zone": zone,
        "tier": "A",
        "lot_width_ft": own,
        "lot_widths_json": json.dumps(more) if more else None,
    }


def line(path: str, n: int) -> str:
    return (DOCS / path).read_text(encoding="utf-8").splitlines()[n - 1]


# --- the stored text the encoding rests on ----------------------------------


def test_forest_grove_tables_measure_width_at_the_front_building_line() -> None:
    for n in (58, 85):
        assert line("washington/forest-grove/17.3/17.3.130.txt", n) == (
            "[1] Lot width is measured at the front building line."
        )
    assert "minimum width at the front setback line is required" in line(
        "washington/forest-grove/17.3/17.3.130.txt", 23
    )
    assert "Triplex and quadplex                        12 feet" in line(
        "washington/forest-grove/17.3/17.3.130.txt", 107
    )


def test_forest_grove_glossary_width_depth_and_front() -> None:
    gloss = "washington/forest-grove/17.12/17.12.210.txt"
    assert line(gloss, 357).startswith("The average horizontal distance between the side lot lines")
    assert line(gloss, 344).startswith("The distance from the midpoint of the front lot line")
    assert "the shortest of the two property lines which abut the street" in line(gloss, 331)


def test_forest_grove_cc_table_has_no_measuring_footnote() -> None:
    text = (DOCS / "washington/forest-grove/17.3/17.3.330.txt").read_text(encoding="utf-8")
    assert "Minimum Lot Width" in text
    assert "building line" not in text.lower()


def test_molalla_defines_no_lot_width() -> None:
    """Whole-code grep: Molalla's text names "lot width" only in the table rows,
    the flag-lot sentence and the lot-size-averaging/conditional-use lists."""
    hits = []
    for p in (DOCS / "clackamas/molalla").glob("mdc.*.txt"):
        for t in p.read_text(encoding="utf-8").splitlines():
            if "lot width" in t.lower():
                hits.append(t.strip())
    assert hits
    for t in hits:
        assert "means" not in t.lower() and "measured" not in t.lower(), t
    assert "the front lot line is the shortest of the lot lines that abut a street" in line(
        "clackamas/molalla/17-5.1/17-5.1.030.txt", 436
    )


# --- quadfit's config -------------------------------------------------------


def _juris() -> dict:
    import yaml

    path = ROOT / "Lot Analysis" / "quadfit" / "config" / "rules.yaml"
    if not path.exists():
        pytest.skip("quadfit's rules.yaml is not in this checkout")
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jurisdictions"]


def test_quadfit_measures_forest_grove_at_the_building_line() -> None:
    fg = _juris()["forest_grove"]
    assert fg["lot_width_measure"] == "building_line"
    assert fg["lot_depth_measure"] == "midpoints"
    assert fg["front_lot_line_rule"] == "narrowest"
    assert fg["extra_width_measures"] == ["band_least", "band_most"]


def test_quadfit_takes_molallas_band_and_no_one_line() -> None:
    mo = _juris()["molalla"]
    assert mo.get("lot_width_measure") is None
    assert mo.get("lot_depth_measure") is None
    assert mo["front_lot_line_rule"] == "narrowest"
    assert mo["extra_width_measures"] == ["band_least", "band_most"]


def test_every_bound_the_bridge_reads_is_one_s4_takes() -> None:
    juris = _juris()
    for city, named in WIDTH_BOUNDS.items():
        for pair in named.values():
            for m in pair:
                assert m in (juris[city].get("extra_width_measures") or []), (city, m)


# --- the bridge -------------------------------------------------------------


@pytest.mark.parametrize("zone", ["R-5", "R-7", "RM", "RH"])
def test_forest_grove_residential_reads_the_building_line_width(zone: str) -> None:
    r = row("forest_grove", zone, 52.0, band_least=41.0, band_most=60.0)
    assert lot_widths(r) == (52.0, None)
    # The bounds are there too, but a measured point always wins in the screen.
    assert lot_dim_bounds(r) == ((41.0, 60.0), None, None)


def test_forest_grove_cc_reads_its_bounds_not_the_building_line() -> None:
    assert ZONE_WIDTH_LINES[("forest_grove", "CC")] == (None, None, None)
    r = row("forest_grove", "CC", 52.0, band_least=48.0, band_most=60.0)
    assert lot_widths(r) == (None, None)
    assert lot_dim_bounds(r) == ((48.0, 60.0), None, None)


def test_molalla_reads_its_bounds() -> None:
    r = row("molalla", "R-2", math.nan, band_least=81.2, band_most=95.0)
    assert lot_widths(r) == (None, None)
    assert lot_dim_bounds(r) == ((81.2, 95.0), None, None)


def test_an_unmeasured_band_is_no_bound() -> None:
    assert lot_dim_bounds(row("molalla", "R-3", None, band_least=None, band_most=None)) == (None, None, None)
    assert lot_dim_bounds(row("forest_grove", "CC", None)) == (None, None, None)
