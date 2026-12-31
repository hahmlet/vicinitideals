"""Shop ground (FOLLOWUPS 543): what the reading says of a lot, the layer it
reads and the hold assign puts on (:mod:`flats.ingest.retail_land`)."""

from __future__ import annotations

import dataclasses
import json
import re

import pandas as pd
import pytest
import shapely

from flats.ingest import retail_land as shops

pytestmark = pytest.mark.unit

RULES = dataclasses.replace(shops.load_rules(), looked={})
KEY = ("multnomah", "A  -1")
LOT = shapely.box(0, 0, 100, 100)


def _one(*grounds, rules=RULES, looked=None):
    if looked:
        rules = dataclasses.replace(rules, looked={KEY: looked})
    row = {"county": KEY[0], "tlid": KEY[1], "wkb": shapely.to_wkb(LOT)}
    return shops.read([row], [(g, "osm:way/1", "Hill Shops") for g in grounds], rules).get(KEY)


def test_a_lot_half_on_shop_ground_is_read_at_institutional_lands_own_share():
    from flats.geom.institutional import load_rules

    assert RULES.min_share == load_rules().min_share == 0.5
    got = _one(shapely.box(-50, 0, 50, 100))
    assert got.kind == shops.UNREAD and "50% of the lot as shop ground, Hill Shops" in got.said
    assert _one(shapely.box(-50, 0, 49, 100)) is None
    assert _one(shapely.box(0, 0, 30, 100), shapely.box(0, 0, 30, 100)) is None  # the same ground twice
    assert _one() is None


def test_a_lot_looked_at_says_what_was_seen_and_empty_land_is_not_held():
    assert _one(LOT, looked=("strip", "5 Hill St, three shops")).said.startswith(RULES.kinds["strip"].words + ": 5 Hill St")
    frame = pd.DataFrame([_row("A  -1", "green")])
    for kind, colour in [("vacant", "green"), ("not_a_shop", "green"), ("one_shop", "yellow"), ("centre", "yellow")]:
        got, lots = shops.held(frame, {KEY: _one(LOT, looked=(kind, "seen"))}, RULES)
        assert list(got["colour"]) == [colour] and sum(lots.values(), []) == ([KEY[1]] if colour == "yellow" else [])


def _row(tlid, colour):
    return {
        "TLID": tlid, "design": "d", "colour": colour, "triage": "unknown", "if_signed": colour,
        "reasons": "", "if_signed_reasons": "", "flags": "", "fits": True,
    }


def test_a_lot_nobody_looked_at_is_held_and_a_red_one_is_left_alone():
    frame = pd.DataFrame([_row("A  -1", "green"), _row("A  -1", "red"), _row("A  -2", "green")])
    got, lots = shops.held(frame, {KEY: _one(LOT)}, RULES)
    assert lots[shops.RETAIL_LAND] == ["A  -1"] and list(got["colour"]) == ["yellow", "red", "green"]
    assert list(got["reasons"]) == [shops.RETAIL_LAND, "", ""]
    assert json.loads(got["flags"].iloc[0])[0]["code"] == shops.FLAG


