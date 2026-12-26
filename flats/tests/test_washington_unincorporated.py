"""Unincorporated Washington County: the readings a reviewer would stop on.

The county's Community Development Code opens Middle Housing to a Quadplex in
the urban residential districts and in three of the transit-oriented ones, and
nowhere else on one lot. Four places in the draft read against the grain of a
quick look, and each is pinned here so a later edit has to argue with it.

- **Transit-oriented districts denser than TO:R18-24.** Table A of Section 375
  lists triplexes, townhouses and "Multi-Dwelling Structures", and 106-143
  defines the last as five or more units. Four units on one lot has no row,
  and 375-5.2 prohibits what is not listed. A townhouse split onto lots of
  its own is listed, so those districts refuse on one lot and admit the pod
  only as the `unit_lots` variant.
- **R-25+ North Bethany.** The same definition refuses the densest North
  Bethany district, which allows only multi-dwelling housing and live/work
  units. The draft does not read four units as a small apartment building.
- **CBD.** New dwellings only through a Planned Development, so the base value
  refuses and the one variant admits behind `planned_development`.
- **The rural and resource districts** refuse with a cite and nothing else: a
  settled refusal owes no dimensions, and inventing some would make a later
  reader think the district had been measured.

Two smaller facts ride along. The zone keys are the spellings on the county's
zoning layer (field `LUD`), which is how a lot finds its zone, so the layer
writes MA-E where the CDC's own heading writes MAE. And the manufactured
dwelling prohibition every R district prints (X-5.2) does not reach the pod,
because 106-131 defines a manufactured dwelling by the highway and by the
trailer, mobile-home and federal construction standards, none of which a
factory-built townhome is built to.
"""

from __future__ import annotations

import collections

import pytest

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.model import Layer, Status

pytestmark = pytest.mark.unit

WASHINGTON = "or/washington/_unincorporated"

#: Middle Housing on one lot, per 106-124 and each district's use list.
ONE_LOT = (
    "R-5", "R-6", "R-9", "R-15", "R-24", "R-25+",
    "R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB",
    "TO:R9-12", "TO:R12-18", "TO:R18-24",
    "NMU", "CCMU",
)
#: Townhouses listed, four units on one lot not.
UNIT_LOTS_ONLY = ("TO:R24-40", "TO:R40-80", "TO:BUS")
#: Section 340-356: farm, forest, rural residential, rural commercial and
#: industrial, and mineral-aggregate districts.
RURAL = ("EFU", "EFC", "AF-20", "AF-10", "AF-5", "RR-5", "R-COM", "R-IND", "MA-E")


@pytest.fixture(scope="module")
def washington() -> Layer:
    return load_rules()[WASHINGTON]


def _use(layer: Layer, zone: str):
    return layer.zones[zone].values["quadplex_allowed"]


def test_every_zone_on_the_county_map_is_encoded(washington: Layer) -> None:
    assert len(washington.zones) == 42
    assert "MA-E" in washington.zones
    assert "MAE" not in washington.zones
    # Named in 375-2 but on no lot of the county's zoning layer; ruled in the
    # districts ledger instead (test_districts.BY_HAND).
    assert "TO:R80-120" not in washington.zones


def test_the_pod_goes_on_one_lot_in_fifteen_districts(washington: Layer) -> None:
    for zone in ONE_LOT:
        use = _use(washington, zone)
        assert use.value is True, zone
        assert use.variants == (), zone
    admitted = {z for z in washington.zones if _use(washington, z).value is True}
    assert admitted == set(ONE_LOT)


def test_denser_transit_districts_admit_only_unit_lots(washington: Layer) -> None:
    for zone in UNIT_LOTS_ONLY:
        use = _use(washington, zone)
        assert use.value is False, zone
        assert [(v.value, v.when) for v in use.variants] == [(True, ("unit_lots",))], zone


def test_a_multi_dwelling_structure_is_five_units(washington: Layer) -> None:
    text = ProvenanceStore().quote(f"{WASHINGTON}/cdc.106.definitions.txt#L782-L786")
    assert "Five or more attached primary dwelling units" in text
    use = _use(washington, "R-25+ NB")
    assert use.value is False
    assert use.variants == ()


def test_cbd_admits_the_pod_only_through_a_planned_development(washington: Layer) -> None:
    use = _use(washington, "CBD")
    assert use.value is False
    assert [(v.value, v.when) for v in use.variants] == [(True, ("planned_development",))]


def test_rural_districts_refuse_with_a_cite_and_nothing_else(washington: Layer) -> None:
    for zone in RURAL:
        held = washington.zones[zone]
        assert set(held.values) == {"quadplex_allowed"}, zone
        use = held.values["quadplex_allowed"]
        assert use.value is False, zone
        assert use.variants == (), zone
        assert use.prov.quote, zone


def test_a_manufactured_dwelling_is_a_highway_structure() -> None:
    store = ProvenanceStore()
    prohibition = store.quote(f"{WASHINGTON}/cdc.302.r-5.txt#L224-L227")
    assert "manufactured dwelling" in prohibition
    definition = " ".join(store.quote(f"{WASHINGTON}/cdc.106.definitions.txt#L718-L734").split())
    assert definition.count("constructed for movement on the public highways") >= 2
    assert "federal manufactured housing construction and safety standards" in definition


def test_nothing_in_the_draft_is_verified(washington: Layer) -> None:
    for zone, held in washington.zones.items():
        for field, value in held.values.items():
            assert value.status is not Status.verified, (zone, field)
            for variant in value.variants:
                assert variant.status is not Status.verified, (zone, field)


# FOLLOWUPS 109 chunk 6 and 129: the North Bethany Subarea Plan's map-drawn
# rules. Each is a site fact no default answers; FOLLOWUPS 129 traced the
# Special Setbacks Map segments, the Park Blocks ASC 5 and the Kaiser Main
# Street area (ASC 2), so the bridge answers each from the lot's share inside
# the tracing, and a lot a line cuts stays unknown and held off GREEN.
NORTH_BETHANY_FACTS = {
    "R-6 NB": {"north_bethany_park_blocks"},
    "R-9 NB": {"north_bethany_park_blocks"},
    "R-15 NB": {"north_bethany_special_setbacks", "north_bethany_park_blocks"},
    "R-24 NB": {
        "north_bethany_special_setbacks",
        "north_bethany_park_blocks",
        "north_bethany_kaiser_main_street",
    },
}
NB_AREAS = {
    "north_bethany_special_setbacks": "or/washington/_unincorporated/north-bethany-special-setbacks.geojson",
    "north_bethany_park_blocks": "or/washington/_unincorporated/north-bethany-park-blocks-asc-5-lots.geojson",
    "north_bethany_kaiser_main_street": "or/washington/_unincorporated/north-bethany-kaiser-main-street.geojson",
}


@pytest.mark.parametrize("zone", sorted(NORTH_BETHANY_FACTS))
def test_north_bethany_plan_map_areas_are_drawn_facts(washington: Layer, zone: str) -> None:
    from flats.rules.conditions import DRAWN_CONDITIONS, condition

    rules = washington.zones[zone]
    levers = set().union(*(v.levers for v in rules.values.values()))
    want = NORTH_BETHANY_FACTS[zone]
    assert want <= levers
    drawn = {a.condition: a for a in washington.drawn_areas.values()}
    for name in want:
        fact = condition(name)
        # Unassumed: only the tracing answers it, and a lot it leaves
        # unanswered is read as unknown (FACT_UNOBSERVED).
        assert fact.kind == "site_fact" and fact.assume is None
        assert name in DRAWN_CONDITIONS
        assert drawn[name].file == NB_AREAS[name]
        assert zone in drawn[name].zones


def _nb_features(name: str) -> list[dict]:
    import json

    from flats.rules import loader

    data = json.loads((loader.AREAS_ROOT / NB_AREAS[name]).read_text(encoding="utf-8"))
    assert data["source"]["drawn"] is True
    return data["features"]


def _nb_facts(zone: str, lot) -> dict:
    import shapely

    from flats.encode.load import load_trusted
    from flats.ingest.quadfit import observed_facts
    from flats.tests.test_quadfit_bridge import row

    layers = load_trusted(strict=False).rules.layers
    return observed_facts(
        row(jurisdiction="washington_unincorporated", zone=zone, lot_wkb=shapely.to_wkb(lot)), layers
    )


