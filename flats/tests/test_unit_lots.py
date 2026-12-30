"""The street line each new lot needs, where a plan works only as four townhouses
(FOLLOWUPS 615; :mod:`flats.ingest.unit_lots`)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
import yaml

from flats.ingest import finished_forms, window_check
from flats.ingest import unit_lots as u

pytestmark = pytest.mark.unit

RULES = u.load_rules()
DOCS = Path(u.CONFIG).parents[1] / "provenance" / "docs"
PDX = "or/multnomah/portland"
# A 100 x 120 lot, anticlockwise from the south west.
SOUTH, EAST, NORTH, WEST = [0, 0, 100, 0], [100, 0, 100, 120], [100, 120, 0, 120], [0, 120, 0, 0]


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


ALONG = _box(10, 10, 90, 35)  # 80 ft along the south street
END_ON = _box(65, 10, 90, 90)  # one end to it, the parking to the west
COURT = _box(10, 20, 60, 90)


def _lot(*streets, kind="street"):
    edges = [[*e, "F" if e in streets else "S"] for e in (SOUTH, EAST, NORTH, WEST)]
    return {"edges_json": json.dumps(edges), "street_kind_json": json.dumps([kind if e[4] == "F" else None for e in edges])}


def _row(zone="CM2", apartment="yellow", kept="townhomes", layer=PDX, colour="green", forms=True, **drawing):
    record = {
        "works_as": "both" if apartment == "green" else "townhomes", "kept": kept,
        "apartment": {"colour": apartment, "binds": [], "flags": []}, "townhomes": {"colour": "green"},
    }
    return {
        "TLID": "A  -1", "design": "pod80x25@3", "layer_id": layer, "jurisdiction": layer, "zone": zone, "colour": colour,
        "triage": "unknown", "if_signed": colour, "reasons": "", "if_signed_reasons": "", "flags": "[]",
        "forms": json.dumps(record) if forms else None,
        "drawing": json.dumps({"fits": True, "building": ALONG, "court": None, "lane": None, **drawing}),
    }


def _homes(lot, **drawing):
    return u.homes_with_line(_row(**drawing), lot, RULES, 10.0)


def _run(lot, **row):
    frame, said = u.run(pd.DataFrame([_row(**row)]), {"A  -1": lot} if lot else {}, RULES)
    return frame.iloc[0], said


# --- the file ----------------------------------------------------------------------


def _at(cite):
    path, _, at = cite.partition("#L")
    first, _, last = at.partition("-L")
    lines = (DOCS / path).read_text(encoding="utf-8").splitlines()
    return re.sub(r"\s", "", " ".join(lines[int(first) - 1:int(last or first)]))


def test_every_figure_is_printed_at_the_line_it_cites():
    raw = yaml.safe_load(u.CONFIG.read_text(encoding="utf-8"))
    for row in raw["asked"]:
        assert re.sub(r"\s", "", row["quote"]) in _at(row["cite"]), row["zones"]
        assert f"{row['front_lot_line_ft']:g}" in _at(row["cite"])
        assert "landdivisions" in _at(row["applies"])
    assert re.sub(r"\s", "", raw["own_route"]["quote"]) in _at(raw["own_route"]["cite"])
    assert "exemptfromtheregulationsofchapters33.605through33.635" in _at(raw["own_route"]["exempt"])


def test_every_zone_of_the_city_that_takes_the_pod_is_named():
    zones = yaml.safe_load((u.CONFIG.parent / "jurisdictions/or/multnomah/portland.yaml").read_text(encoding="utf-8"))["zones"]
    named = RULES.asked.keys() | RULES.own_route
    assert named <= zones.keys()
    # The rest allow no four homes: rural, open space and the industrial zones.
    assert zones.keys() - named == {"RF", "OS", "EG1", "EG2", "IG1", "IG2", "IH"}


# --- the drawing -------------------------------------------------------------------


def test_a_row_along_the_street_gives_each_home_its_line():
    assert _homes(_lot(SOUTH)) == (4, "")


def test_a_row_end_on_to_its_only_street_gives_one_home_a_line():
    assert _homes(_lot(SOUTH), building=END_ON, court=COURT) == (1, "")


def test_a_second_street_along_the_row_gives_them_all_one():
    assert _homes(_lot(SOUTH, EAST), building=END_ON, court=COURT) == (4, "")


def test_the_parking_between_the_homes_and_the_street_shuts_them_off():
    assert _homes(_lot(SOUTH, WEST), building=END_ON, court=COURT) == (1, "")
    # A lane across the front of two homes and 11 ft of the third leaves it 9 ft.
    assert _homes(_lot(SOUTH), lane=_box(0, 2, 61, 8)) == (1, "")
    assert _homes(_lot(SOUTH), lane=_box(0, 2, 59, 8)) == (2, "")


def test_ten_feet_is_enough_and_less_is_not():
    short = [[0, 0, 20.5, 0, "F"], [20.5, 0, 100, 0, "S"], [*EAST, "S"], [*NORTH, "S"], [*WEST, "S"]]
    for x, homes in ((20.5, 1), (19.5, 0)):
        short[0][2] = short[1][0] = x
        assert _homes({"edges_json": json.dumps(short), "street_kind_json": None}) == (homes, "")


def test_two_streets_round_a_corner_do_not_add_up():
    # The third home looks at a corner: 9 ft of each street, a right angle between them.
    edges = [[50, -20, 59, -11, "S"], [59, -11, 68, -20, "S"], [68, -20, 100, -20, "S"], [100, -20, 100, 120, "S"],
             [100, 120, 0, 120, "S"], [0, 120, 0, -20, "S"], [0, -20, 50, -20, "S"]]
    edges[0][4] = edges[1][4] = "F"
    lot = {"edges_json": json.dumps(edges), "street_kind_json": None}
    assert _homes(lot, building=_box(10, 10, 90, 35)) == (0, "")


def test_a_bent_street_is_one_line():
    edges = [[0, 0, 60, 0, "F"], [60, 0, 100, 10, "F"], [100, 10, 100, 120, "S"], [*NORTH, "S"], [*WEST, "S"]]
    assert _homes({"edges_json": json.dumps(edges), "street_kind_json": None}, building=_box(10, 20, 90, 45)) == (4, "")


@pytest.mark.parametrize("kind,homes", [("street", 4), ("path", 4), ("drive", 0), ("freeway", 0), ("rail", 0)])
def test_only_what_the_city_calls_a_street_counts(kind, homes):
    assert _homes(_lot(SOUTH, kind=kind)) == (homes, "")


# --- the row -----------------------------------------------------------------------


def test_a_townhouse_only_green_without_the_lines_is_held():
    row, said = _run(_lot(SOUTH), building=END_ON, court=COURT)
    assert row["colour"] == "yellow" and row["reasons"] == u.NO_LINE
    [flag] = json.loads(row["flags"])
    assert flag["code"] == u.FLAG and "only 1 of the four homes" in flag["source"] and "PCC 33.613.100" in flag["source"]
    assert said[u.NO_LINE] == ["A  -1"] and not said[u.UNREAD]


def test_one_with_the_lines_stays_green():
    row, said = _run(_lot(SOUTH))
    assert row["colour"] == "green" and row["flags"] == "[]" and said["passed"] == ["A  -1"]


@pytest.mark.parametrize("lot,row,why", [
    (None, {}, "not to hand"),
    ({"edges_json": None, "street_kind_json": None}, {}, "not to hand"),
    (_lot(SOUTH), {"building": None}, "no building is drawn"),
    (_lot(SOUTH), {"zone": "EG1"}, "nobody has read"),
])
def test_what_cannot_be_measured_is_held(lot, row, why):
    got, said = _run(lot, **row)
    assert got["colour"] == "yellow" and got["reasons"] == u.UNREAD and said[u.UNREAD] == ["A  -1"]
    assert why in json.loads(got["flags"])[0]["source"]


def test_both_readings_of_the_lots_lines_must_pass():
    lot = {**_lot(SOUTH, EAST), window_check.AGAIN: _lot(SOUTH)}
    row, _ = _run(lot, building=END_ON, court=COURT)
    assert row["reasons"] == u.NO_LINE


@pytest.mark.parametrize("row", [
    {"zone": "R5"}, {"zone": "RM2"}, {"zone": "RX"}, {"layer": "or/multnomah/gresham"}, {"forms": False}, {"colour": "red"},
])
def test_a_plan_with_another_way_is_not_asked(row):
    frame = pd.DataFrame([_row(**row, building=END_ON, court=COURT)])
    assert not u.lots(frame, RULES)
    got, _ = u.run(frame, {}, RULES)
    assert got.equals(frame)


@pytest.mark.parametrize("kept", ["apartment", "townhomes"])
@pytest.mark.parametrize("lot,words", [(_lot(SOUTH), "only 1 of the 4 homes"), (None, "was not measured")])
def test_an_apartment_building_keeps_its_colour_and_drops_the_other_word(kept, lot, words):
    row, said = _run(lot, apartment="green", kept=kept, building=END_ON, court=COURT)
    assert row["colour"] == "green" and row["flags"] == "[]" and said["not_as_townhomes"] == ["A  -1"]
    forms = json.loads(row["forms"])
    assert forms["works_as"] == "apartment" and words in forms["townhomes"]["reason"]
    # And again where the loader stores it.
    stored = finished_forms.finished(forms, "green", [], [])
    assert stored["works_as"] == "apartment" and stored["townhomes"] == forms["townhomes"]


def test_a_file_that_names_a_zone_twice_is_refused(tmp_path):
    raw = yaml.safe_load(u.CONFIG.read_text(encoding="utf-8"))
    raw["own_route"]["zones"].append("CM2")
    path = tmp_path / "unit_lots.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="has its own route"):
        u.load_rules(path)