@pytest.mark.parametrize(
    ("was", "now", "said"),
    [
        ("min_share: 0.5", "min_share: 0", "not a share"),
        ("unread: {answer: hold", "unread: {answer: clear", "nobody has looked at is held"),
        ("vacant: {answer: clear", "vacant: {answer: green", "need an answer"),
        ("homes_class: 7", "homes_class: ''", "first digit"),
        ("min_land_share: 0.5", "min_land_share: 0.4", "worth at least the building"),
        ("max_building_sqft: 9", "max_building_sqft: 0", "worth at least the building"),
        ("kind: a, saw: x", "kind: a, saw: x, with: []", "names no other lot"),
        ("kind: a, saw: x", "kind: a, saw: x, with: [T]", "names no other lot"),
        ("kind: a, saw: x", "kind: vacant, saw: x, with: [U]", "not judged on value"),
        ("kind: a, saw: x", "kind: b, saw: x", "no known kind"),
        ("kind: a, saw: x", "kind: unread, saw: x", "no known kind"),
        ("kind: a, saw: x", "kind: vacant", "without saying"),
        ("kind: a, saw: x", "kind: note", "without saying"),
    ],
)
def test_a_config_that_could_open_a_lot_by_mistake_is_refused(tmp_path, was, now, said):
    text = (
        "min_share: 0.5\nlayer: x\nmarks: y\nhomes_class: 7\ncleanup_tags: [shop=car]\nland_value: {min_land_share: 0.5, max_building_sqft: 9}\n"
        "kinds:\n  unread: {answer: hold, words: w}\n  a: {answer: land_value, words: w}\n"
        "  note: {answer: car_park_note, words: w}\n  vacant: {answer: clear, words: w}\nlooked:\n  - {county: c, tlid: T, kind: a, saw: x}\n"
    )
    path = tmp_path / "retail_land.yaml"
    path.write_text(text, encoding="utf-8")
    assert shops.load_rules(path).looked == {("c", "T"): ("a", "x")}
    path.write_text(text.replace(was, now), encoding="utf-8")
    with pytest.raises(ValueError, match=said):
        shops.load_rules(path)


def test_the_answers_steph_gave_and_what_stays_held():
    """Steph 2026-12-27: a small shop is judged on where its value is; a car business is
    never cleared. No big store, shared car park or doubtful building goes with them."""
    rules = shops.load_rules()
    by = {a: {k for k, v in rules.kinds.items() if v.answer == a} for a in (shops.CLEAR, shops.VALUE, shops.DIRTY, shops.HOLD)}
    assert by[shops.CLEAR] == {"vacant", "not_a_shop"} and by[shops.VALUE] == {"strip", "one_shop"}
    assert by[shops.DIRTY] == {"car_business", "old_fuel", "cars_unclear", "gun_range", "old_cars", "scrap_yard"}
    assert by[shops.HOLD] == {"unread", "centre", "shared", "big_store", "unclear", "yard", "garden_centre", "shop_car_park", "car_park_unknown"}
    assert {k for k, v in rules.kinds.items() if v.answer in (shops.PARK_NOTE, shops.BUILDING_NOTE)} == {"car_park", "office"}
    assert (rules.value.min_land_share, rules.value.max_building_sqft) == (0.5, 10_000)
    kind = {t: k for (_, t), (k, _) in rules.looked.items()}
    # A lone supermarket's car park, a lot of a 2.9 acre plaza, an animal clinic, a closed
    # garage, a parts store.
    assert [kind[t] for t in ("1N2E19DA  -11501", "1N2E32DD  -00500", "1S2E16CB  -04300", "1S2E16BB  -13800", "1N2E22AC  -01100")] == [
        "big_store", "shared", "unclear", "car_business", "car_business",
    ]
    assert kind["1N2E22BB  -04100"] == kind["1S2E01BB  -08200"] == "not_a_shop"  # a truck yard, an empty warehouse
    # FOLLOWUPS 620: three churches, a nursing home and a veterans' hall park on these.
    for tlid in ("1N2E34BC  -09600", "1N2E27BD  -03500", "1N2E33CA  -12900", "1S2E15DA  -02700", "1S2E21CD  -03700"):
        assert kind[tlid] == "car_park", tlid


ROLL = {"LANDVAL": 300_000.0, "BLDGVAL": 200_000.0, "BLDGSQFT": 2_000.0, "STATECLASS": "201"}