@pytest.mark.parametrize(
    "name", ["north_bethany_special_setbacks", "north_bethany_kaiser_main_street", "north_bethany_park_blocks"]
)
def test_a_traced_lot_is_drawn_whole_and_a_cut_lot_by_half(name: str) -> None:
    from shapely.geometry import shape

    from flats.geom.drawn import INSIDE_SHARE, OUTSIDE_SHARE

    feats = _nb_features(name)
    assert feats
    for f in feats:
        props = f["properties"]
        if props["answer"] == "inside":
            assert props["drawn_share_of_lot"] == 1
        else:
            assert props["answer"] == "unanswered"
            assert OUTSIDE_SHARE < props["drawn_share_of_lot"] < INSIDE_SHARE
        assert shape(f["geometry"]).is_valid


def test_a_lot_fronting_a_setback_segment_is_inside_and_one_off_the_map_is_not() -> None:
    from shapely.geometry import box, shape

    inside = next(f for f in _nb_features("north_bethany_special_setbacks") if f["properties"]["answer"] == "inside")
    lot = shape(inside["geometry"])
    zone = inside["properties"]["zone"]
    assert _nb_facts(zone, lot)["north_bethany_special_setbacks"] is True
    minx, miny, _, _ = lot.bounds
    far = box(minx - 3000, miny - 3000, minx - 2900, miny - 2900)
    got = _nb_facts("R-15 NB", far)
    assert got["north_bethany_special_setbacks"] is False
    assert got["north_bethany_park_blocks"] is False


def _asc_5_outline():
    import json

    from shapely.geometry import shape

    from flats.rules import loader

    path = loader.AREAS_ROOT / "or/washington/_unincorporated/north-bethany-park-blocks-asc-5.geojson"
    (f,) = json.loads(path.read_text(encoding="utf-8"))["features"]
    return shape(f["geometry"])


def test_asc_5_holds_only_the_lots_its_access_and_parking_rules_reach() -> None:
    """FOLLOWUPS 132: ASC 5 items 4 and 5 are measured, not held area-wide.

    A lot facing the Park Blocks (item 4) or with streets on two opposite
    sides (item 5) is inside and held; every lot inside the outline is in the
    file whole only for one of those reasons; a lot the outline cuts stays
    unanswered at its share inside.
    """
    from shapely.geometry import shape

    outline = _asc_5_outline()
    assert 54 < outline.area / 43_560 < 57  # Map 17's ASC 5, about 55 acres
    feats = _nb_features("north_bethany_park_blocks")
    inside = [f for f in feats if f["properties"]["answer"] == "inside"]
    cut = [f for f in feats if f["properties"]["answer"] == "unanswered"]
    assert inside and cut
    for f in inside:
        lot = shape(f["geometry"])
        assert lot.intersection(outline).area / lot.area >= 0.9
        assert "item 4" in f["properties"]["why"] or "item 5" in f["properties"]["why"] or "median tract" in f["properties"]["why"]
    for f in cut:
        assert f["properties"]["why"] == "the ASC 5 outline cuts the lot"
    # Item 4 reaches a lot facing the median across the couplet.
    facing = next(f for f in inside if f["properties"]["why"].startswith("item 4"))
    assert _nb_facts(facing["properties"]["zone"], shape(facing["geometry"]))["north_bethany_park_blocks"] is True
    # A lot the outline cuts is unanswered, so the screen leaves the fact open.
    # Stood in for by its part inside plus as much ground again far off the
    # map: half the lot inside, which the screen leaves open.
    from shapely.geometry import box

    (one,) = [f for f in cut if f["properties"]["taxlot"] == "1N117BC00100"]
    part = shape(one["geometry"]).buffer(0)
    minx, miny, _, _ = part.bounds
    side = part.area ** 0.5
    lot = part.union(box(minx - 5000, miny - 5000, minx - 5000 + side, miny - 5000 + side))
    assert "north_bethany_park_blocks" not in _nb_facts("R-15 NB", lot)


def test_a_lot_inside_asc_5_that_neither_rule_reaches_reads_its_district() -> None:
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    outline = _asc_5_outline()
    held = unary_union([shape(f["geometry"]) for f in _nb_features("north_bethany_park_blocks")])
    free = outline.difference(held.buffer(5))
    spot = free.representative_point()
    lot = box(spot.x - 4, spot.y - 4, spot.x + 4, spot.y + 4)
    assert lot.within(outline)
    assert _nb_facts("R-9 NB", lot)["north_bethany_park_blocks"] is False


def test_asc_5_line_numbers_name_items_4_and_5() -> None:
    from flats.provenance.store import ProvenanceStore

    text = " ".join(
        ProvenanceStore().quote(f"{WASHINGTON}/community-plan.north-bethany-subarea.txt#L2299,L2359-L2364").split()
    )
    assert "The following requirements apply in the Park Blocks ASC" in text
    assert "Vehicular access to residential properties adjacent to the Park Blocks is not permitted" in text
    assert "Parking lots between the street and the adjacent buildings are prohibited." in text


def test_north_bethany_kaiser_main_street_figures(washington: Layer) -> None:
    rules = washington.zones["R-24 NB"].values
    kaiser = ("north_bethany_kaiser_main_street",)

    def at(field: str):
        return {tuple(v.when): v.value for v in rules[field].variants}[kaiser]

    assert (at("setback_front_ft"), at("setback_front_max_ft"), at("building_frontage_min_pct")) == (5, 10, 75)


# --- Bethany ASC 1 and 1A (FOLLOWUPS 130) ------------------------------------

BETHANY_AREAS = {
    "bethany_asc_1": "or/washington/_unincorporated/bethany-asc-1.geojson",
    "bethany_asc_1a": "or/washington/_unincorporated/bethany-asc-1a.geojson",
    "bethany_asc_3": "or/washington/_unincorporated/bethany-asc-3.geojson",
}


def _bethany_file(name: str) -> dict:
    import json

    from flats.rules import loader

    data = json.loads((loader.AREAS_ROOT / BETHANY_AREAS[name]).read_text(encoding="utf-8"))
    assert data["source"]["drawn"] is True
    return data


def _bethany_area(name: str):
    from shapely.geometry import shape

    (feat,) = _bethany_file(name)["features"]
    return shape(feat["geometry"])


def _box(p, half: float = 4.0):
    from shapely.geometry import box

    return box(p.x - half, p.y - half, p.x + half, p.y + half)


@pytest.mark.parametrize("name", sorted(BETHANY_AREAS))
def test_bethany_asc_outlines_are_drawn_facts(washington: Layer, name: str) -> None:
    area = washington.drawn_areas[name]
    assert area.condition == name
    assert area.file == BETHANY_AREAS[name]
    assert "community-plan.bethany.txt#" in area.quote
    assert _bethany_area(name).is_valid


def test_a_lot_in_asc_1a_is_in_asc_1_and_one_off_the_map_is_in_neither() -> None:
    from shapely.geometry import Point

    asc_1, asc_1a = _bethany_area("bethany_asc_1"), _bethany_area("bethany_asc_1a")
    assert asc_1a.difference(asc_1).area < 0.01 * asc_1a.area
    p = asc_1a.representative_point()
    got = _nb_facts("R-24", _box(p))
    assert got["bethany_asc_1"] is True and got["bethany_asc_1a"] is True
    q = asc_1.difference(asc_1a.buffer(50)).representative_point()
    got = _nb_facts("R-9", _box(q))
    assert got["bethany_asc_1"] is True and got["bethany_asc_1a"] is False
    got = _nb_facts("R-9", _box(Point(p.x - 9000, p.y - 9000)))
    assert got["bethany_asc_1"] is False and got["bethany_asc_1a"] is False


def test_the_one_lot_the_asc_1_outline_cuts_is_carried_whole() -> None:
    source = _bethany_file("bethany_asc_1")["source"]
    assert "1N120DA20300" in source["how"]
    assert not any(c.get("unanswered") for c in source["counts"].values())


def _bethany_screen(conditions: tuple[str, ...], *, inside_ugb: bool = True):
    from flats.score import relief, slack
    from flats.score.configure import Configuration
    from flats.score.screen import screen
    from flats.tests.test_clear_objective import facts, rules
    from flats.tests.test_round2_rulings import DESIGN, fit

    return screen(
        rules(),
        facts(inside_ugb=inside_ugb),
        DESIGN,
        fit(),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(),
        config=Configuration(conditions=conditions),
    )


