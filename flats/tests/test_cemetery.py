"""Cemeteries and graveyards (FOLLOWUPS 347): what the reading says of a lot
(:mod:`flats.geom.cemetery`), the layer it reads and the answer assign gives
(:mod:`flats.ingest.cemetery`)."""

from __future__ import annotations

import dataclasses
import json

import pandas as pd
import pytest
import shapely

from flats.geom import cemetery as cem
from flats.ingest import cemetery

pytestmark = pytest.mark.unit

RULES = dataclasses.replace(cem.load_rules(), looked={})
KEY = ("multnomah", "A  -1")
LOT = shapely.box(0, 0, 100, 100)


def _one(*outlines, points=(), record=None, rules=RULES, lot=LOT):
    layer = cem.Layer(
        outlines=[(g, "osm:way/1", "Old Hill") for g in outlines],
        points=[(shapely.Point(p), "usgs:1", "One Grave") for p in points],
        records={KEY: record} if record else {},
    )
    return cem.read([(KEY, lot)], layer, rules).get(KEY)


# --- the reading ----------------------------------------------------------------


def test_a_lot_half_under_graves_is_red_and_the_share_is_institutional_lands_own():
    from flats.geom.institutional import load_rules

    assert RULES.min_share == load_rules().min_share == 0.5
    got = _one(shapely.box(-50, 0, 50, 100))
    assert (got.answer, got.share, got.name) == (cem.RED, 0.5, "Old Hill")
    # Two outlines of the same ground are not counted twice.
    assert _one(shapely.box(0, 0, 30, 100), shapely.box(0, 0, 30, 100)).answer == cem.HOLD


def test_graves_on_less_of_the_lot_hold_it_and_a_tracing_drift_does_not():
    assert _one(shapely.box(-50, 0, 49, 100)).answer == cem.HOLD
    got = _one(shapely.box(-50, 0, 12, 100))
    assert got.answer == cem.HOLD and "12% of the lot, up to 12 ft wide" in got.said
    assert _one(shapely.box(-50, 0, RULES.drift_ft - 0.2, 100)) is None
    assert _one(shapely.box(-50, 0, RULES.drift_ft + 0.2, 100)).answer == cem.HOLD
    assert _one(shapely.box(200, 0, 300, 100)) is None


def test_the_widest_place_is_what_counts_as_drift():
    """A strip along the line with one plot reaching in is not a drift."""
    strip = shapely.union(shapely.box(-50, 0, 2, 100), shapely.box(-50, 40, 20, 60))
    assert _one(strip).answer == cem.HOLD


def test_the_tax_lot_record_says_red_with_no_outline_at_all():
    assert _one(record=(cem.IS_ONE, "CEMETERY LAND")).answer == cem.RED
    assert _one(record=(cem.MAY_BE, "the owner's name is a cemetery's")).answer == cem.HOLD
    # A lot the table holds no outline for is still read off its record.
    assert _one(record=(cem.IS_ONE, "CEMETERY LAND"), lot=None).answer == cem.RED


@pytest.mark.parametrize(
    "legal,klass,owners,kind",
    [
        ("CEMETERY LAND", "VACANT LAND", ["SOMEBODY"], cem.IS_ONE),
        (None, "CEMETERY/MAUSOLEUM", [], cem.IS_ONE),
        ("CEMETERY LAND", "FUNERAL HOME", [], cem.MAY_BE),
        ("LOT 4", "VACANT LAND", ["OLD HILL CEMETERY ASSN"], cem.MAY_BE),
        ("LOT 4", "VACANT LAND", [None, "HILL MEMORIAL GARDENS"], cem.MAY_BE),
        ("LOT 4 GRAVES ADDITION", "RESIDENTIAL", ["GRAVES A"], None),
        ("LOT 4", "RESIDENTIAL", ["MEMORIAL HOSPITAL"], None),
    ],
)
def test_what_a_tax_lot_record_says(legal, klass, owners, kind):
    got = cem.said_by_record(legal, klass, owners)
    assert (got and got[0]) == kind
    # An owner is never repeated.
    assert got is None or not any(o and o in got[1] for o in owners)


def test_a_lone_grave_holds_the_lots_near_it_and_a_label_holds_nothing():
    assert "on the lot" in _one(points=[(50, 50)]).said
    assert "49 ft from the lot" in _one(points=[(149, 50)]).said
    assert _one(points=[(151, 50)]) is None
    # The same point on a drawn cemetery is that cemetery's name on the map.
    assert _one(shapely.box(120, 0, 300, 100), points=[(110, 50)]) is None


def test_a_lot_a_person_looked_at():
    def looked(answer):
        return dataclasses.replace(RULES, looked={KEY: (answer, "a hedge")})

    wide = shapely.box(-50, 0, 12, 100)
    assert _one(wide, rules=looked(cem.CLEAR)) is None
    # The look clears a hold and never a RED; a hold stands whatever the layer says next.
    assert _one(LOT, rules=looked(cem.CLEAR)).answer == cem.RED
    assert _one(LOT, rules=looked(cem.HOLD)).answer == cem.HOLD
    assert _one(rules=looked(cem.HOLD)).said == "a hedge"


# --- the pull -------------------------------------------------------------------


def _geo(geom, **props):
    return {"type": "Feature", "geometry": shapely.geometry.mapping(geom), "properties": props}