@pytest.mark.parametrize(
    ("over", "yes", "said"),
    [
        ({}, True, "land at $300,000 and the building at $200,000"),
        ({"BLDGVAL": 300_000.0}, True, "$300,000"),  # as much in the land as in the building
        ({"BLDGVAL": 300_001.0}, False, "$300,001"),
        ({"BLDGSQFT": 10_001.0}, False, "a large business"),
        ({"footprint_sqft": 10_001.0}, False, "a large business"),  # the building seen is bigger than the roll's
        ({"BLDGVAL": 0.0}, False, "does not value or measure"),  # it stands there and nobody valued it
        ({"BLDGSQFT": None}, False, "does not value or measure"),
        ({"LANDVAL": 0.0}, False, "no land or building value"),
        ({"LANDVAL": None}, False, "no land or building value"),
        ({"BLDGVAL": float("nan")}, False, "no land or building value"),
        ({"BLDGVAL": 0.0, "BLDGSQFT": 0.0}, False, "no building stands on it"),  # a car park alone: whose?
    ],
)
def test_the_value_is_in_the_land_only_where_the_county_says_so(over, yes, said):
    got, words = shops.value_answer([{**ROLL, **over}], RULES)
    assert got is yes and said in words


def test_a_shop_on_two_lots_is_judged_whole():
    """A car park beside its shop reads as all land: the shop's building is on the next lot."""
    park = {"LANDVAL": 100_000.0, "BLDGVAL": 0.0, "BLDGSQFT": 0.0}
    assert shops.value_answer([park, ROLL], RULES)[0] is True
    assert shops.value_answer([park, {**ROLL, "BLDGVAL": 900_000.0}], RULES)[0] is False
    assert shops.value_answer([park, None], RULES)[0] is False  # the other lot is not on the roll

    here = {"county": KEY[0], "tlid": KEY[1], "wkb": shapely.to_wkb(LOT), **park}
    shop = {"county": KEY[0], "tlid": "A  -2", "wkb": shapely.to_wkb(shapely.box(100, 0, 200, 100)), **ROLL}
    rules = dataclasses.replace(RULES, looked={KEY: ("one_shop", "its car park")}, joined={KEY: ("A  -2",)})
    assert shops.read([here, shop], [], rules)[KEY].reason == shops.SHOP_BUYOUT
    assert shops.read([here], [], rules)[KEY].reason == shops.SHOP_VALUE


def _marked(*marks, looked=None, **over):
    """The reading of a lot with ``marks`` (x, dirty) on it, off all shop ground."""
    rules = dataclasses.replace(RULES, looked={KEY: looked} if looked else {})
    row = {"county": KEY[0], "tlid": KEY[1], "wkb": shapely.to_wkb(LOT), **ROLL, **over}
    return shops.read([row], [], rules, [shops.Mark(shapely.Point(x, 50), "Ann's", dirty) for x, dirty in marks]).get(KEY)


def test_a_shop_the_map_marks_is_asked_and_a_house_with_one_is_not():
    assert _marked((50, False)).reason == shops.SHOP_BUYOUT and "Ann's" in _marked((50, False)).said
    assert _marked((50, False), BLDGVAL=900_000.0).reason == shops.SHOP_VALUE
    assert _marked((150, False)) is None and _marked() is None  # next door; nothing marked
    assert _marked((50, False), STATECLASS="101") is None  # a business run from home


def test_a_shop_below_homes_keeps_its_colour_by_what_stands_there():
    """The coordinator's reading of 2026-12-27: existing buildings stay green. By the
    county's class, and only where a building stands; self-storage (2xx) is still tested."""
    dear = {"BLDGVAL": 9_000_000.0, "BLDGSQFT": 40_000.0}
    flats = _marked((50, False), STATECLASS="701", **dear)
    assert flats.reason == shops.SHOP_HOMES and "apartments" in flats.said and "Ann's" in flats.said
    assert _marked(looked=("strip", "cafes below"), STATECLASS="701", **dear).reason == shops.SHOP_HOMES
    assert _marked((50, False), STATECLASS="201", **dear).reason == shops.SHOP_VALUE
    assert _marked((50, False), STATECLASS="700", BLDGVAL=0.0, BLDGSQFT=0.0).reason == shops.SHOP_VALUE
    assert _marked((50, True), STATECLASS="701", **dear).reason == shops.CLEANUP
    assert _marked(looked=("big_store", "a supermarket"), STATECLASS="701", **dear).reason == shops.RETAIL_LAND
    got, lots = shops.held(pd.DataFrame([_row("A  -1", "green")]), {KEY: flats}, RULES)
    assert list(got["colour"]) == ["green"] and lots[shops.SHOP_HOMES] == [KEY[1]] and not lots[shops.SHOP_BUYOUT]
    assert [f["code"] for f in json.loads(got["flags"].iloc[0])] == ["SHOP-BELOW-HOMES"]


