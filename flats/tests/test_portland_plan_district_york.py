"""Portland's York plan district (33.597), FOLLOWUPS 222 (2026-11-28).

The completeness check found York never read. The full chapter is now stored
(or/multnomah/portland/33.597.txt) and read end to end: "The nonresidential
use requirement applies on sites in the EX zone" (33.597.135.A), and in
Subdistricts B and C, D, and E and F alike at least .5 sq ft of floor area
must be in a non-residential use for each sq ft of site area, adjustments
prohibited. Four homes have none. The hold first took the whole outline;
it is cut to the EX land the rule reaches, Subdistricts B, D, E and F
(plan-subdistricts.geojson): A and C are EG1 on the city's zoning map.
Held, never a GREEN and never a RED on this alone (a covenant may move the
requirement to another building, 135.D.1.c).

What is guarded: the quoted lines say what the hold claims; Subdistricts B,
D, E and F are in the tracing and A is not; a lot drawn inside Subdistrict D
reads the hold true, and the same lot, unheld, is GREEN where held it is
YELLOW; a lot inside Subdistrict A does not read it; and the cites name
135's D.2.a and D.3.a.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
import shapely
from shapely.geometry import box, shape
from shapely.ops import unary_union

from flats.designs.model import load_catalog
from flats.geom.drawn import load_area
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules import loader
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.flags import fact_code

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
HOLD = "pdx_plan_district_unmeasured"
TRACING = f"{PORTLAND}/plan-district-unmeasured-lots.geojson"
QUOTE = "or/multnomah/portland/33.597.txt#L87-L88,L109,L111-L113,L144-L145,L185-L186"


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def _york():
    data = json.loads((loader.AREAS_ROOT / f"{PORTLAND}/plan-districts.geojson").read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in data["features"] if f["properties"]["PLDIST"] == "YO"])


def _sub(letter: str):
    data = json.loads((loader.AREAS_ROOT / f"{PORTLAND}/plan-subdistricts.geojson").read_text(encoding="utf-8"))
    (g,) = [
        shape(f["geometry"])
        for f in data["features"]
        if f["properties"]["PLDIST"] == "YO" and f["properties"]["SUBDIST"] == f"SUBDISTRICT {letter}"
    ]
    return g


def test_the_quote_says_ex_half_a_square_foot_and_no_adjustments() -> None:
    text = " ".join(ProvenanceStore().quote(QUOTE).split())
    assert "applies on sites in the EX zone" in text
    assert "In subdistricts B and C, at least .5 square feet of floor area must be in a" in text
    assert "In Subdistrict D, at least .5 square feet" in text
    assert "In Subdistricts E and F, at least .5 square feet" in text
    assert "Adjustments to the regulation in the section are prohibited" in text


def test_the_ex_subdistricts_are_in_the_tracing_and_a_is_not() -> None:
    york, traced = _york(), load_area(TRACING)
    bdef = unary_union([_sub(k) for k in "BDEF"]).intersection(york)
    assert bdef.area > 40 * 43_560
    assert traced.buffer(1.0).contains(bdef)
    a = _sub("A")
    assert traced.intersection(a).area < 0.01 * a.area
    assert traced.intersection(york).area < bdef.area + 43_560


def test_the_tracing_and_the_cites_name_york() -> None:
    src = json.loads((loader.AREAS_ROOT / TRACING).read_text(encoding="utf-8"))["source"]
    assert "York (33.597), Subdistricts B, D, E and F" in src["map"] and "york" in src["inputs"]
    portland = loader.load_rules()[PORTLAND]
    (area,) = [a for a in portland.drawn_areas.values() if a.condition == HOLD]
    assert "33.597.135.A, C, D.1.a, D.2.a, D.3.a" in (area.cite or "") and "EX" in area.zones
    assert "EG1" not in area.zones
    import yaml

    raw = yaml.safe_load((loader.CONFIG_ROOT / f"{PORTLAND}.yaml").read_text(encoding="utf-8"))
    assert "33.597.135.A, D.1.a, D.2.a and D.3.a" in raw["zones"]["EX"]["quadplex_allowed"]["qualified_by"]["cite"]


def _york_lot(corpus, w: float = 100.0, d: float = 200.0, zone: str = "EX", sub: str = "D"):
    pt = _sub(sub).representative_point()
    x0, y0 = pt.x - w / 2, pt.y - d / 2
    edges = [
        [x0, y0, x0 + w, y0, "F"],
        [x0 + w, y0, x0 + w, y0 + d, "S"],
        [x0 + w, y0 + d, x0, y0 + d, "R"],
        [x0, y0 + d, x0, y0, "S"],
    ]
    r = {
        "TLID": "1N1E00AA  -00100",
        "jurisdiction": "portland",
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
        # TRN-10.40 Table 1 (FOLLOWUPS 227, 2026-11-29): Portland reads the
        # driveway's corner distance; the fixture frontage is read clear.
        "driveway_spacing": "clear",
        "wkb": shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + w - 5, y0 + d - 15)),
        "lot_wkb": shapely.to_wkb(box(x0, y0, x0 + w, y0 + d)),
    }
    return lot_from_row(r, corpus.layers)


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


def test_an_ex_lot_in_york_reads_the_hold(corpus) -> None:
    for sub in "BDEF":
        lot_area = _sub(sub)
        pt = lot_area.representative_point()
        if lot_area.contains(box(pt.x - 50, pt.y - 100, pt.x + 50, pt.y + 100)):
            assert _york_lot(corpus, sub=sub).observed.get(HOLD) is True, sub


def test_a_lot_in_subdistrict_a_is_not_held(corpus) -> None:
    # Subdistrict A is EG1 land; 33.597.135 reaches EX sites only.
    a = _sub("A")
    pt = a.representative_point()
    assert a.contains(box(pt.x - 30, pt.y - 60, pt.x + 30, pt.y + 60))
    assert _york_lot(corpus, w=60.0, d=120.0, sub="A").observed.get(HOLD) is not True


def _york_pair(corpus, zone: str):
    """The York lot with every other unanswered fact answered off: as read
    (held), and the same lot with the hold lifted."""
    lot = _york_lot(corpus, zone=zone)
    assert lot.observed.get(HOLD) is True, zone
    off = {k: False for k, v in lot.observed.items() if v is None}
    held = dataclasses.replace(lot, observed={**lot.observed, **off})
    clear = dataclasses.replace(held, observed={**held.observed, HOLD: False})
    return _screen(corpus, clear), _screen(corpus, held)


@pytest.mark.parametrize("zone", ["CM3", "RM2", "CX"])
def test_a_york_lot_green_without_the_hold_is_yellow_with_it(corpus, zone: str) -> None:
    # A lot in Subdistrict D of any held zone that would open is YELLOW and
    # names the hold (the zones are hypothetical: D is EX on the city's map).
    clear, held = _york_pair(corpus, zone)
    assert clear.colour is flag_plan.Colour.green, zone
    assert held.colour is flag_plan.Colour.yellow, zone
    assert fact_code(HOLD) in {f.code for f in held.flags}


def test_a_york_ex_lot_is_never_green(corpus) -> None:
    # EX is the zone 33.597.135.A names. This lot is RED on the parking cap
    # before the hold is asked; the hold never lifts a RED.
    _, held = _york_pair(corpus, "EX")
    assert held.colour is not flag_plan.Colour.green
