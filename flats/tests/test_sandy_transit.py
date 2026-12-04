"""Sandy's transit streets, for the 25 ft entrance (lane sandy-transit,
2026-12-04).

SDC 17.82.10: a transit street is "any street designated as a collector or
arterial, or other streets meeting the 'transit street' definition in the 2020
Sandy Transit Master Plan" (sandy/17.82/17.82.10.txt#L5). Until this lane the
25 ft (17.82.20 A.2 with B) was held on every street, because no map was held.

* The 2023 TSP's Figure 13 is traced onto Metro's centrelines
  (flats/config/areas/or/clackamas/sandy/transit-streets.geojson); the TSP
  reads every other city street local (tsp.2023.functional-class.txt#L43-L45).
* The 2020 plan prints no definition: it reports the 2009 plan's "any street
  down which existing or planned fixed route transit runs" and calls
  collectors and arterials "a reasonable interpretation"
  (tmp.2020.transit-street.txt#L1-L15). Every bus route the GTFS feeds draw is
  therefore held as MAYBE (transit-streets-unclassified.geojson).
* A lot whose every street reads clear owes no maximum; a reached street, a
  MAYBE street, a hidden line or a lot off the map is held YELLOW, never RED.
"""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import Polygon

from flats.encode.load import load_trusted
from flats.geom import pdx_transit as pt
from flats.ingest import quadfit
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, TRANSIT_OR_DISTRICT
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

SANDY = "or/clackamas/sandy"
RULE = {"setback_front_max_ft": 25, "setback_front_max_streets": TRANSIT_OR_DISTRICT}

#: An 80 x 120 ft lot 30 ft east of Kimberly Dr's centreline (RLIS 310336), a
#: local street no line of either file runs beside.
KIMBERLY = [(7750678.4, 634853.8), (7750677.6, 634773.8), (7750797.6, 634772.5), (7750798.4, 634852.5)]
#: The same lot 30 ft off Bluff Rd, a minor arterial on Figure 13.
BLUFF = [(7747368.5, 635066.4), (7747364.8, 634986.5), (7747484.7, 634980.9), (7747488.4, 635060.8)]


def _line(path: str, n: int) -> str:
    return ProvenanceStore().text_path(path).read_text(encoding="utf-8").splitlines()[n - 1]


def _reach(pts):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
    edges = _edges(
        [(x0, y0, x1, y1, F), (x1, y1, x2, y2, S), (x2, y2, x3, y3, R), (x3, y3, x0, y0, S)],
        [math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360],
    )
    tm, districts = pt.front_max_map(pt.SANDY)
    return pt.front_max_reach(tm, districts, Polygon(pts), quadfit._front_max_chains(edges), edges)


# --- the encoding -------------------------------------------------------------


@pytest.mark.parametrize("zone", ["R-1", "R-2", "R-3"])
def test_the_entrance_is_held_only_on_the_mapped_transit_streets(zone: str) -> None:
    got = load_trusted(strict=False).rules.resolve(SANDY, zone, ())
    assert got.get("setback_front_max_ft") == 25
    assert got.get("setback_front_max_streets") == TRANSIT_OR_DISTRICT


def test_the_quoted_lines_print_the_definitions() -> None:
    assert "collector or arterial" in _line("or/clackamas/sandy/17.82/17.82.10.txt", 5)
    assert "principal arterial is US 26" in _line("or/clackamas/sandy/tsp.2023.functional-class.txt", 17)
    assert "are classified as Local Streets" in _line("or/clackamas/sandy/tsp.2023.functional-class.txt", 45)
    tmp = "or/clackamas/sandy/tmp.2020.transit-street.txt"
    assert _line(tmp, 1).startswith("Redefining")
    assert "existing or planned fixed" in _line(tmp, 4)
    assert "reasonable interpretation" in _line(tmp, 15)


# --- the maps -----------------------------------------------------------------


def test_the_traced_file_holds_the_figure_s_classes() -> None:
    data = json.loads((AREAS_ROOT / pt.SANDY_TRACED).read_text(encoding="utf-8"))
    src = data["source"]
    assert src["drawn"] is True and src["count"] == len(data["features"])
    names = {f["properties"]["StreetName"]: f["properties"]["Transit"] for f in data["features"]}
    assert names["PROCTOR BLVD"] == "PA" and names["PIONEER BLVD"] == "PA"
    assert names["BLUFF RD"] == "MA" and names["DUBARKO RD"] == "MA"
    assert names["MEINIG AVE"] in ("C", "MA") and names["JEWELBERRY AVE"] == "C"
    assert set(names.values()) <= set(pt.SANDY_CLASS_WORDS)


def test_every_bus_route_of_both_feeds_is_held_as_maybe() -> None:
    data = json.loads((AREAS_ROOT / pt.SANDY_UNCLASSIFIED).read_text(encoding="utf-8"))
    routes = {f["properties"]["route"] for f in data["features"] if "route" in f["properties"]}
    assert {"SS", "SAM Shopper Shuttle"} <= routes
    assert all(f["properties"]["Transit"] == "UNK" and f["properties"]["held"] for f in data["features"])


def test_only_sandy_and_portland_have_a_map() -> None:
    tm, districts = pt.front_max_map(pt.SANDY)
    assert districts is pt.NO_DISTRICTS and len(tm.transit.lines) > 300
    assert pt.front_max_map("gresham") is None


def test_a_lot_on_a_local_street_is_clear_and_one_on_bluff_rd_is_reached() -> None:
    assert _reach(KIMBERLY) == ((False,), False)
    assert _reach(BLUFF) == ((True,), False)


# --- the screen ---------------------------------------------------------------


def test_a_building_far_back_on_a_clear_street_owes_nothing() -> None:
    got = run(facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=(False,)), rules(**RULE))
    assert check(got, FRONT_MAX) is None and FRONT_MAX not in got.unchecked
    assert got.colour is Colour.green


def test_beyond_25_ft_on_a_reached_street_is_yellow_never_red() -> None:
    got = run(facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=(True,)), rules(**RULE))
    assert got.colour is Colour.yellow
    assert not got.binds
    within = run(facts(front_max_streets=((True, 22.0, 22.0, 0.0),), front_max_tried=True, front_max_reach=(True,)), rules(**RULE))
    assert check(within, FRONT_MAX).verdict is Verdict.passes


def test_off_the_map_or_beside_a_hidden_line_is_held() -> None:
    off = run(facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=None), rules(**RULE))
    assert off.colour is Colour.yellow
    hidden = run(
        facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=(False,), front_max_reach_hidden=True),
        rules(**RULE),
    )
    assert hidden.colour is Colour.yellow