def test_the_layer_keeps_burial_ground_only_and_never_an_owner():
    rows = cemetery.rows_of(
        [
            _geo(LOT, landuse="cemetery", osm="way/1", name="Old Hill"),
            _geo(LOT, amenity="grave_yard", osm="way/2"),
            _geo(shapely.Point(5, 5), cemetery="grave", osm="node/3"),
            _geo(LOT, amenity="crematorium", osm="way/4"),
            _geo(LOT, landuse="cemetery", osm="way/5") | {"geometry": None},
            _geo(shapely.LineString([(0, 0), (9, 9)]), landuse="cemetery", osm="way/6"),
        ],
        [_geo(LOT, UNITTYPE="Cemetery", SITENAME="Old Hill"), _geo(LOT, UNITTYPE="Park", SITENAME="Green")],
        [
            {"TLID": "A  -1 ", "COUNTY": "M", "OWNER1": "OLD HILL CEMETERY ASSN"},
            {"TLID": "A  -2", "COUNTY": "C", "OWNER1": "GRAVES A"},
        ],
        [("9", "One Grave", shapely.Point(1, 1))],
    )
    assert [(r["kind"], r["source"]) for r in rows] == [
        ("outline", "osm:way/1"), ("outline", "osm:way/2"), ("point", "osm:node/3"),
        ("outline", "orca:Cemetery"), ("record", cem.MAY_BE), ("point", "usgs:9"),
    ]
    record = rows[4]
    assert (record["county"], record["tlid"]) == ("multnomah", "A  -1")
    assert "OLD HILL" not in json.dumps({k: str(v) for k, v in record.items()})


def test_a_source_that_gave_nothing_writes_nothing(tmp_path):
    rows = cemetery.rows_of([_geo(LOT, landuse="cemetery", osm="way/1")], [], [], [])
    with pytest.raises(SystemExit, match="orca.*records.*usgs"):
        cemetery.write(rows, tmp_path / "out", orca_release="x", fetched_at="now")
    assert not (tmp_path / "out").exists()


def test_a_missing_layer_stops_the_run(tmp_path):
    with pytest.raises(SystemExit, match="no lot was checked for a cemetery"):
        cemetery.load(tmp_path)


# --- the committed layer --------------------------------------------------------


def test_the_committed_layer_says_where_it_came_from():
    where = cemetery.ROOT / cem.load_rules().layer
    meta = json.loads((where / cemetery.META).read_text(encoding="utf-8"))
    assert set(meta["sources"]) == set(cemetery.SOURCES)
    for name, source in meta["sources"].items():
        assert source["url"].startswith("https://") and source["licence"] and source["fetched_at"], name
        assert source["kept"] > 0, name
    frame = pd.read_parquet(where / cemetery.LAYER)
    said = set(frame[frame["kind"] == cemetery.RECORD]["words"])
    # Four phrases, so no owner's name can be among them.
    assert said <= {
        "CEMETERY LAND", "CEMETERY/MAUSOLEUM", "CEMETERY LAND, on a funeral home's lot", "the owner's name is a cemetery's",
    }


@pytest.mark.parametrize(
    "name",
    [
        "Lone Fir", "Rose City", "Lincoln Memorial", "Mountain View", "Willamette National", "River View", "Milwaukie Pioneer",
        "Columbia Pioneer", "Powell Grove", "Brainard", "Douglas", "Multnomah Park", "Gresham Pioneer", "Escobar", "White Birch",
        "Jones", "Crescent Grove", "Winona", "Middleton",
    ],
)
def test_a_cemetery_known_by_name_is_drawn(name):
    layer = cemetery.load()
    assert any(name.lower() in str(n or "").lower() for _, _, n in layer.outlines)


# --- the answer -----------------------------------------------------------------


def _reading(answer, said="graves are drawn on 12% of the lot"):
    return cem.Reading(answer, 0.12, "osm:way/1", said, "Old Hill")


def test_a_number_two_counties_share_is_red_only_when_both_lots_are():
    mult, clack = ("multnomah", "A  -1"), ("clackamas", "A  -1")
    counties = {"A  -1": ["multnomah", "clackamas"]}
    red, holds = cemetery.split({mult: _reading(cem.RED)}, counties)
    assert red == {} and set(holds) == {"A  -1"}
    red, holds = cemetery.split({mult: _reading(cem.RED)}, counties, taken=[clack])
    assert set(red) == {mult} and holds == {}
    assert red[mult] == {"category": "cemetery", "share": 0.12, "source": "osm:way/1", "name": "Old Hill"}


def _row(tlid, colour, **over):
    return {
        "TLID": tlid, "design": "d", "colour": colour, "triage": "unknown", "if_signed": colour,
        "reasons": "RULE_UNVERIFIED", "if_signed_reasons": "", "flags": "", "fits": True, **over,
    }


def test_a_held_lot_is_never_green_and_a_red_one_is_left_alone():
    frame = pd.DataFrame([_row("A  -1", "green"), _row("A  -1", "red"), _row("A  -2", "yellow"), _row("A  -3", "green")])
    got, lots = cemetery.held(frame, {"A  -1": _reading(cem.HOLD), "A  -2": _reading(cem.HOLD)})
    assert lots == ["A  -1", "A  -2"]
    assert list(got["colour"]) == ["yellow", "red", "yellow", "green"]
    assert list(got["if_signed"]) == ["unknown", "red", "yellow", "green"]
    assert list(got["reasons"]) == [
        "RULE_UNVERIFIED,CEMETERY_ON_LOT", "RULE_UNVERIFIED", "RULE_UNVERIFIED,CEMETERY_ON_LOT", "RULE_UNVERIFIED",
    ]
    flag = json.loads(got["flags"].iloc[0])[0]
    assert flag["code"] == "CEMETERY-ON-LOT" and "(Old Hill)" in json.dumps(flag)
    assert bool(got["fits"].all()) and list(frame["colour"])[0] == "green"
