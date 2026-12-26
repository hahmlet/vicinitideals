"""Local Street Connectivity lands read from the county's own layer (FOLLOWUPS 508).

The lots were traced from the drawn plan maps, whose labels cover part of the
shading, so some lots on the lands were left unanswered and the shaded edge of
a lot just off them was dropped. The county's layer settles them. Where it and
an adopted sheet differ the adopted sheet wins, and what neither settles stays
unanswered: a lot wrongly read as off the lands is the false-GREEN side.
"""

from __future__ import annotations

import collections
import json

import pytest
from shapely.geometry import Polygon, shape

from flats.geom.drawn import EDGE_MIN_SQFT, INSIDE_SHARE, OUTSIDE_SHARE, edge_piece, load_area
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_washington_unincorporated import _nb_facts
from scripts import flats_washco_connectivity as build

FACT = "washington_local_street_connectivity"
AREA = "or/washington/_unincorporated/washington-local-street-connectivity-lots.geojson"

# County taxlots, EPSG:2913.
#: 9814 NW Leahy Rd and 10535 NW Thompson Rd: street names printed over them.
LABELLED = {
    "1N135CD00400": ("R-5", [(7618301.6, 685026.9), (7618295.5, 684756.9), (7618182.5, 684752.5),
                             (7618189.1, 685043.4), (7618301.9, 685039.9)]),
    "1N127AA01200": ("R-6", [(7616838.3, 693520.9), (7616828.4, 693161.7), (7616752.1, 693228.5),
                             (7616730.3, 693246.0), (7616707.2, 693261.8), (7616682.8, 693275.7),
                             (7616657.5, 693287.5), (7616631.2, 693297.3), (7616638.1, 693526.8)]),
}
#: North Bethany's west edge: Map 19 shades it, the county's layer does not reach it.
MAP_WINS = ("R-6 NB", [(7598559.0, 702908.4), (7598556.4, 702816.4), (7598510.5, 702817.8), (7598512.3, 702909.7)])
#: 19037 SW Gassner Rd: 12 percent shaded.
CUT = ("R-6", [(7593311.8, 662397.6), (7593332.8, 662328.5), (7593311.8, 662196.9), (7593213.7, 662200.1),
               (7593215.1, 662400.3)])
#: 11425 NW Melody Ln: 9.6 percent shaded, so off the lands with a shaded edge.
EDGE = ("R-6", [(7614325.4, 689602.1), (7614202.8, 689606.6), (7614203.0, 689613.6), (7614207.3, 689755.7),
                (7614329.8, 689750.6)])


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads((AREAS_ROOT / AREA).read_text(encoding="utf-8"))


@pytest.mark.parametrize("lot", LABELLED)
def test_a_lot_a_label_hides_is_on_the_lands(lot: str) -> None:
    zone, ring = LABELLED[lot]
    assert _nb_facts(zone, Polygon(ring))[FACT] is True


def test_the_adopted_map_wins_where_the_layer_stops_short(data: dict) -> None:
    zone, ring = MAP_WINS
    assert _nb_facts(zone, Polygon(ring))[FACT] is True
    wins = [f["properties"] for f in data["features"]
            if f["properties"]["read_from"] == build.MAP and f["properties"].get("layer_share") is not None]
    assert len(wins) == 14 and {p["answer"] for p in wins} == {"inside"}
    assert sorted(p["taxlot"] for p in wins) == sorted(
        t for lots in data["source"]["county_layer"]["adopted_map_wins"].values() for t in lots)


def test_a_lot_neither_source_settles_is_unanswered() -> None:
    zone, ring = CUT
    assert FACT not in _nb_facts(zone, Polygon(ring))


def test_the_shaded_edge_of_a_lot_off_the_lands_is_there_for_the_plan_to_meet() -> None:
    """The trace dropped it, so a building on shaded ground could read GREEN (ruling 2026-10-14-split-zones)."""
    zone, ring = EDGE
    lot = Polygon(ring)
    assert _nb_facts(zone, lot)[FACT] is False
    piece = edge_piece(lot, load_area(AREA), False)
    assert piece is not None and 1500 < piece.area < 2000


def test_every_lot_says_which_source_its_answer_rests_on(data: dict) -> None:
    got = collections.Counter(f["properties"]["read_from"] for f in data["features"])
    assert got == data["source"]["county_layer"]["read_from"]
    assert set(got) == {build.LAYER, build.MAP, build.BOTH}
    for f in data["features"]:
        p = f["properties"]
        if p["answer"] == "edge":
            assert p["layer_share"] <= OUTSIDE_SHARE and max(p["sheet_share"] or [0]) <= 0.25, p["taxlot"]
            assert shape(f["geometry"]).area >= EDGE_MIN_SQFT - 1, p["taxlot"]


def test_the_builder_and_the_screen_use_the_same_lines() -> None:
    assert (build.INSIDE, build.OUTSIDE, build.EDGE_SQFT) == (INSIDE_SHARE, OUTSIDE_SHARE, EDGE_MIN_SQFT)


@pytest.mark.parametrize(("raw", "core", "sheets", "nb", "want"), [
    (1.0, 1.0, [1.0], False, ("inside", build.BOTH)),
    (0.88, 0.97, [0.96, 0.99], False, ("inside", build.BOTH)),
    (1.0, 1.0, [], False, ("inside", build.LAYER)),
    # Layer says in, every sheet says clearly not: the adopted map is not overruled.
    (1.0, 1.0, [0.0], False, ("unanswered", build.BOTH)),
    # The sheets say in and the layer falls well short.
    (0.0, 0.0, [1.0], True, ("inside", build.MAP)),
    (0.76, 0.86, [1.0, 1.0], False, ("unanswered", build.BOTH)),
    (0.6, 0.7, [1.0, 1.0], False, ("inside", build.MAP)),
    # One sheet of two is not the adopted map speaking clearly.
    (0.0, 0.0, [0.0, 1.0], False, ("unanswered", build.BOTH)),
    (0.0, 0.0, [0.05], False, ("outside", build.BOTH)),
    (0.0, 0.0, [0.6], False, ("unanswered", build.BOTH)),
    (0.124, 0.047, [0.098], False, ("unanswered", build.BOTH)),
    (0.0, 0.0, [], False, ("outside", build.LAYER)),
    (0.5, 0.5, [], False, ("unanswered", build.LAYER)),
])
def test_judge(raw: float, core: float, sheets: list[float], nb: bool, want: tuple[str, str]) -> None:
    assert build.judge(raw, core, sheets, north_bethany=nb) == want


def test_a_layer_asked_for_in_the_lots_own_projection_is_refused(tmp_path) -> None:
    """The server adds a 2 ft datum step when asked for EPSG:2913 (FOLLOWUPS 398)."""
    path = tmp_path / "lands.json"
    path.write_text(json.dumps({"spatialReference": {"wkid": 2913}, "features": []}), encoding="utf-8")
    with pytest.raises(SystemExit, match="2269"):
        build.read_lands(path)


def test_a_hole_in_the_lands_is_not_land(tmp_path) -> None:
    ring = [[0, 0], [0, 100], [100, 100], [100, 0], [0, 0]]
    hole = [[40, 40], [60, 40], [60, 60], [40, 60], [40, 40]]
    path = tmp_path / "lands.json"
    path.write_text(json.dumps({"spatialReference": {"wkid": 2269}, "features": [
        {"attributes": {"PLAN_": "Bethany"}, "geometry": {"rings": [hole, ring]}}]}), encoding="utf-8")
    ((plan, land),) = build.read_lands(path)
    assert (plan, land.area) == ("Bethany", 9600)