def test_asc_1_carries_its_flag_below_the_yellow_line_and_keeps_the_colour() -> None:
    """Steph 2026-10-30: "Leave it. Green with a flag"."""
    from flats.score.flags import Colour, colour_rules, load_registry

    entry = load_registry()["BETHANY-ASC1-PD-CONDITIONS"]
    assert entry.severity < colour_rules().yellow_at_severity
    plain = _bethany_screen(())
    got = _bethany_screen(("bethany_asc_1",))
    assert plain.colour is Colour.green and got.colour is Colour.green
    assert got.triage == plain.triage
    (flag,) = [f for f in got.flags if f.code == "BETHANY-ASC1-PD-CONDITIONS"]
    # One answer for every lot in ASC 1 -- R&O 94-104 -- so the key is the place.
    assert flag.by == "BETHANY_ASC1_PD" and flag.key == "or/test/round2"
    assert not [f for f in plain.flags if f.code == "BETHANY-ASC1-PD-CONDITIONS"]


def test_asc_1a_type_iii_is_green_with_clear_objective_inside_the_ugb() -> None:
    from flats.score.flags import Colour
    from flats.score.screen import CLOSER_LOOK_REVIEW_CONDITIONS

    got = _bethany_screen(("bethany_asc_1", "bethany_asc_1a"))
    assert got.colour is Colour.green
    (flag,) = [f for f in got.flags if f.code == "CLEAR-OBJECTIVE"]
    assert "bethany_asc_1a" in flag.key and "Type III" in flag.source
    outside = _bethany_screen(("bethany_asc_1", "bethany_asc_1a"), inside_ugb=False)
    assert outside.colour is Colour.yellow
    assert CLOSER_LOOK_REVIEW_CONDITIONS in outside.reasons
    assert [f for f in outside.flags if f.code == "REVIEW-CONDITIONS"]


def test_asc_1_and_1a_line_numbers_name_the_rules() -> None:
    text = " ".join(
        ProvenanceStore().quote(f"{WASHINGTON}/community-plan.bethany.txt#L870-L872,L876-L877,L1035-L1037").split()
    )
    assert "has been designated as an Area of Special Concern (Area of Special Concern No. 1)" in text
    assert "All development in ASC 1 shall comply with the conditions of approval for the Central Bethany" in text
    assert "Order No. 94-104" in text
    text = " ".join(ProvenanceStore().quote(f"{WASHINGTON}/community-plan.bethany.txt#L1047-L1048,L1055-L1058").split())
    assert "Area of Special Concern 1A" in text
    assert "All development applications in ASC 1A shall be processed through the Type III procedure" in text


# --- Raleigh Hills - Garden Home and Bull Mountain (FOLLOWUPS 109 chunk 7) ---

C7_AREAS = {
    "washington_plan_rule_unmeasured": "or/washington/_unincorporated/washington-plan-rule-unmeasured-lots.geojson",
    "washington_plan_review": "or/washington/_unincorporated/washington-plan-review.geojson",
    "washington_local_street_connectivity": "or/washington/_unincorporated/washington-local-street-connectivity-lots.geojson",
}
C7_HELD_ZONES = ("R-5", "R-6", "R-9", "R-15", "R-24")
C6_PLANS = {"Aloha - Reedville - Cooper Mountain", "Cedar Hills - Cedar Mill", "Sunset West", "Bethany"}
#: Chunk 8 (FOLLOWUPS 109, 2026-10-31) holds Metzger - Progress's TO lots too.
C8_TO_ZONES = ("TO:R9-12", "TO:R12-18", "TO:R18-24")
TO_SAS_ZONES = (*C8_TO_ZONES, "TO:R24-40", "TO:R40-80")


def _c7_file(name: str) -> dict:
    import json

    from flats.rules import loader

    data = json.loads((loader.AREAS_ROOT / C7_AREAS[name]).read_text(encoding="utf-8"))
    assert data["source"]["drawn"] is True
    return data


@pytest.mark.parametrize("name", sorted(C7_AREAS))
def test_chunk_7_plan_areas_are_unassumed_drawn_facts(washington: Layer, name: str) -> None:
    from flats.rules.conditions import DRAWN_CONDITIONS, condition

    area = washington.drawn_areas[name]
    assert area.condition == name and area.file == C7_AREAS[name]
    fact = condition(name)
    assert fact.kind == "site_fact" and fact.assume is None
    assert name in DRAWN_CONDITIONS


def test_the_plan_hold_sits_on_the_garage_entrance_yard_of_r5_to_r24_only(washington: Layer) -> None:
    for zone in C7_HELD_ZONES:
        field = washington.zones[zone].values["setback_garage_entrance_ft"]
        assert field.qualified_by == "washington_plan_rule_unmeasured", zone
        assert zone in washington.drawn_areas["washington_plan_rule_unmeasured"].zones
    # North Bethany restates the yard for its own ASC 5 hold; chunk 7 does not reach it.
    for zone in ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB"):
        levers = set().union(*(v.levers for v in washington.zones[zone].values.values()))
        assert "washington_plan_rule_unmeasured" not in levers, zone
    # Chunk 8: the TO zones carry it on the front yard, TO:R9-12's, which the others take.
    field = washington.zones["TO:R9-12"].values["setback_front_ft"]
    assert field.qualified_by == "washington_plan_rule_unmeasured"
    for zone in C8_TO_ZONES:
        assert zone in washington.drawn_areas["washington_plan_rule_unmeasured"].zones
        if zone != "TO:R9-12":
            block = washington.zones[zone]
            assert block.like.zone == "TO:R9-12" and "setback_front_ft" not in block.values, zone


# FOLLOWUPS 222 (2026-11-28). CDC 501-8.1 E: "For development in a Transit
# Oriented District ... a 9-foot pedestrian/utility easement shall be recorded
# adjacent to frontage on a Special Area Neighborhood Route or Special Area
# Commercial street. A 10-foot ... adjacent to a Special Area Local street"
# (501/501-8.txt#L84-L88), and 106-221 measures yards from an "easement for
# public travel". 431 lifts nothing of it from Middle Housing. Until
# 2026-11-30 no layer said which streets are Special Area streets, so every lot
# in the Middle Housing TO districts leaned on `sidewalk_easement`; Steph ruled
# that day "Trust the 2015 map", and the hold is now the drawn fact
# washington_special_area_street, answered from the county's layers
# (drawn_areas washington_special_area_street_tod): held out of GREEN only on
# a mapped Special Area street, never RED.
@pytest.mark.parametrize("zone", C8_TO_ZONES)
def test_the_special_area_easement_holds_the_middle_housing_to_districts(zone: str) -> None:
    from flats.rules.resolver import RuleSet

    got = RuleSet(load_rules()).resolve("or/washington/_unincorporated", zone)
    assert "washington_special_area_street" in got.levers, zone
    assert "sidewalk_easement" not in got.levers, zone
    front_max = got.values["setback_front_max_ft"]
    assert front_max.value == 15 and "washington_special_area_street" in front_max.unencoded
    # The Metzger drawn-area hold stays on the front yard beside it.
    assert "washington_plan_rule_unmeasured" in got.values["setback_front_ft"].unencoded


def test_the_special_area_easement_is_never_answered_in_the_county() -> None:
    # Unassumed, and no worst-case depth is taken for the county (that depth
    # is a Gresham ruling), so the fact stays unknown wherever it is leaned on.
    from flats.geom.sidewalk import depth_for
    from flats.rules.conditions import condition
    from flats.rules.resolver import RuleSet

    assert condition("sidewalk_easement").assume is None
    assert depth_for("or/washington/_unincorporated") is None
    # Outside a TOD it reaches only a lot beside a designated Special Area
    # street, held on its own drawn fact (washington_special_area_street,
    # below) rather than on this one.
    # Inside the TO districts too since the 2026-11-30 ruling.
    rules = RuleSet(load_rules())
    for zone in ("R-5", "R-9", "R-24", *TO_SAS_ZONES):
        assert "sidewalk_easement" not in rules.resolve("or/washington/_unincorporated", zone).levers, zone


