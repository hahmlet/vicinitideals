"""Estacada's Airport Safety and Compatibility overlay, held (FOLLOWUPS 204,
overlays-204, 2026-11-30).

EMC 16.54 limits housing around Valley View Airport: none in the runway
protection zone or the transitional surface, 1 to 4 units an acre in the
approach surface, and in the airport direct impact area (within 5,000 ft of
the runway) "L", allowed only under limited circumstances the Residential
row names no note for. No published map draws the surfaces, so they are
built here from 16.08.010's definitions on the FAA's runway polygon, each
grown 25 ft, and a lot inside or cut is held YELLOW, never GREEN.

What is guarded: the quotes say what the hold claims; the file carries drawn
provenance, its four parts and their sizes; every zone whose quadplex can
open is qualified by the hold; a lot inside the direct impact area reads the
hold and one well outside does not; and the same lot is GREEN with the hold
lifted and YELLOW with it on.
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest
import shapely
from shapely.geometry import box, shape

from flats.designs.model import load_catalog
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules import loader
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.flags import fact_code

pytestmark = pytest.mark.unit

EST = "or/clackamas/estacada"
HOLD = "estacada_airport_overlay"
FILE = f"{EST}/asc-airport-overlay-hold.geojson"
TABLE = f"{EST}/16.54/16.54.050.txt#L9,L12,L27,L45,L47,L64"
#: Every Estacada zone block whose quadplex_allowed is true or has a variant
#: that makes it true (the rest are RED on the use table already).
OPENING = {"C-2", "CMU", "R-3", "R-2", "NCR", "D", "C-1"}


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def _doc() -> dict:
    return json.loads((loader.AREAS_ROOT / FILE).read_text(encoding="utf-8"))


def _part(name: str):
    (f,) = [f for f in _doc()["features"] if f["properties"]["PART"] == name]
    return shape(f["geometry"])


def test_the_quotes_say_what_the_hold_claims() -> None:
    store = ProvenanceStore()
    dia = " ".join(store.quote(f"{EST}/16.08/16.08.010.txt#L42").split())
    assert "the area located within 5,000 feet of an airport runway" in dia
    assert _doc()["source"]["says"] in dia
    table = store.quote(TABLE)
    assert "Residential" in table and "No structures shall be allowed within the Runway Protection Zone" in table
    assert "L = Use is allowed under Limited circumstances" in table
    assert "Residential densities within approach surfaces shall not exceed" in table
    assert "Within the transitional surface, residential uses and athletic fields are not permitted" in table
    rpz = " ".join(store.quote(f"{EST}/16.08/16.08.010.txt#L466-L468").split())
    assert "1,000" in rpz and "700" in rpz


def test_the_file_carries_drawn_provenance_and_four_parts() -> None:
    doc = _doc()
    src = doc["source"]
    assert src["drawn"] is True and src["built_on"] == "2026-11-30"
    assert "OBJECTID 12640" in src["runway"] and "HUMAN_TODO 30" in src["why"]
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    props = {f["properties"]["PART"]: f["properties"] for f in doc["features"]}
    assert set(props) == {"rpz", "approach", "transitional_bound", "direct_impact_area"}
    for p in props.values():
        assert p["drawn"] is True and p["EDGE_FT"] == 0.0 and p["GROWN_FT"] == 25.0
    for name in props:
        g = _part(name)
        assert g.is_valid and not g.is_empty


def test_the_parts_have_the_code_s_sizes() -> None:
    # Runway protection zone: 1,000 ft long, 250 to 700 ft wide, at each end,
    # grown 25 ft: two trapezoids of 475,000 sq ft and their rim.
    rpz = _part("rpz")
    assert 950_000 < rpz.area < 1_150_000
    # The direct impact area: within 5,000 ft (plus 25) of a 3,780 ft runway.
    dia = _part("direct_impact_area")
    r = 5_025.0
    stadium = math.pi * r * r + 2 * r * 3_780
    assert abs(dia.area - stadium) / stadium < 0.01
    # Every other part lies in the direct impact area or past the runway's end.
    assert rpz.difference(dia).area < 1.0
    assert _part("approach").area > 7_000_000


def test_every_opening_zone_is_held_and_asked(corpus) -> None:
    layer = loader.load_rules()[EST]
    area = layer.drawn_areas["airport_safety_overlay"]
    assert area.condition == HOLD and set(area.zones) == OPENING
    for name, zone in layer.zones.items():
        q = zone.values.get("quadplex_allowed")
        if name in OPENING:
            assert q.qualified_by == HOLD, name
            assert "16.54.050 Table 1" in q.qualified_cite and q.qualified_quote == TABLE
        elif q is not None:
            assert q.value is False and not q.variants, name


def _lot(corpus, x: float, y: float, w: float = 100.0, d: float = 200.0, zone: str = "CMU"):
    x0, y0 = x - w / 2, y - d / 2
    edges = [
        [x0, y0, x0 + w, y0, "F"],
        [x0 + w, y0, x0 + w, y0 + d, "S"],
        [x0 + w, y0 + d, x0, y0 + d, "R"],
        [x0, y0 + d, x0, y0, "S"],
    ]
    r = {
        "TLID": "34E17D00100",
        "jurisdiction": "estacada",
        "zone": zone,
        "tier": "A",
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "front_bearings_json": "[0.0]",
        "fronts_cul_de_sac": False,
        "split_zone": False,
        "ovl_fema_sfha": False,
        "ovl_fema_floodway": False,
        "sewer_main_dist_ft": 12.0,
        "in_sewer_district": None,
        # Estacada spaces driveways from intersections (FOLLOWUPS 169); a
        # lot the reading cleared, so the hold is the only thing asked.
        "driveway_spacing": "clear",
        "wkb": shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + w - 5, y0 + d - 15)),
        "lot_wkb": shapely.to_wkb(box(x0, y0, x0 + w, y0 + d)),
    }
    return lot_from_row(r, corpus.layers)


def _inside_dia_only():
    """A point in the direct impact area, clear of the other three parts."""
    dia = _part("direct_impact_area")
    rest = shapely.union_all([_part(n) for n in ("rpz", "approach", "transitional_bound")])
    pt = dia.difference(rest.buffer(400)).buffer(-400).representative_point()
    return pt.x, pt.y


def test_a_lot_inside_reads_the_hold_and_one_well_outside_does_not(corpus) -> None:
    assert _lot(corpus, *_inside_dia_only()).observed.get(HOLD) is True
    minx, miny, _, _ = _part("direct_impact_area").bounds
    assert _lot(corpus, minx - 2_000, miny - 2_000).observed.get(HOLD) is False


def _screen(corpus, lot):
    (s,) = screen_lot(
        lot,
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=30.0,
    )
    return s.signed


def test_an_inside_lot_green_without_the_hold_is_yellow_with_it(corpus) -> None:
    lot = _lot(corpus, *_inside_dia_only())
    assert lot.observed.get(HOLD) is True
    off = {k: False for k, v in lot.observed.items() if v is None}
    held = dataclasses.replace(lot, observed={**lot.observed, **off})
    clear = dataclasses.replace(held, observed={**held.observed, HOLD: False})
    assert _screen(corpus, clear).colour is flag_plan.Colour.green
    held_screen = _screen(corpus, held)
    assert held_screen.colour is flag_plan.Colour.yellow
    assert fact_code(HOLD) in {f.code for f in held_screen.flags}
