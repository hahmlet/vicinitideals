"""Shop ground (FOLLOWUPS 543): what the reading says of a lot, the layer it
reads and the hold assign puts on (:mod:`flats.ingest.retail_land`)."""

from __future__ import annotations

import dataclasses
import json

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
        assert list(got["colour"]) == [colour] and lots == ([KEY[1]] if colour == "yellow" else [])


def _row(tlid, colour):
    return {
        "TLID": tlid, "design": "d", "colour": colour, "triage": "unknown", "if_signed": colour,
        "reasons": "", "if_signed_reasons": "", "flags": "", "fits": True,
    }


def test_a_lot_nobody_looked_at_is_held_and_a_red_one_is_left_alone():
    frame = pd.DataFrame([_row("A  -1", "green"), _row("A  -1", "red"), _row("A  -2", "green")])
    got, lots = shops.held(frame, {KEY: _one(LOT)}, RULES)
    assert lots == ["A  -1"] and list(got["colour"]) == ["yellow", "red", "green"]
    assert list(got["reasons"]) == [shops.RETAIL_LAND, "", ""]
    assert json.loads(got["flags"].iloc[0])[0]["code"] == shops.FLAG


@pytest.mark.parametrize(
    ("was", "now", "said"),
    [
        ("min_share: 0.5", "min_share: 0", "not a share"),
        ("unread: {answer: hold", "unread: {answer: clear", "nobody has looked at is held"),
        ("vacant: {answer: clear", "vacant: {answer: green", "hold or clear"),
        ("small: hold", "small: green", "need hold or clear"),
        ("small: hold", "smal: clear", "hold or clear"),  # a kind left with no answer
        ("kind: a, saw: x", "kind: b, saw: x", "no known kind"),
        ("kind: a, saw: x", "kind: unread, saw: x", "no known kind"),
        ("kind: a, saw: x", "kind: vacant", "without saying"),
    ],
)
def test_a_config_that_could_open_a_lot_by_mistake_is_refused(tmp_path, was, now, said):
    text = (
        "min_share: 0.5\nlayer: x\nasked: {small: hold}\nkinds:\n  unread: {answer: hold, words: w}\n  a: {answer: small, words: w}\n"
        "  vacant: {answer: clear, words: w}\nlooked:\n  - {county: c, tlid: T, kind: a, saw: x}\n"
    )
    path = tmp_path / "retail_land.yaml"
    path.write_text(text, encoding="utf-8")
    assert shops.load_rules(path).looked == {("c", "T"): ("a", "x")}
    path.write_text(text.replace(was, now), encoding="utf-8")
    with pytest.raises(ValueError, match=said):
        shops.load_rules(path)


def test_the_groups_steph_has_not_answered_are_held_and_switch_one_by_one(tmp_path):
    """One word clears small shops or car businesses; no big store, car park shops
    share or doubtful building goes with them (FOLLOWUPS 543)."""
    text, line = shops.CONFIG.read_text(encoding="utf-8"), "\nasked: {small_shop: hold, car_business: hold}\n"
    assert line in text

    def cleared(answer):
        path = tmp_path / "retail_land.yaml"
        path.write_text(text.replace(line, f"\nasked: {answer}\n"), encoding="utf-8")
        return {k for k, v in shops.load_rules(path).kinds.items() if v.answer == shops.CLEAR}

    today = {"vacant", "not_a_shop"}
    assert {k for k, v in shops.load_rules().kinds.items() if v.answer == shops.CLEAR} == today
    assert cleared("{small_shop: clear, car_business: hold}") == today | {"strip", "one_shop"}
    assert cleared("{small_shop: clear, car_business: clear}") == today | {"strip", "one_shop", "car_business"}
    kind = {t: k for (_, t), (k, _) in shops.load_rules().looked.items()}
    # A lone supermarket's car park, a lot of a 2.9 acre plaza, an animal clinic, a closed garage.
    assert [kind[t] for t in ("1N2E19DA  -11501", "1N2E32DD  -00500", "1S2E16CB  -04300", "1S2E16BB  -13800")] == [
        "big_store", "shared", "unclear", "unclear",
    ]
    assert kind["1N2E22BB  -04100"] == kind["1S2E01BB  -08200"] == "not_a_shop"  # a truck yard, an empty warehouse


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