def test_every_held_lot_is_whole_residential_and_names_its_rule() -> None:
    from shapely.geometry import shape

    data = _c7_file("washington_plan_rule_unmeasured")
    feats = data["features"]
    # 101 from chunk 7, 381 from the chunk 6 re-read (FOLLOWUPS 135), 65 from chunk 8,
    # less the 17 East Hillsboro R-5 lots FOLLOWUPS 138 moved to the overlay (2026-10-31),
    # and the three R-24 lots it moved there the same day (mapped RH, so MR-2).
    # reread-gaps (2026-12-08): +48 Bonny Slope West lots (design elements 7 and 8).
    assert len(feats) == 575
    assert len({f["properties"]["taxlot"] for f in feats}) == 575
    plans = {f["properties"]["plan"] for f in feats}
    assert plans == {"Raleigh Hills - Garden Home", "Bull Mountain", *C6_PLANS, "Metzger - Progress", "East Hillsboro"}
    for f in feats:
        p = f["properties"]
        assert p["answer"] == "inside" and p["drawn_share_of_lot"] == 1
        assert p["zone"] in (*C7_HELD_ZONES, *C8_TO_ZONES) and p["why"] and "#L" in p["quote"]
        assert shape(f["geometry"]).is_valid
    whys = " ".join(f["properties"]["why"] for f in feats)
    for rule in ("ASC S", "ASC T", "ASC M", "ASC U", "ASC 1", "Pacific Highway", "pedestrian",
                 "ASC 10", "ASC 6", "ASC 8", "ASC 3", "Winterborne", "Willow Creek",
                 "Bonny Slope West design element 7", "Bonny Slope West design element 8"):
        assert rule in whys, rule
    assert sum(data["source"]["counts"].values()) == 575


def test_a_held_lot_is_inside_and_a_lot_off_the_maps_is_not() -> None:
    from shapely.geometry import box, shape

    feats = _c7_file("washington_plan_rule_unmeasured")["features"]
    (mayo,) = [f for f in feats if f["properties"]["taxlot"] == "1S125AA07500"]
    assert "SW MAYO ST" in mayo["properties"]["why"]
    lot = shape(mayo["geometry"])
    assert _nb_facts("R-5", lot)["washington_plan_rule_unmeasured"] is True
    minx, miny, _, _ = lot.bounds
    far = box(minx - 9000, miny - 9000, minx - 8900, miny - 8900)
    got = _nb_facts("R-5", far)
    assert got["washington_plan_rule_unmeasured"] is False


def test_bull_mountain_asc_8_is_green_with_clear_objective_inside_the_ugb() -> None:
    from flats.score.flags import Colour
    from flats.score.screen import CLOSER_LOOK_REVIEW_CONDITIONS

    got = _bethany_screen(("washington_plan_review",))
    assert got.colour is Colour.green
    (flag,) = [f for f in got.flags if f.code == "CLEAR-OBJECTIVE"]
    assert "washington_plan_review" in flag.key and "Area of Special Concern 8" in flag.source
    outside = _bethany_screen(("washington_plan_review",), inside_ugb=False)
    assert outside.colour is Colour.yellow
    assert CLOSER_LOOK_REVIEW_CONDITIONS in outside.reasons


def test_the_asc_8_outline_carries_its_cut_lots_and_the_r25_site() -> None:
    from shapely.geometry import shape

    data = _c7_file("washington_plan_review")
    by = {f["properties"]["asc"]: f for f in data["features"] if "asc" in f["properties"]}
    assert set(by) == {"8", "L"}
    assert by["L"]["properties"]["taxlot"] == "1S113BC00200"
    assert 4.0 < shape(by["L"]["geometry"]).area / 43_560 < 4.1
    for tl in ("2S116D000200", "2S115CB00400", "2S115C000901"):
        assert tl in data["source"]["how"]
    lot = shape(by["8"]["geometry"]).representative_point().buffer(4, cap_style=3)
    assert _nb_facts("R-9", lot)["washington_plan_review"] is True


def test_chunk_7_line_numbers_name_the_rules() -> None:
    def q(ref: str) -> str:
        return " ".join(ProvenanceStore().quote(f"{WASHINGTON}/{ref}").split())

    rh = "community-plan.raleigh-hills-garden-home.txt"
    bm = "community-plan.bull-mountain.txt"
    text = q(f"{rh}#L1218-L1223")
    assert "Access for development in ASC S shall be restricted to one point on Mayo Street and two points on" in text
    assert "ASC T from this area shall be restricted to two points on Taylors Ferry" in text
    assert "limited to one point on Raab" in q(f"{rh}#L971-L972")
    assert "Permanent access onto Beaverton - Hillsdale Highway shall not be permitted" in q(f"{rh}#L855-L856")
    assert "Type 1 Screening and Buffering" in q(f"{rh}#L936-L937,L956-L958")
    assert "Case #74-96C" in q(f"{rh}#L1083-L1086")
    assert "shall be constructed as part of the development of the affected properties" in q(f"{rh}#L1335-L1340")
    assert "Type III review provisions of the CDC" in q(f"{rh}#L1134-L1137")
    text = q(f"{bm}#L769-L779")
    assert "no more than three access points to Beef Bend Road" in text
    assert "No development application for the easterly portion of ASC No. 1 shall be submitted until this traffic study is accepted" in text
    assert "oriented toward or accessed from Pacific" in q(f"{bm}#L998-L1000")
    assert "master planning - planned development provisions in the CDC" in q(f"{bm}#L1002-L1005")
    assert "shall be constructed as part of the development of the affected properties" in q(f"{bm}#L1254-L1262")


# Coordinator ruling 2026-10-30: the Local Street Connectivity Lands of each
# plan's Map 7.1 hold the lot, because the plans' on-site street standards
# reach residential development, not only a land division.
C7_CONNECTIVITY_ZONES = ("R-5", "R-6", "R-9", "R-15")
#: The chunk 6 plans' lands reach R-24 and R-25+ lots too (FOLLOWUPS 135).
CONNECTIVITY_ZONES = (*C7_CONNECTIVITY_ZONES, "R-24", "R-25+")
#: North Bethany's Map 19 (FOLLOWUPS 246, 2026-12-06): the NB districts the pod uses.
NB_CONNECTIVITY_ZONES = ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB")


def test_the_connectivity_hold_sits_on_the_front_yard_of_r5_to_r25_only(washington: Layer) -> None:
    for zone in CONNECTIVITY_ZONES:
        field = washington.zones[zone].values["setback_front_ft"]
        assert field.qualified_by == "washington_local_street_connectivity", zone
    assert set(washington.drawn_areas["washington_local_street_connectivity"].zones) == {
        *CONNECTIVITY_ZONES, *NB_CONNECTIVITY_ZONES}
    # The NB districts state no front-yard hold of their own: R-6 NB and R-15 NB
    # inherit R-6's and R-15's rows through `like`; R-9 NB and R-24 NB state
    # only the parking-lot street row on the lands (FOLLOWUPS 246).
    for zone in NB_CONNECTIVITY_ZONES:
        gated = {
            name for name, v in washington.zones[zone].values.items()
            if "washington_local_street_connectivity" in (*v.levers, *getattr(v, "only_when", ()))
        }
        assert gated == ({"parking_lot_street_required"} if zone in ("R-9 NB", "R-24 NB") else set()), zone


def test_every_connectivity_lot_is_inside_or_cut_inside_the_band() -> None:
    from shapely.geometry import shape

    data = _c7_file("washington_local_street_connectivity")
    feats = data["features"]
    # 1027 from chunk 7, 7125 from the chunk 6 re-read (FOLLOWUPS 135), 27 from chunk 8,
    # 3157 from North Bethany's Map 19 (FOLLOWUPS 246); less 647 a misplaced Aloha sheet
    # put in the lands, and 35 the first trace missed (FOLLOWUPS 382); 115 whose shading
    # the sheets' own labels and lines covered (FOLLOWUPS 508, 2026-12-24). Read from the
    # county's own layer since 2026-12-26: 10347 inside, 675 cut, and the shaded edge of
    # 683 lots that are off the lands (test_washco_county_layer_508.py).
    assert len(feats) == 11705 and sum(data["source"]["counts"].values()) == 11705
    assert len({f["properties"]["taxlot"] for f in feats}) == 11705
    assert {f["properties"]["plan"] for f in feats} == {
        "Raleigh Hills - Garden Home", "Bull Mountain", *C6_PLANS, "Metzger - Progress", "North Bethany"}
    for f in feats:
        p = f["properties"]
        assert p["zone"] in (*CONNECTIVITY_ZONES, *NB_CONNECTIVITY_ZONES) and p["why"] and "#L" in p["quote"]
        if p["answer"] == "inside":
            assert p["drawn_share_of_lot"] == 1
        elif p["answer"] == "edge":
            assert 0 < p["drawn_share_of_lot"] <= 0.101
        else:
            # A cut lot's share keeps clear of both band edges, so it is never read outside.
            assert p["answer"] == "unanswered" and 0.12 < p["drawn_share_of_lot"] < 0.88
        geom = shape(f["geometry"])
        assert geom.is_valid and not geom.is_empty


