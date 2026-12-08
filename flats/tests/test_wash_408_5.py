"""Washington County CDC 408-5, the lands no connectivity map shows (lane wash-408-5).

Before this lane a Washington County unincorporated lot off every Local
Street Connectivity map was silently passed on the parking-lot street
question: ``parking_lot_street_required`` was gated on
``washington_local_street_connectivity`` alone, so off the lands no check
ran and no flag held it. 408-2.1 C brings the pod's court, a parking lot
(Steph 2026-12-05), under 408-4 to 408-9 wherever it is built, so:

* 408-5.3: a stub street that abuts the site is to be connected to; read by
  ``abuts_stub_street`` (flats/geom/stub_street.py), RED where sure, held
  where not;
* 408-6 reaches a Pedestrian/Bicycle District as it reaches the connectivity
  lands (coordinator call, RED inside);
* 408-5.4's mapped trails, and 408-2.1 E's five-acre lands, are held
  YELLOW on ``washington_408_accessway``, never RED. An accessway no map
  places (408-5.4 B to an abutting parcel) holds nothing: Steph 2026-12-07,
  "ignore unless mapped" (rulings.yaml
  2026-12-07-washco-walkway-ignore-unless-mapped).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, box

from flats.geom import stub_street as ss
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.tests.test_pdx_plan_parking import corpus  # noqa: F401  (fixture)
from flats.tests.test_quadfit_bridge import X0, Y0

pytestmark = pytest.mark.unit

WASHCO = "or/washington/_unincorporated"
FIELD = "parking_lot_street_required"
BASE_ZONES = ("R-5", "R-6", "R-9", "R-15", "R-24", "R-25+")
NB_ZONES = ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB")
PED = "washington_pedestrian_bicycle_district"
ACCESS = "washington_408_accessway"
LOT = box(X0, Y0, X0 + 50, Y0 + 100)
PUBLIC, PRIVATE = 1500, 1700


def edge(x1: float, y1: float, x2: float, y2: float) -> SimpleNamespace:
    return SimpleNamespace(x1=x1, y1=y1, x2=x2, y2=y2)


FRONT = [edge(X0, Y0, X0 + 50, Y0)]


def north_to(y_end: float, sure: bool = True, x: float | None = None):
    """A ray at the end of a street running north to ``y_end``."""
    return (X0 + 25 if x is None else x, y_end, 0.0, 1.0, sure)


def q(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


# --- the street ends ----------------------------------------------------------


def test_a_public_dead_end_is_a_sure_end_at_each_tip() -> None:
    road = LineString([(X0 + 25, Y0 - 300), (X0 + 25, Y0 - 10)])
    rays = ss.stub_street_rays([road], [PUBLIC], [False])
    assert len(rays) == 2 and all(r[4] for r in rays)
    top = max(rays, key=lambda r: r[1])
    assert top[2:4] == pytest.approx((0.0, 1.0))


def test_a_public_street_running_on_as_a_private_road_is_no_sure_end() -> None:
    public = LineString([(X0 + 25, Y0 - 300), (X0 + 25, Y0 - 100)])
    private = LineString([(X0 + 25, Y0 - 100), (X0 + 25, Y0 - 10)])
    rays = ss.stub_street_rays([public, private], [PUBLIC, PRIVATE], [False, False])
    by_y = {round(r[1]): r[4] for r in rays}
    # The far public tip is sure; where the public line stops and the private
    # runs on is a junction, no end; the private road's own end is an end but
    # not a sure one.
    assert by_y[round(Y0 - 300)] is True
    assert round(Y0 - 100) not in by_y
    assert by_y[round(Y0 - 10)] is False


def test_an_alley_end_is_no_street_end_and_an_unnoded_t_is_no_end() -> None:
    alley = LineString([(X0 + 25, Y0 - 300), (X0 + 25, Y0 - 10)])
    assert ss.stub_street_rays([alley], [PUBLIC], [True]) == []
    through = LineString([(X0 - 500, Y0 - 100), (X0 + 500, Y0 - 100)])
    stem = LineString([(X0 + 25, Y0 - 400), (X0 + 25, Y0 - 101)])  # stops 1 ft short, no shared vertex
    ys = {round(r[1]) for r in ss.stub_street_rays([through, stem], [PUBLIC, PUBLIC], [False, False])}
    assert round(Y0 - 101) not in ys and round(Y0 - 400) in ys


# --- one lot against the ends -------------------------------------------------


def test_a_sure_stub_ending_at_the_lot_abuts_it() -> None:
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 - 10)]) is True
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 - ss.ABUT_FT + 1)]) is True


def test_an_unsure_or_short_end_is_unknown_and_never_true() -> None:
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 - 10, sure=False)]) is None
    # Ends 60 ft short: a centreline drawn short, or a strip between.
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 - 60)]) is None


def test_a_far_end_or_a_street_beside_the_lot_is_no_stub() -> None:
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 - 100)]) is False
    beside = north_to(Y0 + 50, x=X0 - 30)
    assert ss.stub_street_reading(LOT, FRONT, [beside]) is False
    assert ss.stub_street_reading(LOT, FRONT, []) is False


def test_a_lot_drawn_over_the_road_says_nothing() -> None:
    assert ss.stub_street_reading(LOT, FRONT, [north_to(Y0 + 50)]) is None


def test_a_cul_de_sac_lot_reached_through_its_bulb_is_not_a_stub_lot() -> None:
    ray = [north_to(Y0 - 10)]
    assert ss.stub_street_reading(LOT, FRONT, ray, cul_de_sac=False) is True
    assert ss.stub_street_reading(LOT, FRONT, ray, cul_de_sac=True) is False
    # A stub behind the bulb lot still reaches it.
    behind = [(X0 + 25, Y0 + 110, 0.0, -1.0, True)]
    assert ss.stub_street_reading(LOT, FRONT, behind, cul_de_sac=True) is True


def test_one_true_ray_wins_and_one_unknown_holds() -> None:
    far = north_to(Y0 - 100)
    assert ss.stub_street_reading(LOT, FRONT, [far, north_to(Y0 - 10)]) is True
    assert ss.stub_street_reading(LOT, FRONT, [far, north_to(Y0 - 60)]) is None


def test_the_row_fact_is_false_beyond_reach_and_unknown_unread() -> None:
    raw = json.dumps([list(north_to(Y0 - 10))])
    assert ss.observed_stub_street(None, LOT, FRONT, ss.REACH_FT + 1) == {ss.FACT: False}
    assert ss.observed_stub_street(None, LOT, FRONT, 50.0) == {}
    assert ss.observed_stub_street("not json", LOT, FRONT, 50.0) == {}
    assert ss.observed_stub_street(raw, LOT, FRONT, 10.0) == {ss.FACT: True}
    assert ss.observed_stub_street("[]", LOT, FRONT, None) == {ss.FACT: False}


def test_the_bridge_row_carries_the_fact_to_the_screen() -> None:
    import shapely

    from flats.encode.load import load_trusted
    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_quadfit_bridge import row

    layers = load_trusted(strict=False).rules.layers

    def facts(**over):
        return lot_from_row(
            row(jurisdiction="washington_unincorporated", zone="R-6", lot_wkb=shapely.to_wkb(LOT), **over),
            layers,
        ).observed

    assert facts(stub_streets_json=json.dumps([list(north_to(Y0 - 10))]), street_end_ft=10.0)[ss.FACT] is True
    assert facts(stub_streets_json="[]", street_end_ft=10.0)[ss.FACT] is False
    # Unread: the fact is left off, so the screen holds the lot both ways.
    assert ss.FACT not in facts(street_end_ft=10.0)


# --- the rules ----------------------------------------------------------------


def test_the_three_facts_are_unassumed_site_facts_with_flags() -> None:
    import yaml

    from flats.rules.conditions import DRAWN_CONDITIONS, condition
    from flats.score.flags import fact_code

    flags = yaml.safe_load(open("flats/config/flags.yaml", encoding="utf-8"))
    flags = flags["types"]
    for name in (ss.FACT, PED, ACCESS):
        fact = condition(name)
        assert fact.kind == "site_fact" and fact.assume is None, name
        assert fact_code(name) in flags, name
    assert {PED, ACCESS} <= set(DRAWN_CONDITIONS)
    assert ss.FACT not in DRAWN_CONDITIONS


@pytest.mark.parametrize("zone", (*BASE_ZONES, *NB_ZONES))
def test_the_street_is_owed_on_a_stub_or_in_a_district_and_not_off_them(corpus, zone) -> None:  # noqa: F811
    for held in (("washington_local_street_connectivity",), (PED,), (ss.FACT,)):
        assert corpus.resolve(WASHCO, zone, held).get(FIELD) is True, (zone, held)
    assert corpus.resolve(WASHCO, zone).get(FIELD) is None
    assert corpus.resolve(WASHCO, zone, (ACCESS,)).get(FIELD) is None


@pytest.mark.parametrize("zone", (*BASE_ZONES, "R-9 NB", "R-24 NB"))
def test_each_new_reach_quotes_its_own_words(zone) -> None:
    held = load_rules()[WASHCO].zones[zone].values[FIELD]
    assert set(held.only_when) == {"washington_local_street_connectivity", PED, ss.FACT}
    by = {v.when[0]: v for v in held.variants if v.when}
    stub = q(by[ss.FACT].prov.quote).lower()
    assert "stub streets or trails which abut the development site" in stub
    assert "to construction of new parking lots" in stub
    assert "pedestrian/bicycle district" in q(by[PED].prov.quote).lower()
    assert "coordinator call" in by[PED].prov.cite


@pytest.mark.parametrize("zone", BASE_ZONES)
def test_the_accessway_holds_the_lot_size_never_the_colour(zone) -> None:
    held = load_rules()[WASHCO].zones[zone].values["min_lot_sqft"]
    assert held.qualified_by == ACCESS
    text = q(held.qualified_quote).lower()
    assert "accessways shall provide future connection" in text
    assert "underdeveloped" in text


def test_418_2_3_keeps_the_stub_open_whatever_the_use() -> None:
    text = q(f"{WASHCO}/cdc.418-419.setbacks-height.txt#L47-L49").lower()
    assert "not preclude" in text and "stub street" in text


def test_middle_housing_is_not_single_family_in_408_2_1() -> None:
    text = q(f"{WASHCO}/cdc.408.neighborhood-circulation.txt#L29,L63").lower()
    assert "single detached dwelling unit or duplex" in text and "middle housing" in text


def test_the_district_and_accessway_files_load_and_count() -> None:
    from flats.rules import loader

    layer = load_rules()[WASHCO]
    for name in (PED, ACCESS):
        area = layer.drawn_areas[name]
        assert area.condition == name
        # The county's district polygons answer for any lot; NMU and CCMU
        # joined them in lane washco-mixed-use (2026-12-08). The accessway
        # file was computed for the R districts only.
        mixed = {"NMU", "CCMU"} if name == PED else set()
        assert set(area.zones) == {*BASE_ZONES, *NB_ZONES} | mixed
    ped = json.loads((loader.AREAS_ROOT / layer.drawn_areas[PED].file).read_text(encoding="utf-8"))
    assert ped["source"]["drawn"] is False and ped["source"]["counts"]["features"] == 13
    assert {f["properties"]["Type"] for f in ped["features"]} == {"Pedestrian/Bicycle District"}
    acc = json.loads((loader.AREAS_ROOT / layer.drawn_areas[ACCESS].file).read_text(encoding="utf-8"))
    feats = acc["features"]
    # 2026-12-07: 7,460 -> 1,874, the 5,586 held only for an accessway to an
    # abutting parcel released (Steph, ignore unless mapped).
    assert len(feats) == acc["source"]["counts"]["lots"] == 1874
    assert acc["source"]["counts"]["dropped_2026_12_07"] == 5586
    # Four taxlot numbers are each shared by two county polygons (the county's
    # own duplicates); both pieces are held.
    assert len({f["properties"]["taxlot"] for f in feats}) == 1870
    assert sum(acc["source"]["counts"]["by_zone"].values()) == 1874
    for f in feats:
        p = f["properties"]
        assert p["zone"] in (*BASE_ZONES, *NB_ZONES) and p["answer"] == "inside" and p["why"]


def test_only_a_mapped_reason_holds_a_lot() -> None:
    """Steph 2026-12-07: the walkway to a neighbouring parcel holds a lot only
    where a map shows one. Every held lot names a TSP trail line within 30 ft,
    a Regional Trail Refinement Area, or five acres (408-2.1 E, its own rule);
    no lot is held for an accessway to an abutting parcel, and no reason list
    is cut short."""
    from flats.rules import loader

    layer = load_rules()[WASHCO]
    acc = json.loads((loader.AREAS_ROOT / layer.drawn_areas[ACCESS].file).read_text(encoding="utf-8"))
    assert "accessway" not in acc["source"]["inputs"]
    for f in acc["features"]:
        parts = [x.strip() for x in f["properties"]["why"].split(";")]
        assert not any(x.startswith("accessway") or (x.startswith("and ") and x.endswith(" more")) for x in parts), parts
        assert any(
            x.startswith("trail: TSP") or x.startswith("trail: Regional Trail Refinement Areas")
            or x.startswith("408-2.1 E")
            for x in parts
        ), parts
        for x in parts:
            if x.startswith("trail: TSP"):
                assert float(x.rsplit("within ", 1)[1].split(" ft")[0]) <= 30.0


def test_the_accessway_words_name_the_ruling() -> None:
    from flats.rules.conditions import CONDITIONS

    cond = CONDITIONS[ACCESS]
    assert "ignore unless mapped" in cond.describe
    held = load_rules()[WASHCO].zones["R-5"].values["min_lot_sqft"]
    assert "ignore unless mapped" in held.qualified_cite


def test_a_lot_in_a_district_reads_inside_and_a_far_lot_clear() -> None:
    import shapely
    from shapely.geometry import shape

    from flats.encode.load import load_trusted
    from flats.ingest.quadfit import observed_facts
    from flats.rules import loader
    from flats.tests.test_quadfit_bridge import row

    layer = load_rules()[WASHCO]
    ped = json.loads((loader.AREAS_ROOT / layer.drawn_areas[PED].file).read_text(encoding="utf-8"))
    district = max((shape(f["geometry"]) for f in ped["features"]), key=lambda g: g.area)
    c = district.representative_point()
    inside = box(c.x - 20, c.y - 20, c.x + 20, c.y + 20)
    assert district.contains(inside)
    far = box(c.x + 900_000, c.y, c.x + 900_040, c.y + 40)
    layers = load_trusted(strict=False).rules.layers

    def fact(lot):
        got = observed_facts(row(jurisdiction="washington_unincorporated", zone="R-24", lot_wkb=shapely.to_wkb(lot)), layers)
        return got.get(PED)

    assert fact(inside) is True
    assert fact(far) is False


def test_the_reason_words_name_the_new_reaches() -> None:
    from pathlib import Path

    # Read as text: importing the router needs the app's web extras.
    line = next(
        ln for ln in Path("app/api/routers/ui_flats.py").read_text(encoding="utf-8").splitlines()
        if ln.strip().startswith('"parking_lot_street":')
    )
    words = line
    assert "Pedestrian/Bicycle District" in words and "street ends at the lot" in words
