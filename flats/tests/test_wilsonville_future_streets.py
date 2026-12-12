"""Wilsonville's planned streets (WDC 4.113(.02) A.4 and B.4).

"No structure shall be erected within the required setback for any future
street shown within the City's adopted ... Transportation Systems Plan." The
TSP draws its planned streets only on NO SCALE figures, so they are traced
(Figure 3-2 and the quadrant project figures 5-3 to 5-8, plus the city's own
2012 'Future' lines), each line carrying its class's setback reach and its
figure's fit error. A lot within reach is held open, never refused: the fit
error is wider than the setback (wilsonville-future-streets, 2026-12-05).
"""

from __future__ import annotations

import json

import pytest

from flats.rules.loader import load_rules
from flats.rules.model import Layer

pytestmark = pytest.mark.unit

WV = "or/clackamas/wilsonville"
FILE = "or/clackamas/wilsonville/future-streets.geojson"
FACT = "wilsonville_future_street"
#: The widest required setback from a drawn centreline, by legend class:
#: half the TSP row plus the zone's 20 ft street setback, or 4.177's 25 ft
#: past the row (55 ft from the centreline at the least) for an arterial.
REACH = {"major arterial": 78.5, "minor arterial": 66.0, "collector": 66.5, "main street": 66.5, "local": 53.0, "not in legend": 78.5}


@pytest.fixture(scope="module")
def wilsonville() -> Layer:
    return load_rules()[WV]


def _file() -> dict:
    from flats.rules import loader

    return json.loads((loader.AREAS_ROOT / FILE).read_text(encoding="utf-8"))


def _feature(fid: str):
    from shapely.geometry import shape

    (feat,) = [f for f in _file()["features"] if f["properties"]["id"] == fid]
    return feat["properties"], shape(feat["geometry"])


def _facts(zone: str, lot) -> dict:
    import shapely

    from flats.encode.load import load_trusted
    from flats.ingest.quadfit import observed_facts
    from flats.tests.test_quadfit_bridge import row

    layers = load_trusted(strict=False).rules.layers
    return observed_facts(row(jurisdiction="wilsonville", zone=zone, lot_wkb=shapely.to_wkb(lot)), layers)


def _box(x: float, y: float, half: float = 4.0):
    from shapely.geometry import box

    return box(x - half, y - half, x + half, y + half)


def test_the_planned_streets_are_a_drawn_line_on_every_zone(wilsonville: Layer) -> None:
    area = wilsonville.drawn_areas["future_streets"]
    assert area.condition == FACT
    assert area.file == FILE
    assert area.quote == "or/clackamas/wilsonville/4/4.113.txt#L47,L62"
    assert area.within_ft == 78.5
    # 4.113 governs residential development in every zone.
    assert set(area.zones) == set(wilsonville.zones)


def test_the_file_names_the_adopted_tsp_and_every_line_states_its_reach() -> None:
    data = _file()
    src = data["source"]
    assert src["drawn"] is True
    assert "DocumentCenter/View/2508" in src["map"]
    assert "5c4b351d9876e2636400ba96feac114f2e5e2fe49d993eb2c211860ce16fcff6" in src["map"]
    assert src["quote"] == "or/clackamas/wilsonville/4/4.113.txt#L47,L62"
    feats = data["features"]
    assert len(feats) == 49
    projects = " ".join(f["properties"]["PROJECT"] for f in feats)
    # Every roadway extension the TSP lists that a figure draws as a line.
    for re_no in ("RE-04", "RE-11", "RE-12A", "RE-12C", "RE-13", "RE-14", "RE-15", "RE-16", "RE-17",
                  "RE-P1", "RE-P2", "RE-P3", "RE-P5", "RE-P6", "RE-P15"):
        assert re_no in projects, re_no
    for f in feats:
        p = f["properties"]
        assert f["geometry"]["type"] == "LineString", p["id"]
        assert p["WITHIN_FT"] == REACH[p["CLASS"]], p["id"]
        # A schematic figure's fit error is wider than any setback; a city
        # vector is the only line drawn closer than its setback.
        assert p["EDGE_FT"] >= (10.0 if p["HOW"] == "city_gis_vector" else 60.0), p["id"]
        assert 0 <= p["LINE_BUILT_FT"] <= p["LINE_FT"]


