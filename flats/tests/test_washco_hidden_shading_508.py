"""Lots whose shading the plan maps' own labels cover are held (FOLLOWUPS 508).

The Local Street Connectivity Lands were first read off the printed page, where
a street name, a red dot or a boundary line over the green hid it. Read as the
sheet's own paths, and on the county's own layer of the lands, 115 more lots
are on them. A missed lot is the false-GREEN side.
"""

from __future__ import annotations

import collections
import json

import pytest
from shapely.geometry import Polygon, shape

from flats.rules.loader import AREAS_ROOT
from flats.tests.test_washington_unincorporated import _nb_facts

FACT = "washington_local_street_connectivity"
FILE = AREAS_ROOT / "or/washington/_unincorporated/washington-local-street-connectivity-lots.geojson"

# County taxlots, EPSG:2913. One truly inside for each plan that gained one.
INSIDE = {
    # Under the community plan boundary's stroke.
    "1N122CB05700": ("R-6", [(7612228.2, 697083.8), (7612224.8, 697060.1), (7612221.1, 697034.1),
                             (7612139.2, 697037.4), (7612141.2, 697087.4)]),
    "1N121AA05900": ("R-6", [(7611189.5, 699774.2), (7611199.8, 699738.1), (7611042.0, 699701.2),
                             (7611043.9, 699781.2)]),
    "2S105CC17800": ("R-6", [(7600051.7, 648182.2), (7600049.5, 648114.5), (7600046.7, 648105.1),
                             (7600039.5, 648098.4), (7600030.0, 648096.2), (7599994.0, 648097.2),
                             (7599996.5, 648183.8)]),
    "1S125BD14100": ("R-5", [(7622625.6, 661259.4), (7622622.3, 661164.3), (7622549.8, 661166.6),
                             (7622551.1, 661258.0), (7622564.7, 661261.6)]),
    "1S117CB07200": ("R-9", [(7600749.0, 670315.7), (7600746.2, 670238.8), (7600665.4, 670240.8),
                             (7600652.5, 670245.6), (7600645.0, 670260.8), (7600647.0, 670318.3)]),
}
# The one added lot that was not RED already.
CUT = ("R-6", [(7613592.5, 694304.7), (7613588.8, 694179.7), (7613425.5, 694181.0), (7613429.1, 694306.0)])
# Beside shaded lots; the sheet's line and the county's lie 5 to 15 ft off today's lot line.
BESIDE = {
    "1S110BD11501": ("R-5", [(7613107.0, 677217.4), (7612880.2, 677233.8), (7612816.8, 677376.1),
                             (7612908.0, 677417.0), (7613014.3, 677424.8)]),
    "1N127DC03000": ("R-6", [(7614325.4, 689602.1), (7614202.8, 689606.6), (7614203.0, 689613.6),
                             (7614207.3, 689755.7), (7614329.8, 689750.6)]),
}


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def added(data: dict) -> list[dict]:
    return [f for f in data["features"] if "(FOLLOWUPS 508)" in f["properties"]["why"]]


@pytest.mark.parametrize("lot", INSIDE)
def test_a_lot_whose_shading_a_label_covers_is_held(lot: str) -> None:
    zone, ring = INSIDE[lot]
    assert _nb_facts(zone, Polygon(ring))[FACT] is True


def test_a_lot_the_lands_cut_stays_unanswered() -> None:
    zone, ring = CUT
    assert FACT not in _nb_facts(zone, Polygon(ring))


@pytest.mark.parametrize("lot", BESIDE)
def test_a_lot_beside_the_lands_is_not_held(lot: str) -> None:
    zone, ring = BESIDE[lot]
    assert _nb_facts(zone, Polygon(ring))[FACT] is False


def test_what_each_plan_gained(added: list[dict]) -> None:
    got = collections.Counter((f["properties"]["plan"].split(" ")[0], f["properties"]["answer"]) for f in added)
    assert got == {
        ("Raleigh", "inside"): 1,
        ("Bull", "inside"): 11, ("Bull", "unanswered"): 25,
        ("Aloha", "inside"): 1, ("Aloha", "unanswered"): 21,
        ("Cedar", "inside"): 27, ("Cedar", "unanswered"): 12,
        ("Sunset", "inside"): 1, ("Sunset", "unanswered"): 3,
        ("Bethany", "inside"): 1, ("Bethany", "unanswered"): 12,
    }


def test_no_added_cut_lot_can_read_as_clear(added: list[dict]) -> None:
    """The screen reads a lot as off the lands at a tenth: every stand-in keeps well over it."""
    for f in added:
        p = f["properties"]
        assert not shape(f["geometry"]).is_empty
        if p["answer"] == "unanswered":
            assert 0.14 < p["drawn_share_of_lot"] < 0.86, p["taxlot"]


def test_the_countys_own_layer_draws_the_lands_where_the_sheets_do(data: dict) -> None:
    """382 could not place Metzger's sheet or North Bethany's with every window; the lands' outline does."""
    source = data["source"]
    check = source["placement"]["outline_check"]
    assert "PlanningTheme/MapServer/14" in source["map"]
    assert {"Metzger - Progress", "Bethany"} <= {s["plan"] for s in check["sheets"]}
    assert min(s["share_at_tag"] for s in check["sheets"]) > 2 * check["best_elsewhere_beyond_40_ft"]
    assert check["north_bethany"]