def test_north_bethany_lots_are_read_on_its_own_map_19() -> None:
    """FOLLOWUPS 246 (nb-connectivity, 2026-12-06). Bethany's Map 7.1 sends the
    subarea to Chapter 2's maps, whose Map 19 is a Local Street Connectivity
    map; the subarea plan sends new development to the standards for those
    lands. Every R-6 NB and R-15 NB lot is answered on that trace, so the
    parking-lot street row they take through `like` is no blanket hold."""
    from shapely.geometry import shape

    def q(ref: str) -> str:
        return " ".join(ProvenanceStore().quote(f"{WASHINGTON}/{ref}").split())

    assert "See North Bethany Subarea Plan maps, Chapter 2" in q("community-plan.bethany.txt#L1669-L1671")
    gde = q("community-plan.north-bethany-subarea.txt#L771,L923-L927")
    assert "All development shall be consistent with the following design elements" in gde
    assert "standards for Local Street Connectivity lands" in gde
    data = _c7_file("washington_local_street_connectivity")
    assert "Map 19 Local Street Connectivity" in data["source"]["map"]
    assert "9c22e330fc22f4daeb9635dbb1cc5f7286cc38dfec8b2f934af3f8bcb5ae4a65" in data["source"]["map"]
    nb = {k: v for k, v in data["source"]["counts"].items() if k.startswith("North Bethany|")}
    assert nb == {
        "North Bethany|R-6 NB|inside": 1572,  # the county's layer settles the two cut lots (508)
        "North Bethany|R-9 NB|inside": 507,
        "North Bethany|R-15 NB|inside": 703,
        "North Bethany|R-24 NB|inside": 375,
    }
    feats = [f for f in data["features"] if f["properties"]["plan"] == "North Bethany"]
    assert {f["properties"]["quote"] for f in feats} == {
        "or/washington/_unincorporated/community-plan.north-bethany-subarea.txt#L771,L923-L927"}
    for zone in ("R-6 NB", "R-15 NB"):
        f = next(f for f in feats if f["properties"]["zone"] == zone and f["properties"]["answer"] == "inside"
                 and shape(f["geometry"]).geom_type == "Polygon")
        assert _nb_facts(zone, shape(f["geometry"]))["washington_local_street_connectivity"] is True, zone
    assert {f["properties"]["answer"] for f in feats} == {"inside"}


def test_a_connectivity_lot_is_held_a_cut_lot_unknown_and_a_far_lot_clear() -> None:
    from shapely.affinity import translate
    from shapely.geometry import MultiPolygon, box, shape

    feats = _c7_file("washington_local_street_connectivity")["features"]
    inside = next(f for f in feats if f["properties"]["answer"] == "inside" and f["properties"]["zone"] == "R-6"
                  and shape(f["geometry"]).geom_type == "Polygon")
    lot = shape(inside["geometry"])
    assert _nb_facts("R-6", lot)["washington_local_street_connectivity"] is True
    minx, miny, _, _ = lot.bounds
    far = box(minx - 20000, miny - 20000, minx - 19900, miny - 19900)
    assert _nb_facts("R-6", far)["washington_local_street_connectivity"] is False
    half = MultiPolygon([lot, translate(lot, -20000, -20000)])
    # Half inside: unanswered, so the fact is left off and the screen holds the yard.
    assert "washington_local_street_connectivity" not in _nb_facts("R-6", half)


# --- the chunk 6 re-read (FOLLOWUPS 135, 134, 136; 2026-10-31) ---------------


def test_the_chunk_6_plans_are_stored_and_their_line_numbers_name_the_rules() -> None:
    def q(ref: str) -> str:
        return " ".join(ProvenanceStore().quote(f"{WASHINGTON}/{ref}").split())

    ar = "community-plan.aloha-reedville-cooper-mountain.txt"
    ch = "community-plan.cedar-hills-cedar-mill.txt"
    sw = "community-plan.sunset-west.txt"
    be = "community-plan.bethany.txt"
    for doc, ref in ((ar, "#L1413-L1416"), (ch, "#L2543-L2545"), (sw, "#L1170-L1173"), (be, "#L1376-L1380")):
        assert "1) Local Streets are required to connect to the existing system" in q(doc + ref), doc
    for doc, ref in ((ar, "#L1449-L1454"), (ch, "#L2563-L2569"), (be, "#L1419-L1424")):
        assert "shall be constructed as part of the development of the affected" in q(doc + ref), doc
    assert "176th Neighborhood" in q(f"{be}#L1417")
    assert "development of Tax Lot 1400 on Map 1S2 24AC" in q(f"{ar}#L1196-L1202")
    assert "Hargis road shall be prohibited except for emergency purposes" in q(f"{ar}#L1324-L1340")
    assert "Access onto Barnes Road from these properties shall be shared jointly" in q(f"{ch}#L2064-L2068")
    assert "only from SW Miller Road and shall be shared jointly" in q(f"{ch}#L2080-L2084")
    assert "shall be prohibited unless no alternatives exist" in q(f"{ch}#L752-L754")
    assert "Consolidated or shared access will be required" in q(f"{sw}#L802-L809")
    text = q(f"{be}#L1213-L1219")
    assert "Area of Special Concern No. 3" in text and "shall review the established character" in text


def test_the_chunk_6_lots_are_held() -> None:
    from shapely.geometry import shape

    lsc = _c7_file("washington_local_street_connectivity")["features"]
    held = collections.Counter(f["properties"]["plan"] for f in lsc if f["properties"]["answer"] != "edge")
    # Read from the county's own layer since 2026-12-26 (FOLLOWUPS 508).
    assert {p: held[p] for p in C6_PLANS} == {
        "Aloha - Reedville - Cooper Mountain": 2663,
        "Cedar Hills - Cedar Mill": 2178,
        "Sunset West": 482,
        "Bethany": 1418,
    }
    pr = {f["properties"]["taxlot"]: f for f in _c7_file("washington_plan_rule_unmeasured")["features"]}
    for tl, words in (
        ("1S224AC01400", "Winterborne"),
        ("1S101CB03800", "ASC 6"),
        ("1S101AB00801", "ASC 8"),
        ("1N132A000500", "NW CORNELL RD"),
        ("1N128BC04000", "Willow Creek"),
        ("1N119AD03700", "Laidlaw Road"),
    ):
        assert words in pr[tl]["properties"]["why"], tl
    # A Willow Creek lot fronting only the arterial has no alternative and is not held.
    assert "1N128AA00200" not in pr
    lot = shape(pr["1S224AC01400"]["geometry"])
    assert _nb_facts("R-15", lot)["washington_plan_rule_unmeasured"] is True


def test_bethany_asc_3_is_green_with_clear_objective_inside_the_ugb() -> None:
    from flats.score.flags import Colour
    from flats.score.screen import CLOSER_LOOK_REVIEW_CONDITIONS

    got = _bethany_screen(("bethany_asc_3",))
    assert got.colour is Colour.green
    (flag,) = [f for f in got.flags if f.code == "CLEAR-OBJECTIVE"]
    assert "bethany_asc_3" in flag.key and "established character" in flag.source
    outside = _bethany_screen(("bethany_asc_3",), inside_ugb=False)
    assert outside.colour is Colour.yellow
    assert CLOSER_LOOK_REVIEW_CONDITIONS in outside.reasons