def test_a_car_business_is_held_whatever_the_land_is_worth():
    """Steph 2026-12-27: "Car businesses no due to environmental remediation risk"."""
    assert _marked((50, True)).reason == _marked((50, True), STATECLASS="101").reason == shops.CLEANUP
    assert _marked((50, False), (60, True)).reason == shops.CLEANUP
    assert _marked(looked=("car_business", "a garage")).reason == shops.CLEANUP
    assert _marked((50, True), looked=("one_shop", "three units")).reason == shops.CLEANUP  # a cleaner in the strip
    tags = shops.load_rules().cleanup_tags
    assert {"shop=car_repair", "amenity=fuel", "amenity=car_wash", "shop=dry_cleaning"} <= tags


@pytest.mark.parametrize(
    ("kind", "colour", "reason"),
    [
        ("car_park", "green", shops.CAR_PARK),
        ("office", "green", shops.BUILDING),
        ("shop_car_park", "yellow", shops.RETAIL_LAND),
        ("car_park_unknown", "yellow", shops.RETAIL_LAND),
        ("old_fuel", "yellow", shops.CLEANUP),
        ("cars_unclear", "yellow", shops.CLEANUP),
        ("old_cars", "yellow", shops.CLEANUP),
    ],
)
def test_a_car_park_is_held_only_where_a_shop_uses_it_or_may(kind, colour, reason):
    """The coordinator's calls of 2026-12-27, and Steph's on gas stations: a church's or an office's car park keeps its
    colour with a note, a shop's does not, and an old gas station is held for clean-up."""
    reading = _marked(looked=(kind, "seen"))
    assert reading.reason == reason and "OpenStreetMap" not in reading.said  # no shop ground is drawn there
    got, lots = shops.held(pd.DataFrame([_row("A  -1", "green")]), {KEY: reading}, RULES)
    assert list(got["colour"]) == [colour] and lots[reason] == [KEY[1]]
    assert [f["code"] for f in json.loads(got["flags"].iloc[0])] == [shops.FLAGS[reason]]
    if colour == "green":  # a garage the map marks there still holds it
        assert _marked((50, True), looked=(kind, "seen")).reason == shops.CLEANUP


def test_an_outline_that_grazes_the_lot_is_the_next_lots_shop():
    def got(box):
        row = {"county": KEY[0], "tlid": KEY[1], "wkb": shapely.to_wkb(LOT), **ROLL}
        return shops.read([row], [], RULES, [shops.Mark(shapely.box(*box), "S", False)]).get(KEY)

    assert got((95, 0, 200, 20)) is None
    assert got((60, 0, 130, 20)) is not None  # most of the shop
    assert got((70, 0, 400, 100)) is not None  # 30% of the lot under a bigger shop


def test_a_mark_is_asked_of_a_green_alone_and_a_cleared_shop_carries_the_note():
    value, note, dirty = _marked((50, False), BLDGVAL=900_000.0), _marked((50, False)), _marked((50, True))
    frame = pd.DataFrame([_row("A  -1", "green")])
    for reading, colour, reason in [(value, "yellow", shops.SHOP_VALUE), (note, "green", shops.SHOP_BUYOUT), (dirty, "yellow", shops.CLEANUP)]:
        got, lots = shops.held(frame, {KEY: reading}, RULES)
        assert list(got["colour"]) == [colour] and lots[reason] == [KEY[1]]
        assert [f["code"] for f in json.loads(got["flags"].iloc[0])] == [shops.FLAGS[reason]]
    for colour in ("yellow", "red"):
        got, lots = shops.held(pd.DataFrame([_row("A  -1", colour)]), {KEY: value}, RULES)
        assert list(got["colour"]) == [colour] and not any(lots.values()) and not got["reasons"].iloc[0]