def test_each_line_reaches_its_own_setback_plus_its_own_edge() -> None:
    from flats.geom.drawn import line_reaches, observed_within

    reaches = line_reaches(FILE)
    # 49 stretches, 13 of them released as built since: 36 hold lots.
    assert reaches is not None and len(reaches) == 36
    p, line = _feature("F53-re14#2")  # Basalt Creek Parkway east of its built end, a major arterial
    assert (p["WITHIN_FT"], p["EDGE_FT"]) == (78.5, 205.0)
    mid = line.interpolate(0.5, normalized=True)
    # Due north of the line's middle (it runs east-west).
    inside = _box(mid.x, mid.y + 78.5 + 205.0 - 10.0)
    beyond = _box(mid.x, mid.y + 78.5 + 205.0 + 60.0)
    assert observed_within(inside, FILE, 78.5) is True
    assert observed_within(beyond, FILE, 78.5) is False
    assert observed_within(None, FILE, 78.5) is None


def test_an_old_file_with_no_line_reach_keeps_the_single_distance() -> None:
    from flats.geom.drawn import line_reaches

    assert line_reaches("or/clackamas/oregon-city/thimble-creek-southern-boundary.geojson") is None


def test_a_lot_by_a_planned_street_is_asked_and_one_far_off_is_not() -> None:
    _, line = _feature("F54-re17")  # Brisband Main Street extension, Frog Pond
    mid = line.interpolate(0.5, normalized=True)
    assert _facts("PDR3", _box(mid.x, mid.y))[FACT] is True
    # Old Town, far from every planned line.
    assert _facts("OTR", _box(7616000.0, 600500.0))[FACT] is False


@pytest.mark.parametrize("zone", ["R", "PDR3", "RN", "V", "TC", "FDAHR", "PDI"])
def test_true_holds_the_lot_open_and_false_lifts_it(zone: str) -> None:
    from flats.rules.resolver import RuleSet
    from flats.score.configure import Configuration
    from flats.score.screen import held_open

    res = RuleSet(load_rules()).resolve(WV, zone)
    assert FACT in res.unencoded, zone
    assert FACT in held_open(res, Configuration(conditions=(FACT,)))
    assert FACT not in held_open(res, Configuration())


def test_the_hold_cites_the_code() -> None:
    from flats.rules.loader import CONFIG_ROOT

    text = (CONFIG_ROOT / "or/clackamas/wilsonville.yaml").read_text(encoding="utf-8")
    assert "fact: wilsonville_future_street" in text
    assert "ENCODED 2026-12-05 (wilsonville-future-streets)" in text


def test_a_stretch_built_since_is_released_and_holds_no_lot() -> None:
    """Coordinator call 2026-12-05-wilsonville-built-future-streets: where a
    traced planned street now runs along a public RLIS street of the same
    alignment that carries the planned street's name (within the line's
    edge) or lies within 30 ft of the traced line, the screen measures the
    real street; that stretch holds no lot. A parallel street of another
    name inside a wide figure tolerance releases nothing. Unbuilt stretches
    keep the hold."""
    from flats.geom.drawn import line_reaches, observed_within

    feats = _file()["features"]
    released = [f["properties"] for f in feats if f["properties"].get("RELEASED") is True]
    assert len(released) == 13
    for p in released:
        assert p["BUILT_ALONG"] and all(not n.endswith(("(1600)", "(1700)", "(1800)")) for n in p["BUILT_ALONG"])
        # Named by the coordinator as not the planned street (2026-12-05).
        assert not any(n.startswith(("NUTTING", "GREENHILL")) for n in p["BUILT_ALONG"]), p["id"]
    ids = {f["properties"]["id"] for f in feats}
    # Frog Pond West's collector matched Willow Creek Drive only inside the
    # figure's 135 ft tolerance, under no name of its own: still held whole.
    assert "F54-re12a" in ids and not any(i.startswith("F54-re12a#") for i in ids)
    assert "2026-12-05-wilsonville-built-future-streets" in _file()["source"]["how"]
    # The north end of the Park Place extension, built as Park Place.
    p, line = _feature("F32-tc-main#1")
    assert p["RELEASED"] is True and "PARK PL (1450)" in p["BUILT_ALONG"]
    mid = line.interpolate(0.5, normalized=True)
    lot = _box(mid.x, mid.y)
    assert all(geom.distance(lot) > within + edge for geom, within, edge in line_reaches(FILE))
    assert observed_within(lot, FILE, 78.5) is False
    # The same line's unbuilt stretch still holds a lot on it.
    _, unbuilt = _feature("F32-tc-main#2")
    u = unbuilt.interpolate(0.5, normalized=True)
    assert observed_within(_box(u.x, u.y), FILE, 78.5) is True