def test_the_asc_3_outline_holds_dogwood_park_and_wildwood_and_its_cut_lots() -> None:
    from shapely.geometry import Point

    source = _bethany_file("bethany_asc_3")["source"]
    assert source["counts"] == {"R-5": {"inside": 142}, "R-6": {"inside": 2}}
    for tl in ("1N121BC10200", "1N121BC09100", "1N121AB08200", "1N121AB03800"):
        assert tl in source["how"]
    area = _bethany_area("bethany_asc_3")
    assert 89 < area.area / 43_560 < 92
    p = area.representative_point()
    assert _nb_facts("R-5", _box(p))["bethany_asc_3"] is True
    assert _nb_facts("R-5", _box(Point(p.x - 9000, p.y - 9000)))["bethany_asc_3"] is False


def test_raleigh_hills_asc_u_stays_yellow_and_carries_its_flag() -> None:
    """Steph 2026-10-31: 'Yellow with flag'."""
    import json

    from shapely.geometry import shape

    from flats.rules import loader
    from flats.score.flags import colour_rules, load_registry

    entry = load_registry()["RALEIGH-HILLS-ASC-U-CASE-74-96C"]
    # Below the yellow line: the plan-rule hold already makes the lot yellow.
    assert entry.severity < colour_rules().yellow_at_severity
    assert "Case #74-96C" in entry.description
    plain = _bethany_screen(())
    got = _bethany_screen(("raleigh_hills_asc_u",))
    assert got.colour is plain.colour and got.triage == plain.triage
    (flag,) = [f for f in got.flags if f.code == "RALEIGH-HILLS-ASC-U-CASE-74-96C"]
    assert flag.by == "RALEIGH_HILLS_ASC_U"
    data = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/raleigh-hills-asc-u.geojson").read_text(encoding="utf-8"))
    (feat,) = data["features"]
    assert feat["properties"]["taxlot"] == "1S123AA00100"
    got = _nb_facts("R-5", shape(feat["geometry"]))
    # The lot carries the flag and is still held by the plan-rule hold, so it stays yellow.
    assert got["raleigh_hills_asc_u"] is True and got["washington_plan_rule_unmeasured"] is True


# --- chunk 8 and FOLLOWUPS 137 (2026-10-31) ----------------------------------


def test_the_chunk_8_plans_are_stored_and_their_line_numbers_name_the_rules() -> None:
    def q(ref: str) -> str:
        return " ".join(ProvenanceStore().quote(f"{WASHINGTON}/{ref}").split())

    mp = "community-plan.metzger-progress.txt"
    eh = "community-plan.east-hillsboro.txt"
    sh = "community-plan.sherwood.txt"
    assert "Direct access to the site from Oleson Road shall be limited to SW 89th Avenue" in q(f"{mp}#L696-L703")
    text = q(f"{mp}#L718-L725")
    assert "Type III review provisions of the CDC" in text and "and not from Hall Boulevard" in text
    assert "approved prior to approval of an overall master plan for all properties" in q(f"{mp}#L736-L744")
    assert "1) Local Streets are required to connect to the existing" in q(f"{mp}#L866-L876")
    assert "shall address the city of Hillsboro's development standards" in q(f"{eh}#L854")
    assert "shall address the city of Hillsboro's development standards" in q(f"{eh}#L883")
    assert "General Design Element No. 15 shall be strictly applied" in q(f"{eh}#L885-L887")
    assert "prepare a site plan for the subject lot and all abutting lots" in q(f"{eh}#L765-L773")
    assert "in light of the proposed Arterial connecting Tonquin and Elsner Roads" in q(f"{sh}#L654-L658")
    assert "Shared or consolidated access shall be required" in q("community-plan.bethany.txt#L757-L759")


def test_the_chunk_8_lots_are_held() -> None:
    from shapely.geometry import shape

    pr = {f["properties"]["taxlot"]: f for f in _c7_file("washington_plan_rule_unmeasured")["features"]}
    held = collections.Counter(f["properties"]["plan"] for f in pr.values())
    # 21 until FOLLOWUPS 138 (2026-10-31) moved the 17 R-5 lots, then the 3 R-24 lots, to the overlay file.
    assert held["Metzger - Progress"] == 44 and held["East Hillsboro"] == 1
    for tl in ("1S126AC02400", "1S126AD04300"):
        assert "Oleson" in pr[tl]["properties"]["why"], tl
    assert "Hall" in pr["1S126DA06900"]["properties"]["why"]
    assert pr["1S136BD03100"]["properties"]["zone"] == "R-5"
    assert sum(f["properties"]["zone"] == "TO:R18-24" for f in pr.values()) == 28
    hillsboro = [f for f in pr.values() if f["properties"]["plan"] == "East Hillsboro"]
    assert sorted(f["properties"]["zone"] for f in hillsboro) == ["R-15"]
    assert all("Hillsboro" in f["properties"]["why"] for f in hillsboro)
    lot = shape(pr["1S126AC02400"]["geometry"])
    zone = pr["1S126AC02400"]["properties"]["zone"]
    assert _nb_facts(zone, lot)["washington_plan_rule_unmeasured"] is True
    lsc = collections.Counter(
        f["properties"]["plan"] for f in _c7_file("washington_local_street_connectivity")["features"]
        if f["properties"]["answer"] != "edge")
    assert lsc["Metzger - Progress"] == 28  # 27, + 1 on the county's layer (FOLLOWUPS 508)


def test_137_arterial_frontage_and_the_master_plan_ascs_are_reviews() -> None:
    from shapely.geometry import shape

    feats = _c7_file("washington_plan_review")["features"]
    assert len(feats) == 2 + 8222
    plans = {f["properties"]["plan"] for f in feats if "asc" not in f["properties"]}
    # FOLLOWUPS 137(a): every plan with lots; West Union has none.
    assert plans == {"Raleigh Hills - Garden Home", "Bull Mountain", *C6_PLANS,
                     "Metzger - Progress", "East Hillsboro", "Sherwood", "West Tigard"}
    whys = " ".join(f["properties"].get("why", "") for f in feats)
    for asc in ("Sunset West ASC 2", "Sunset West ASC 3", "Sunset West ASC 7", "Cedar Hills - Cedar Mill ASC 2",
                "Cedar Hills - Cedar Mill ASC 7", "Cedar Hills - Cedar Mill ASC 8", "Metzger - Progress ASC 18",
                "Metzger - Progress ASC 2", "Metzger - Progress ASC 9", "East Hillsboro ASC 3", "Sherwood ASC 2"):
        assert asc in whys, asc
    front = next(f for f in feats if f["properties"].get("why", "").startswith("fronts")
                 and f["properties"]["zone"] == "R-5" and shape(f["geometry"]).geom_type == "Polygon")
    p = front["properties"]
    assert p["answer"] == "inside" and "#L" in p["quote"]
    assert _nb_facts("R-5", shape(front["geometry"]))["washington_plan_review"] is True


# --- FOLLOWUPS 138 (2026-10-31): East Hillsboro takes Hillsboro's standards --


