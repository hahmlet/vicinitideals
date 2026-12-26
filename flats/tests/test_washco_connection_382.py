"""Aloha's Local Street Connectivity lands lie where the county drew them (FOLLOWUPS 382).

The county reissued Map 7.2 (page 21) on another sheet's position tag, and our
trace placed its lands 4,992 ft west and 8,502 ft north of true: 647 lots were
held by lands that are not there. Dropping land is the false-GREEN side, so
most of these tests hold what must stay held.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import Polygon, shape

from flats.rules.loader import AREAS_ROOT
from flats.tests.test_washington_unincorporated import _nb_facts

FACT = "washington_local_street_connectivity"
FILE = AREAS_ROOT / "or/washington/_unincorporated/washington-local-street-connectivity-lots.geojson"
ALOHA = "Aloha - Reedville - Cooper Mountain"
#: How far page 21's lands lay from their true place.
SHIFT = (4992.0, -8502.0)

# County taxlots, fetched 2026-12-23, EPSG:2913.
OUTSIDE = {
    "1S213CB04900": ("R-5", [(7590845.3, 670279.8), (7590777.3, 670281.3), (7590772.4, 670279.6),
                             (7590766.8, 670274.3), (7590764.6, 670266.8), (7590756.3, 670124.5),
                             (7590841.3, 670120.1)]),
    "1S213AC06200": ("R-5", [(7593246.0, 671733.4), (7593096.7, 671742.7), (7593092.2, 671652.8),
                             (7593241.8, 671643.7)]),
}
INSIDE = {
    "1S107CD03000": ("R-9", [(7597842.1, 673498.5), (7597844.4, 673585.7), (7597619.8, 673593.6),
                             (7597617.4, 673506.4)]),
    # Green on page 21 alone: page 22 prints "175TH AVE" over it.
    "1S130BD15100": ("R-6", [(7597379.5, 661126.3), (7597311.7, 661128.8), (7597311.0, 661096.4),
                             (7597378.8, 661094.0)]),
}
#: "KEMMER RD" is printed over it: unanswered on the sheets, on the lands by the county's layer (508).
HIDDEN = ("R-6", [(7594909.7, 660325.4), (7594899.8, 660329.1), (7594897.2, 660250.9), (7594795.3, 660253.9),
                  (7594764.9, 660243.8), (7594763.0, 660184.8), (7594904.9, 660180.7)])


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("lot", OUTSIDE)
def test_a_lot_only_the_misplaced_sheet_held_is_off_the_lands(lot: str) -> None:
    zone, ring = OUTSIDE[lot]
    assert _nb_facts(zone, Polygon(ring))[FACT] is False


@pytest.mark.parametrize("lot", INSIDE)
def test_a_lot_truly_in_the_lands_is_still_held(lot: str) -> None:
    zone, ring = INSIDE[lot]
    assert _nb_facts(zone, Polygon(ring))[FACT] is True


def test_a_lot_a_street_name_hides_is_read_from_the_countys_layer() -> None:
    zone, ring = HIDDEN
    assert _nb_facts(zone, Polygon(ring))[FACT] is True


def test_no_aloha_land_is_left_where_only_the_bad_tag_put_it(data: dict) -> None:
    """Cooper Mountain's biggest patch (SW Kemmer Rd) stood, on the bad tag, over
    the blocks north of SW Kinnaman Rd, which no sheet shades."""
    from shapely.ops import unary_union

    lands = [shape(f["geometry"]) for f in data["features"] if f["properties"]["plan"] == ALOHA]
    by = {f["properties"]["taxlot"]: shape(f["geometry"]) for f in data["features"]}
    true = by["1S130BD07000"].centroid
    assert unary_union(lands).buffer(60).contains(true)
    ghost = type(true)(true.x - SHIFT[0], true.y - SHIFT[1])
    assert min(g.distance(ghost) for g in lands) > 500


def test_every_traced_sheet_meets_the_countys_taxlot_lines(data: dict) -> None:
    """A tag's residual measures a sheet against itself; each sheet is placed only
    where the printed taxlot lines meet the county's (scripts/flats_sheet_placement.py)."""
    source = data["source"]
    sheets = source["placement"]["sheets"]
    assert {s["plan"] for s in sheets} == {f["properties"]["plan"] for f in data["features"]}
    off = [s for s in sheets if s["windows_at_tag"] == 0]
    assert [(s["plan"], s["page"]) for s in off] == [(ALOHA, 21)]
    assert off[0]["placed_by"] == "page 22's position tag" and off[0]["windows_at_placed"] == off[0]["windows"]
    assert tuple(off[0]["sheet_lies_from_its_tag_ft"]) == SHIFT
    for s in sheets:
        assert max(s["best_share_at_tag"], s.get("best_share_at_placed", 0)) > 0.6, s


def test_only_a_hidden_lot_the_lot_table_dropped_keeps_the_old_trace(data: dict) -> None:
    """26 were held for a label over them; the county's layer has since read every one still in the table."""
    hidden = [f["properties"] for f in data["features"] if "hides the lot on the map" in f["properties"]["why"]]
    assert [p["taxlot"] for p in hidden] == ["1S130BD11700"]
    assert (hidden[0]["answer"], hidden[0]["drawn_share_of_lot"], hidden[0]["read_from"]) == (
        "unanswered", 0.5, "adopted map")
