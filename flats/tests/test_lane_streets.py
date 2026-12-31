"""A private lane two or more homes use, as a street for the yards, the front line and the
drive (FOLLOWUPS 644; :mod:`flats.ingest.lane_streets`)."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.geom.edges import EdgeClass
from flats.ingest import lane_mouths, missed_streets, side_lanes
from flats.ingest import lane_streets as ls
from flats.ingest import quadfit as qf
from flats.ingest import strip_lines as sl
from flats.ingest.quadfit import lot_from_row
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.tests.test_each_reading_302 import green  # noqa: F401 -- the fixture
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_strip_lines import _as

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
OREGON_CITY, CLACKAMAS, PORTLAND = "or/clackamas/oregon-city", "or/clackamas/_unincorporated", "or/multnomah/portland"


@pytest.fixture(scope="module")
def s4():
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        spec = importlib.util.spec_from_file_location("quadfit_s4_edges_644", ROOT / "Lot Analysis" / "quadfit" / "s4_edges.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


# --- which lane, and where ------------------------------------------------------------


def test_every_place_is_named_with_the_words_of_its_own_code():
    doc = yaml.safe_load(ls.PLACES.read_text(encoding="utf-8"))
    for layer, r in doc["places"].items():
        if "cite" not in r:
            continue
        path, first, last = re.fullmatch(r"(.+)#L(\d+)(?:-L(\d+))?", r["cite"]).groups()
        assert path.startswith(f"flats/provenance/docs/{layer}/"), layer
        lines = (ROOT / path).read_text(encoding="utf-8").split("\n")[int(first) - 1:int(last or first)]
        assert " ".join(r["quote"].split()) in " ".join(" ".join(lines).split()), layer
    assert {OREGON_CITY, "or/clackamas/west-linn", "or/washington/durham", "or/clackamas/gladstone"} <= set(ls.listed())
    assert all(lane.from_lots >= 2 for lane in ls.listed().values())


def test_a_place_with_its_own_words_missing_or_a_lane_to_one_home_is_refused(tmp_path):
    for bad in ({"from_lots": 1, "ground": "any", "cite": "a#L1", "quote": "b"}, {"from_lots": 2, "ground": "any"}, {"window": True}):
        path = tmp_path / f"{len(list(tmp_path.iterdir()))}.yaml"
        path.write_text(yaml.safe_dump({"places": {"or/x/y": bad}, "left_out": {}, "counted": []}), encoding="utf-8")
        with pytest.raises(ValueError, match="or/x/y"):
            ls._places(path)


#: The lots read on the aerial photo 2026-12-30 (rel42.reading/lanes-oc-644.csv, lanes-644-b.csv).
FAULTS = {
    "32E06BB03001": "160 Barker Rd", "32E07AB04500": "12210 Meadowlawn Dr", "22E21CC01000": "15921 Hunter Ave",
    "31E12DB09700": "11612 Hazelnut", "32E07BB00400": "19231 Central Point Rd", "32E07BB03300": "19165 Central Point Rd",
    "32E07AC11400": "19140 Pease Rd", "32E07DA13800": "19439 Meyers Rd", "32E06DC01201": "18951 Pease Rd",
    "32E07A 00217": "18898 Central Point Rd",
}


@pytest.mark.parametrize("tlid", FAULTS)
def test_the_oregon_city_lots_that_were_wrong_carry_the_lane_as_a_street(tlid):
    assert ls.streets(tlid, OREGON_CITY), FAULTS[tlid]
    columns = ls.load()[tlid]["columns"]
    assert set(columns["edges_json"].values()) >= {"F"} and ls.KIND in columns["street_kind_json"].values()


@pytest.mark.parametrize(("tlid", "layer", "why"), [
    ("22E28BB01002", OREGON_CITY, "16025 Hunter Ave: two strips to empty land"),
    ("31E01AD01800", OREGON_CITY, "140 Barker Rd: a drive to one home"),
    ("32E06CD00700", OREGON_CITY, "18925 Central Point Rd: a drive to one home"),
    ("32E08AB02700", OREGON_CITY, "13596 Gaffney Ln: the strips are fenced trees"),
    ("1S2E15DA  -00300", PORTLAND, "the condominium's own drive"),
    ("1S1E19BA  -14200", PORTLAND, "serves 5727 SW Nevada Ct alone"),
    ("1S1E01BD  -25600", PORTLAND, "its own aisle and one neighbour's"),
    ("1S113BA07600", "or/washington/_unincorporated", "the church's own car park"),
    ("1S201BC08400", "or/washington/_unincorporated", "one house's forecourt"),
    ("22E19AD07100", "or/clackamas/gladstone", "the fenced car yard of the one business behind"),
    ("1S114AB02801", "or/washington/tigard", "the aisle of the one business to the south"),
    ("22E20DB13201", "or/clackamas/oregon-city", "the parking rows of the one centre next door"),
])
def test_a_drive_to_one_home_and_a_condominiums_are_no_street(tlid, layer, why):
    assert ls.streets(tlid, layer) == [] and tlid not in ls.load(), why


def test_a_count_read_on_a_photo_goes_before_the_maps_for_that_lot_alone():
    [jamieson] = [x for x in side_lanes.load()["1S114DD00101"] if x["osm"] == "703950999"]
    assert jamieson["lots"] == 2  # The map had 3.
    raw = {r["tlid"]: r["lanes"] for r in map(json.loads, side_lanes.PATH.read_text(encoding="utf-8").splitlines())}
    for (tlid, osm), lots in side_lanes.counted().items():
        if osm.startswith(side_lanes.STRIP) and lots == 1 and osm not in {x["osm"] for x in raw.get(tlid, ())}:
            continue  # A strip the shape rule leaves out by itself now (663): the reading holds if a new map brings it back.
        assert osm in {x["osm"] for x in raw[tlid]}, (tlid, osm)
        assert {x["lots"] for x in side_lanes.load()[tlid] if x["osm"] == osm} == {lots}
    m = lane_mouths.Mouth(at=(0, 0), to=(0, 40), osm="1511175142", name="", kind=side_lanes.LANE, lots=2, of=("A", "B"), over="", on="lot")
    assert not lane_mouths.counts(m, "1S1E19BA  -14200", PORTLAND) and lane_mouths.counts(m, "1S1E19BA  -14300", PORTLAND)


def test_unincorporated_clackamas_moves_no_yard():
    beside = [t for t in side_lanes.load() if ls.streets(t, CLACKAMAS)]
    assert beside and not ls.moves_yards(CLACKAMAS) and ls.add(beside[0], CLACKAMAS, [[0, 0, 100, 0, "S"]]) == []
    assert not ls.moves_yards("or/multnomah/gresham") and not ls.moves_yards(None)


# --- the lot's second row ---------------------------------------------------------------

TLID = "32E06BB03001"
#: 160 Barker Rd's lane, and the lot's lines about it.
LANE = side_lanes.load()[TLID][0]["lines"][0]
X, Y, X2, Y2 = LANE
EDGES = [[X, Y, X2, Y2, "S"], [X2, Y2, X2, Y2 + 70, "F"], [X2, Y2 + 70, X, Y + 70, "S"], [X, Y + 70, X, Y, "R"]]
RAW = json.dumps(EDGES)


def _frame(tlid=TLID, place="oregon_city", edges=RAW, kinds=(None, "street", None, None)):
    return pd.DataFrame({
        "TLID": [tlid, "1N1E99ZZ  -00100"], "jurisdiction": [place, "oregon_city"], "edges_json": [edges, RAW],
        "street_kind_json": [json.dumps(list(kinds))] * 2, "frontage_ft": [70.0, 70.0],
    })


def _held(was=RAW):
    columns = {"edges_json": {"0": "F", "2": "R"}, "street_kind_json": {"0": "lane"}, "frontage_ft": 205.0}
    return {TLID: {"tlid": TLID, "was": sl.lines_key(was), "columns": columns}}


def test_the_lot_carries_a_row_with_the_lane_a_street_and_its_own_as_it_was():
    frame, laned = ls.both(_frame(), _held())
    assert laned == 1 and len(frame) == 3 and ls.UNREAD not in frame.columns
    rows = ls.fold(frame.to_dict("records"), laned)
    assert len(rows) == 2 and rows[0]["edges_json"] == RAW and rows[0]["frontage_ft"] == 70.0 and ls.LANED not in rows[1]
    lane = rows[0][ls.LANED]
    assert "".join(e[4] for e in json.loads(lane["edges_json"])) == "FFRR" and lane["frontage_ft"] == 205.0
    assert json.loads(lane["street_kind_json"]) == ["lane", "street", None, None]
    assert [e[:4] for e in json.loads(lane["edges_json"])] == [e[:4] for e in EDGES]
    assert ls.unfold(rows) == 1 and len(rows) == 3 and ls.LANED not in rows[0]


@pytest.mark.parametrize("readings", [{}, _held(was=json.dumps(EDGES[::-1]))])
def test_a_lot_beside_a_lane_with_no_reading_of_its_lines_is_marked(readings):
    frame, laned = ls.both(_frame(), readings)
    assert laned == 0 and frame[ls.UNREAD].tolist() == ["yes", None]


def test_a_lot_whose_lines_already_hold_the_lane_and_one_no_place_counts_are_left_alone():
    known = json.dumps([[*EDGES[0][:4], "F"], *EDGES[1:]])
    for frame in (_frame(edges=known), _frame(place="gresham"), _frame(place="clackamas_unincorporated"), _frame(tlid="31E01AD01800")):
        got, laned = ls.both(frame, {})
        assert laned == 0 and ls.UNREAD not in got.columns


def test_only_what_changes_is_held_and_reads_back_whole():
    new = json.dumps([[*EDGES[0][:4], "F"], EDGES[1], [*EDGES[2][:4], "R"], EDGES[3]])
    held = ls._changes("edges_json", new, RAW)
    assert held == {"0": "F", "2": "R"} and json.loads(ls._whole("edges_json", held, RAW)) == json.loads(new)
    assert ls._changes("street_kind_json", '["lane",null]', "[null,null]") == {"0": "lane"}
    assert ls._changes("street_kind_json", '["lane"]', None) == '["lane"]' and ls._changes("tier", "B", "A") == "B"


def test_the_file_is_built_of_the_lots_the_lane_turns_a_line_of():
    old = _frame()
    new = old[:1].assign(edges_json=[json.dumps([[*EDGES[0][:4], "F"], *EDGES[1:]])], frontage_ft=[205.0])
    [ask] = ls.to_read(old.to_dict("records"))
    assert ask == {"tlid": TLID, "was": sl.lines_key(RAW), "add": [0]}
    assert ls.build(old, new) == [
        {"tlid": TLID, "was": sl.lines_key(RAW), "columns": {"frontage_ft": 205.0, "edges_json": {"0": "F"}}}]
    assert ls.build(old, old[:1]) == []


# --- the lot table's own reading of it ------------------------------------------------------


def test_a_lane_along_a_side_makes_a_corner_lot_and_moves_the_rear_line(s4):
    r = {"tier": "A", "tier_why": "", "lines_by": "", "edges": EDGES, "front_bearings": [90.0], "frontage_ft": 70.0}
    got = s4.with_streets(r, {0})
    assert "".join(e[4] for e in got["edges"]) == "FFRR" and got["tier"] == "B" and got["frontage_ft"] > 200
    assert s4.with_streets(r, set()) is r and s4.with_streets(r, {1}) is r
    # A lot with no street of its own is not given one: a lane is no way in.
    shut = {**r, "edges": [[*e[:4], "S"] for e in EDGES]}
    assert s4.with_streets(shut, {0}) is shut
    # An alley's line stays an alley's.
    alley = {**r, "edges": [*EDGES[:3], [*EDGES[3][:4], "A"]]}
    assert s4.with_streets(alley, {0, 3})["edges"][3][4] == "A"


# --- the screen ------------------------------------------------------------------------------


def test_no_car_comes_in_off_the_lane_and_no_door_is_met_by_it():
    lot = row()
    edges = json.loads(lot["edges_json"])
    side = next(i for i, e in enumerate(edges) if e[4] == "S")
    letters = json.dumps([[*e[:4], "F"] if i == side else e for i, e in enumerate(edges)])
    kinds = ["street" if e[4] == "F" else None for e in edges]
    kinds[side] = "lane"
    laned = {**lot, "edges_json": letters, "street_kind_json": json.dumps(kinds)}
    line = lot_from_row(laned).edges.edges[side]
    assert line.cls is EdgeClass.front and line.foot and not line.public_road
    assert json.loads(qf._car_lines(laned))[side][4] == "S"
    assert not qf._only_drives(laned)


def test_the_lot_gives_up_no_strip_for_a_road_along_the_lane():
    """The codes widen public streets (:mod:`flats.geom.dedication`). The lane's line was read as
    an unmeasured street's, the deepest strip off 303 ft of 4640 SW 191st (1S213AC00700), and 22
    of 23 lots a reader had passed with the lane counted had no place left for the building."""
    from flats.encode.load import load_trusted

    lot = row(jurisdiction="washington_unincorporated", zone="R-5")
    edges = json.loads(lot["edges_json"])
    side = next(i for i, e in enumerate(edges) if e[4] == "S")
    letters = json.dumps([[*e[:4], "F"] if i == side else e for i, e in enumerate(edges)])
    kinds = ["street" if e[4] == "F" else None for e in edges]
    res = load_trusted(strict=False).rules.resolve("or/washington/_unincorporated", "R-5")

    def strip(kind):
        kinds[side] = kind
        laned = lot_from_row({**lot, "edges_json": letters, "street_kind_json": json.dumps(kinds)})
        return qf.dedicated(laned.edges, res, "R-5").edges[side].dedication_ft

    assert strip("lane") == 0.0 < strip("street")


@pytest.mark.parametrize(("plain", "laned", "want"), [
    ("green", "green", "green"), ("green", "yellow", "yellow"), ("green", "red", "yellow"),
    # An answer that is not GREEN without the lane is what it was: no GREEN comes of a lane.
    ("yellow", "green", "yellow"), ("yellow", "red", "yellow"), ("red", "green", "red"), ("red", "yellow", "red"),
])
def test_green_needs_both_and_a_lane_alone_is_never_red(green, plain, laned, want):  # noqa: F811
    flats = dataclasses.replace(green, envelope=dataclasses.replace(green.envelope, source="flats"))
    a, b = _as(flats, laned), _as(flats, plain)
    out = qf._lane_worse(a, b)
    assert out.signed.colour is Colour(want) and out.screening.colour is Colour(want)
    if plain != "green":
        assert out is b
    elif want == "yellow":
        assert any(f.code == missed_streets.MISSED_FLAG and ls.DOUBT in f.source for f in out.signed.flags)


def test_a_fit_on_an_envelope_cut_without_the_lane_is_no_green(green):  # noqa: F811
    old = dataclasses.replace(green, envelope=dataclasses.replace(green.envelope, source="quadfit"))
    assert qf._lane_worse(old, green).signed.colour is Colour.yellow


def test_a_lot_nobody_screened_with_its_lane_is_not_green(green):  # noqa: F811
    held = qf._lane_unread(green)
    assert held.signed.colour is Colour.yellow and held.screening.colour is not Colour.green
    for colour in (Colour.yellow, Colour.red):
        assert qf._lane_unread(_as(green, colour)).signed.colour is colour


@pytest.mark.parametrize(("rowed", "answers", "want", "asked"), [
    ({ls.LANED: {"n": 2}}, ("green", "yellow"), "yellow", 2),
    ({ls.LANED: {"n": 2}}, ("yellow", "green"), "yellow", 1),
    ({ls.UNREAD: "yes"}, ("green",), "yellow", 1),
    ({}, ("green",), "green", 1),
])
def test_only_a_green_lot_is_screened_again_with_its_lane(green, monkeypatch, rowed, answers, want, asked):  # noqa: F811
    flats = dataclasses.replace(green, envelope=dataclasses.replace(green.envelope, source="flats"))
    seen, written = [], {k: v for k, v in qf.row_for(flats).items() if k in ("drawing", "fit_orientation", "front_deg")}

    def answer(r, windows, lines):
        seen.append(r)
        s = _as(flats, answers[len(seen) - 1])
        return [(s, {**written, "colour": s.signed.colour.value}, lambda screened, design: screened)]

    monkeypatch.setattr(qf, "_row_answers", answer)
    monkeypatch.setattr(qf, "row_for", lambda s: {"colour": s.signed.colour})
    monkeypatch.setattr(qf, "hose_said", lambda s: s)
    monkeypatch.setattr(qf.window_spot, "reader", lambda terrain: None)
    monkeypatch.setattr(qf.window_spot, "lines_of", lambda r: {})
    monkeypatch.setattr(qf, "other_form_finished", lambda s, written, again: written)
    monkeypatch.setattr(qf, "_WORKER", {})
    [got] = qf._work_chunk([{"n": 1, **rowed}])
    assert Colour(got["colour"]) is Colour(want) and len(seen) == asked
    if asked == 2:
        # The plan found without the lane is offered the row with it.
        assert json.loads(seen[1][qf.known_plan.KEY])[flats.design.key]["either_way"]


@pytest.mark.parametrize(("mark", "laned", "want", "asked"), [
    (ls.LANED, "red", "yellow", 2), (ls.LANED, "yellow", "yellow", 2), (ls.LANED, "green", "green", 2),
    (ls.UNREAD, None, "yellow", 1),
])
def test_a_plan_the_last_look_at_a_red_lot_finds_meets_the_lane_too(green, monkeypatch, mark, laned, want, asked):  # noqa: F811
    """:mod:`flats.ingest.red_reread` (FOLLOWUPS 641) can make a RED lot GREEN on its side yard.
    That comes before the lane is asked, so the GREEN owes the second screen like any other."""
    lots = json.loads((Path(__file__).parent / "fixtures" / "red_reread_lots.json").read_text(encoding="utf-8"))["lots"]
    lot = {k: bytes.fromhex(v["hex"]) if isinstance(v, dict) else v for k, v in lots["21E34DC02300"].items()}
    flats = dataclasses.replace(green, envelope=dataclasses.replace(green.envelope, source="flats"))
    seen = []

    def checked(s, *_a, **_k):
        seen.append(s.signed.colour)
        return flats if len(seen) == 1 else _as(flats, laned)

    monkeypatch.setattr(qf.red_reread, "checked", checked)
    monkeypatch.setattr(qf.window_spot, "checked", lambda s, *_a, **_k: s)
    monkeypatch.setattr(qf, "other_form_finished", lambda s, written, again: written)
    monkeypatch.setattr(qf, "_WORKER", {
        "rules": load_trusted(strict=False).rules, "corridors": (), "designs": load_catalog().active(),
        "policy": slack.load_policy(), "relief": relief.load_policy(), "step_deg": 1.0,
    })
    [got] = qf._work_chunk([{**lot, mark: dict(lot) if mark == ls.LANED else "yes"}])
    assert seen[0] is Colour.red and len(seen) == asked and got["colour"] == want
    assert (missed_streets.MISSED_FLAG in str(got["flags"])) is (want == "yellow")


def test_every_reading_on_file_is_a_lot_beside_a_lane_and_adds_street():
    side = side_lanes.load()
    held = ls.load()
    assert len(held) > 5_000
    for tlid, got in held.items():
        assert tlid in side and re.fullmatch(r"[0-9a-f]+", got["was"])
        letters = got["columns"]["edges_json"]
        assert "F" in letters.values() and set(letters.values()) <= {"F", "R", "S"}