def test_east_hillsboro_r5_lots_take_the_stricter_of_county_and_hillsboro() -> None:
    """Steph 2026-10-31: the city standards are an overlay, the stricter governing."""
    import json

    from shapely.geometry import shape

    from flats.encode.load import load_trusted
    from flats.rules import loader

    rules = load_trusted(strict=False).rules
    lot = {"lot_sqft": 15_000.0, "lot_width_ft": 80.0}
    eh = "east_hillsboro_city_standards"

    def got(*held: str) -> dict:
        res = rules.resolve(WASHINGTON, "R-5", held, lot=lot)
        return {k: v.value for k, v in res.values.items()}

    plain, inside = got(), got(eh)
    # Outside the subareas nothing moves, and the city-only standards are silent.
    assert (plain["min_lot_sqft"], plain["setback_front_ft"], plain["setback_side_ft"]) == (7000, 15, 5)
    assert (plain["setback_rear_ft"], plain["max_height_ft"], plain["front_lot_line_corner"]) == (15, 35, "shortest")
    # 2026-11-06 (FOLLOWUPS 146): the county's own 407-6.4 strip now holds in and out of the subarea.
    assert plain["parking_lot_line_buffer_ft"] == 5
    for name in ("min_lot_width_ft", "min_lot_depth_ft", "max_coverage_pct",
                 "parking_max_per_unit", "parking_area_max_frontage_pct", "parking_alley_access_required"):
        assert name not in plain, name
    # Inside, the strictest of Hillsboro R-10, R-8.5, R-7 and R-6 where it is stricter.
    assert inside["min_lot_sqft"] == 10000 and inside["min_density_du_per_acre"] == 6.0
    assert (inside["setback_front_ft"], inside["setback_side_ft"], inside["setback_rear_ft"]) == (20, 10, 20)
    assert inside["max_height_ft"] == 25.0  # 2 1/2 stories at 10 ft (12.50.140 B.6)
    assert (inside["min_lot_width_ft"], inside["min_lot_depth_ft"], inside["max_coverage_pct"]) == (70, 90, 40)
    # 2026-11-06 (FOLLOWUPS 146): 5, the county's 407-6.4 strip beats Hillsboro's 4; the stricter holds.
    assert inside["parking_lot_line_buffer_ft"] == 5 and inside["parking_max_per_unit"] == 2
    assert inside["parking_area_max_frontage_pct"] == 50 and inside["parking_alley_access_required"] is True
    assert inside["front_lot_line_corner"] == "both" and inside["min_frontage_ft"] == 12
    # The county's own figure stays where it is the stricter one, and nothing goes ambiguous.
    assert inside["setback_garage_entrance_ft"] == 20 and inside["min_building_separation_ft"] == 6
    assert got(eh, "corner_lot")["max_coverage_pct"] == 45
    assert got(eh, "attached_wall")["setback_side_ft"] == 10
    units = got(eh, "unit_lots")
    assert units["min_frontage_ft"] == 15 and units["min_lot_sqft"] == 1500
    assert units["max_density_du_per_acre"] == 17.4
    assert got(eh, "unit_lots", "flag_lot")["min_frontage_ft"] == 25

    data = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/east-hillsboro-city-standards.geojson")
                      .read_text(encoding="utf-8"))
    assert data["source"]["drawn"] is True
    feats = data["features"]
    # 2026-10-31 (FOLLOWUPS 138 R-24): the three R-24 lots joined, mapped RH (MR-2).
    assert len(feats) == 17 + 3
    assert collections.Counter(f["properties"]["zone"] for f in feats) == {"R-5": 17, "R-24": 3}
    facts = _nb_facts("R-5", shape(feats[0]["geometry"]))
    # The overlay answers the hold the plan put on these lots: they are no longer held.
    assert facts[eh] is True and facts["washington_plan_rule_unmeasured"] is False
    # 1S123AA00100 is Raleigh Hills - Garden Home's ASC U lot, not East Hillsboro's
    # (Steph 2026-10-31 'Yellow with flag'): outside the overlay, still held.
    assert "1S123AA00100" not in {f["properties"]["taxlot"] for f in feats}
    assert all(f["properties"]["taxlot"].startswith("1S211BB") for f in feats if f["properties"]["zone"] == "R-5")
    held = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/washington-plan-rule-unmeasured-lots.geojson")
                      .read_text(encoding="utf-8"))
    (rh,) = [f for f in held["features"] if f["properties"]["taxlot"] == "1S123AA00100"]
    assert rh["properties"]["plan"] == "Raleigh Hills - Garden Home"
    assert "Case #74-96C" in rh["properties"]["why"]
    rh_facts = _nb_facts("R-5", shape(rh["geometry"]))
    assert rh_facts[eh] is False and rh_facts["washington_plan_rule_unmeasured"] is True
    assert rh_facts["raleigh_hills_asc_u"] is True