def test_the_marks_pull_keeps_what_is_open_and_the_committed_ones_name_every_car_business():
    def geo(**props):
        return {"geometry": shapely.geometry.mapping(shapely.Point(1, 1)), "properties": {"osm": "node/1", **props}}

    rows = shops.marks_of([geo(shop="bakery;tyres"), geo(shop="vacant"), geo(amenity="fuel", shop="no"), geo(amenity="school"), geo()])
    assert [r["tags"] for r in rows] == ["shop=bakery;shop=tyres", "amenity=fuel"]

    rules = shops.load_rules()
    meta = json.loads((shops.ROOT / rules.marks / shops.MARKS).with_suffix(".json").read_text(encoding="utf-8"))
    raw = pd.read_parquet(shops.ROOT / rules.marks / shops.MARKS)
    assert meta["kept"] == len(raw) > 15_000 and "Open Database" in meta["licence"]
    seen = {t for tags in raw["tags"] for t in tags.split(";")}
    carlike = {t for t in seen if re.search(r"car(_|$)|tyre|motor|truck|fuel|gas$|trailer|vehicle|auto|boat|caravan|dry_clean", t)}
    assert carlike <= rules.cleanup_tags, sorted(carlike - rules.cleanup_tags)


def test_the_pull_keeps_shop_ground_only():
    def geo(geom, **props):
        return {"geometry": shapely.geometry.mapping(geom), "properties": props}

    rows = shops.rows_of([
        geo(LOT, landuse="retail", osm="way/1", name="Hill Shops"),
        geo(LOT, landuse="commercial", osm="way/2"),
        geo(shapely.Point(1, 1), landuse="retail", osm="node/3"),
        {"geometry": None, "properties": {"landuse": "retail"}},
    ])
    assert [(r["source"], r["name"]) for r in rows] == [("osm:way/1", "Hill Shops")]


def test_an_empty_pull_writes_nothing_and_a_missing_layer_stops_the_run(tmp_path):
    with pytest.raises(SystemExit, match="nothing written"):
        shops.write([], tmp_path / "out", fetched_at="now")
    assert not (tmp_path / "out").exists()
    with pytest.raises(SystemExit, match="no lot was checked for a shop's ground"):
        shops.load(tmp_path)
    with pytest.raises(SystemExit, match="no lot was checked for a shop or a car business"):
        shops.load_marks(RULES, tmp_path)


def test_the_committed_layer_says_where_it_came_from_and_holds_the_named_centres():
    rules = shops.load_rules()
    meta = json.loads((shops.ROOT / rules.layer / shops.META).read_text(encoding="utf-8"))
    layer = shops.load(rules=rules)
    assert meta["kept"] == len(layer) > 2000 and meta["fetched_at"] and "Open Database" in meta["licence"]
    names = {n for _, _, n in layer}
    assert {"Garden Home Marketplace", "Eastport Plaza", "San Rafael Center", "Menlo Park Plaza"} <= names


def test_no_lot_looked_at_here_is_also_ruled_red_by_name():
    """One place says what a shop's lot is: RED in roll_red.yaml, or a kind here."""
    import yaml

    red = yaml.safe_load((shops.ROOT / "flats/config/roll_red.yaml").read_text(encoding="utf-8"))
    centres = {(r["county"], r["tlid"]) for r in red["tiers"]["shopping_centre"]["lots"]}
    assert centres and not centres & set(shops.load_rules().looked)