def test_east_hillsboro_r24_lots_take_the_stricter_of_county_and_hillsboro_mr2() -> None:
    """Steph 2026-10-31: Hillsboro's plan map, where it names the designation,
    picks the zone; it maps the three R-24 lots RH, which MR-2 implements."""
    import json

    from shapely.geometry import shape

    from flats.encode.load import load_trusted
    from flats.rules import loader

    rules = load_trusted(strict=False).rules
    lot = {"lot_sqft": 9_502.0, "lot_width_ft": 70.0}
    eh = "east_hillsboro_city_standards"

    def res(*held: str) -> dict:
        return rules.resolve(WASHINGTON, "R-24", held, lot=lot).values

    def got(*held: str) -> dict:
        return {k: v.value for k, v in res(*held).items()}

    plain, inside = got(), got(eh)
    # Outside the subareas the county district is as it was.
    assert (plain["min_lot_sqft"], plain["setback_front_ft"], plain["max_height_ft"]) == (7000, 10, 35)
    for name in ("min_density_du_per_acre", "max_density_du_per_acre", "min_lot_width_ft", "min_lot_depth_ft",
                 "max_coverage_pct", "parking_max_per_unit", "parking_alley_access_required", "min_frontage_ft"):
        assert name not in plain, name
    # Inside, MR-2 where it is stricter (Table 12.22.250-1).
    assert inside["min_lot_sqft"] == 8000  # 2,000 a unit, four units
    assert inside["min_density_du_per_acre"] == 17
    # MR-2's 21.25 ceiling is stated, but on a plex the state lock wins: OAR
    # 660-046-0220(2)(b), preempts always (the county's own "not a consideration").
    assert "max_density_du_per_acre" not in inside
    assert inside["setback_front_ft"] == 15 and inside["max_height_ft"] == 30.0  # 3 stories at 10 ft
    assert (inside["min_lot_width_ft"], inside["min_lot_depth_ft"], inside["min_frontage_ft"]) == (55, 85, 25)
    assert inside["max_coverage_pct"] == 50 and inside["parking_max_per_unit"] == 2
    # 2026-11-06 (FOLLOWUPS 146): 5, the county's 407-6.4 strip beats Hillsboro's 4; the stricter holds.
    assert inside["parking_lot_line_buffer_ft"] == 5 and inside["parking_alley_access_required"] is True
    assert inside["front_lot_line_corner"] == "both"
    # The county's figure stays where it is the stricter one.
    assert (inside["setback_side_ft"], inside["setback_rear_ft"], inside["setback_street_side_ft"]) == (5, 12, 8)
    assert inside["setback_garage_entrance_ft"] == 20
    # MR-2 prints its densities per net acre; the overlay keeps Hillsboro's net acre.
    r = res(eh)
    assert r["min_density_du_per_acre"].measured_on == "net_developable_area"
    assert r["min_density_du_per_acre"].net_area is not None
    ru = res(eh, "unit_lots")["max_density_du_per_acre"]
    assert ru.measured_on == "net_developable_area" and ru.net_area is not None
    assert got(eh, "attached_wall")["setback_side_ft"] == 5
    units = got(eh, "unit_lots")
    assert units["max_density_du_per_acre"] == 21.25 and units["min_frontage_ft"] == 25
    assert units["min_lot_sqft"] == 8000 and units["max_coverage_pct"] == 75

    data = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/east-hillsboro-city-standards.geojson")
                      .read_text(encoding="utf-8"))
    r24 = {f["properties"]["taxlot"]: f for f in data["features"] if f["properties"]["zone"] == "R-24"}
    assert set(r24) == {"1S211BC00100", "1S211BC00102", "1S211BC00103"}
    assert all("RH" in f["properties"]["why"] for f in r24.values())
    facts = _nb_facts("R-24", shape(r24["1S211BC00103"]["geometry"]))
    assert facts[eh] is True and facts["washington_plan_rule_unmeasured"] is False
    # The R-15 lot, RM on the city's map, stays held.
    held = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/washington-plan-rule-unmeasured-lots.geojson")
                      .read_text(encoding="utf-8"))
    eh_held = [f["properties"] for f in held["features"] if f["properties"]["plan"] == "East Hillsboro"]
    assert [(p["taxlot"], p["zone"]) for p in eh_held] == [("1S202CC01100", "R-15")]
    # The evidence is kept beside the trace.
    meta = json.loads((loader.AREAS_ROOT / "or/washington/_unincorporated/hillsboro-comprehensive-plan-land-use.layer21.meta.json")
                      .read_text(encoding="utf-8"))
    import hashlib
    raw = (loader.AREAS_ROOT / "or/washington/_unincorporated" / meta["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == meta["sha256"]
    assert {f["attributes"]["COMP_DESCR"] for f in json.loads(raw)["features"]} == {"RH", "C"}


# FOLLOWUPS 222 (2026-11-30). 501-8.1 E outside the TO districts: "development
# outside a Transit Oriented District but adjacent to a designated Special Area
# street" records the same easement along that frontage. The county's TSP
# Special Area Streets layer (TSP_Layers/MapServer/8) is now held as a line,
# and a lot within 60 ft of a Neighborhood Route, Commercial Street or Local
# Street centreline is held on the street side yard (YELLOW, never RED).
SAS = "washington_special_area_street"
SAS_ZONES = ("R-5", "R-6", "R-9", "R-15", "R-24", "R-25+", "NMU", "CCMU")


def _sas_lines() -> list[dict]:
    import json

    from flats.rules import loader

    area = load_rules()[WASHINGTON].drawn_areas[SAS]
    return json.loads((loader.AREAS_ROOT / area.file).read_text(encoding="utf-8"))["features"]


def test_the_special_area_street_area_is_a_line_of_the_three_named_types(washington: Layer) -> None:
    from flats.rules.conditions import DRAWN_CONDITIONS, condition

    area = washington.drawn_areas[SAS]
    assert area.condition == SAS and area.within_ft == 60
    assert set(area.zones) == set(SAS_ZONES)
    assert not any(z.startswith("TO:") for z in area.zones)
    fact = condition(SAS)
    assert fact.kind == "site_fact" and fact.assume is None and SAS in DRAWN_CONDITIONS
    feats = _sas_lines()
    assert len(feats) == 149
    types = {f["properties"]["TYPE"] for f in feats}
    # 501-8.1 E names these three; 501-8.2 H's collector easement is TO-only.
    assert not any("Collector" in t for t in types)
    assert {t.replace("Proposed ", "") for t in types} == {
        "Special Area Neighborhood Route", "Special Area Commercial Street", "Special Area Local Street"}


@pytest.mark.parametrize("zone", SAS_ZONES)
def test_the_special_area_street_holds_the_street_side_yard(zone: str) -> None:
    from flats.rules.resolver import RuleSet

    got = RuleSet(load_rules()).resolve("or/washington/_unincorporated", zone)
    assert SAS in got.levers, zone
    assert SAS in got.values["setback_street_side_ft"].unencoded, zone


@pytest.mark.parametrize("zone", ["TO:R24-40", "TO:R40-80"])
def test_the_other_to_districts_take_the_easement_hold_too(zone: str) -> None:
    from flats.rules.resolver import RuleSet

    got = RuleSet(load_rules()).resolve("or/washington/_unincorporated", zone)
    assert SAS in got.values["setback_front_max_ft"].unencoded, zone
    assert "sidewalk_easement" not in got.levers, zone


def test_a_lot_on_a_special_area_street_is_held_and_one_a_block_away_is_not() -> None:
    from shapely.geometry import box, shape

    line = shape(next(f for f in _sas_lines() if f["properties"]["TYPE"] == "Special Area Local Street")["geometry"])
    mid = line.interpolate(0.5, normalized=True)
    # A 50 x 100 ft lot whose nearest corner stands 25 ft off the centreline.
    near = box(mid.x + 25, mid.y + 25, mid.x + 75, mid.y + 125)
    if near.distance(line) > 60:
        near = box(mid.x - 75, mid.y - 125, mid.x - 25, mid.y - 25)
    assert near.distance(line) <= 60
    assert _nb_facts("R-5", near)[SAS] is True
    far = box(mid.x + 20000, mid.y + 20000, mid.x + 20050, mid.y + 20100)
    assert _nb_facts("R-5", far)[SAS] is False
    # A TO lot is asked the same fact off the TOD file (2026-11-30 ruling).
    assert _nb_facts("TO:R9-12", near)[SAS] is True
    assert _nb_facts("TO:R9-12", far)[SAS] is False


# 2026-11-30 ruling 2026-11-30-washington-special-area-map-2015, "Trust the 2015
# map": in the TO districts the easement hold reaches only a lot on a mapped
# Special Area street (collectors included, 501-8.2 H) or near a Special Area
# street corridor; the rest of the district is released from it.
SAS_TOD = "washington_special_area_street_tod"


def _tod_features() -> list[dict]:
    import json

    from flats.rules import loader

    area = load_rules()[WASHINGTON].drawn_areas[SAS_TOD]
    return json.loads((loader.AREAS_ROOT / area.file).read_text(encoding="utf-8"))["features"]


def test_the_tod_area_holds_the_whole_layer_with_collectors_and_corridors(washington: Layer) -> None:
    area = washington.drawn_areas[SAS_TOD]
    assert area.condition == SAS and area.within_ft == 60
    assert set(area.zones) == set(TO_SAS_ZONES)
    assert not set(area.zones) & set(washington.drawn_areas[SAS].zones)
    feats = _tod_features()
    lines = [f for f in feats if f["geometry"]["type"] in ("LineString", "MultiLineString")]
    corridors = [f for f in feats if f["properties"].get("REACH") == "area"]
    assert len(lines) == 161 and len(corridors) == 7 and len(feats) == 168
    assert sum("Collector" in f["properties"]["TYPE"] for f in lines) == 12
    assert all("Special Area" in f["properties"]["TYPE"] for f in corridors)
    assert all(f["geometry"]["type"] in ("Polygon", "MultiPolygon") for f in corridors)
    # The non-collector lines are the outside-TOD file's, feature for feature.
    outside = {f["properties"]["OBJECTID"]: f["geometry"] for f in _sas_lines()}
    inside = {f["properties"]["OBJECTID"]: f["geometry"] for f in lines if "Collector" not in f["properties"]["TYPE"]}
    assert inside == outside


def test_a_collector_holds_a_to_lot_but_not_an_r5_lot() -> None:
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    collectors = [shape(f["geometry"]) for f in _tod_features() if "Collector" in f["properties"]["TYPE"]]
    others = unary_union([shape(f["geometry"]) for f in _sas_lines()])
    lot = None
    for collector in collectors:
        mid = collector.interpolate(0.5, normalized=True)
        for dx, dy in ((25, 25), (-75, -125), (25, -125), (-75, 25)):
            got = box(mid.x + dx, mid.y + dy, mid.x + dx + 50, mid.y + dy + 100)
            if got.distance(collector) <= 60 and got.distance(others) > 60:
                lot = got
                break
        if lot is not None:
            break
    assert lot is not None, "no collector lies clear of the other Special Area lines"
    assert _nb_facts("TO:R24-40", lot)[SAS] is True
    assert _nb_facts("R-5", lot)[SAS] is False


def test_a_lot_deep_inside_a_corridor_is_held() -> None:
    from shapely.geometry import box, shape

    corridor = max(
        (shape(f["geometry"]) for f in _tod_features() if f["properties"].get("REACH") == "area"),
        key=lambda g: g.area,
    )
    inner = corridor.buffer(-70)
    assert not inner.is_empty
    c = inner.representative_point()
    lot = box(c.x - 5, c.y - 5, c.x + 5, c.y + 5)
    assert corridor.contains(lot) and lot.distance(corridor.boundary) > 60
    assert _nb_facts("TO:R40-80", lot)[SAS] is True
    # A TO lot a long way from every line and corridor is released.
    far = box(c.x + 30000, c.y + 30000, c.x + 30050, c.y + 30100)
    assert _nb_facts("TO:R40-80", far)[SAS] is False


def test_a_within_ft_file_takes_a_polygon_only_when_it_reaches_as_an_area(tmp_path) -> None:
    from flats.rules.loader import _line_area_problem
    from flats.tests.test_oregon_city_thimble_creek import _block_with
    from flats.tests.test_rules import PORTLAND, portland

    tod = load_rules()[WASHINGTON].drawn_areas[SAS_TOD].file
    root = tmp_path / "jurisdictions"
    portland(root, "  CM2:\n    quadplex_allowed: true\n", extra=_block_with(tod, "60"))
    assert load_rules(root)[PORTLAND].drawn_areas["sub_district"].within_ft == 60.0
    assert _line_area_problem(60, tod) is None


def test_the_2015_map_ruling_is_registered() -> None:
    import yaml

    from flats.rules.loader import AREAS_ROOT

    path = AREAS_ROOT.parent / "rulings.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))
    entry = next(e for e in entries if e["id"] == "2026-11-30-washington-special-area-map-2015")
    assert entry["scope"]["county"] == "washington" and entry["scope"]["city"] == "_unincorporated"
    assert set(entry["scope"]["zones"]) == set(TO_SAS_ZONES)
    assert "2015" in entry["ruling"]
