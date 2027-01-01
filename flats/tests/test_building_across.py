"""A building over the line to the lot next door: held until read; one home on two lots is a note (FOLLOWUPS 632, 669)."""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml
from shapely.geometry import box

from flats.ingest import building_across as across
from flats.ingest import reader_holds, reader_notes
from scripts import flats_building_across as finder

pytestmark = pytest.mark.unit


def _frame(*lots: tuple[str, str]) -> pd.DataFrame:
    base = {"design": "d", "flags": "[]", "reasons": "RULE_UNVERIFIED", "if_signed": "green", "if_signed_reasons": "", "triage": "green"}
    return pd.DataFrame([{"TLID": t, "colour": c} | base for t, c in lots])


def _codes(frame: pd.DataFrame, i: int) -> list[str]:
    return [f["code"] for f in json.loads(frame.at[i, "flags"])]


def test_an_unread_pair_holds_a_green_and_one_home_on_two_lots_is_only_a_note() -> None:
    pairs = [
        across.Pair("A", "B", 4, across.LOOK), across.Pair("C", "D", 8, across.ONE_HOME),
        across.Pair("E", "F", 8, across.CLEAR), across.Pair("G", "H", 8, across.HELD), across.Pair("R", "S", 8, across.LOOK),
    ]
    frame = _frame(("A", "green"), ("C", "green"), ("E", "green"), ("G", "green"), ("R", "red"), ("D", "green"))
    got, held, noted = across.run(frame, pairs)
    assert (held, noted) == (["A"], ["C"])
    assert list(got["colour"]) == ["yellow", "green", "green", "green", "red", "green"]
    assert across.UNREAD in got.at[0, "reasons"] and _codes(got, 0) == [across.UNREAD_FLAG]
    assert _codes(got, 1) == [across.TWO_LOTS_FLAG] and "(D)" in got.at[1, "flags"]
    assert "appear to have one owner" in got.at[0, "flags"]
    two, _, _ = across.run(frame, [across.Pair("A", "B", 4, across.LOOK, note=across.TWO_OWNERS)])
    assert "appear to have two owners" in two.at[0, "flags"] and two.at[0, "colour"] == "yellow"
    assert got.at[1, "reasons"] == "RULE_UNVERIFIED" and [_codes(got, i) for i in (2, 3, 4, 5)] == [[]] * 4


def _listed() -> dict[str, str]:
    """Each lot of across_holds.csv and its group."""
    said = yaml.safe_load(reader_holds.CONFIG.read_text(encoding="utf-8"))["lists"]["across_holds.csv"]
    with reader_holds.CONFIG.with_name("across_holds.csv").open(encoding="utf-8", newline="") as src:
        rows = {r["tlid"]: r["group"] for r in csv.DictReader(line for line in src if not line.startswith("#"))}
    assert set(rows.values()) <= set(said["groups"])
    return rows


def test_every_pair_in_the_file_was_read_and_a_held_one_is_held_by_name() -> None:
    pairs, names = across.load(), set(reader_holds.load())
    # A group of the list may be lifted as one; its lots still stand in the list.
    names |= set(_listed())
    assert not [p for p in pairs if p.status == across.LOOK]
    over = {p.tlid for p in pairs if p.status == across.HELD}
    assert over <= names and set(_listed()) <= over
    home = across.one_home(pairs)
    # The side lot of 4775 SE Stark St, and the house's own lot.
    assert home["1N2E31CD  -15000"] == ("1N2E31CD  -15100",) and home["1N2E31CD  -15100"] == ("1N2E31CD  -15000",)
    # A lot under one home may be held for the building of a third lot, or for the track to the lot
    # behind it (9901 SE Boise St), or a care home on it (1600 NE 156th Ave), never for the home.
    assert set(home) & set(reader_holds.load()) <= set(_listed()) | {"1S2E09DD  -08200", "1N2E25DC  -03501"}


def test_the_neighbours_garage_over_the_line_holds_and_the_lots_own_is_a_note() -> None:
    """1343 SE 115th Ave (the neighbour's, 12 ft over) and 9805 SE Steele St (its own, about 5 ft over), FOLLOWUPS 669."""
    holds, notes = reader_holds.load(), reader_notes.load()
    theirs, own = "1S2E03AC  -06300", "1S2E16AD  -02300"
    assert _listed()[theirs] == "across" and "FOLLOWUPS 669" in holds[theirs] and "another owner" in holds[theirs]
    assert own not in _listed() and "survey before buying" in notes[own]
    # Its own 5 ft or more over, or one whose owner the photos leave in doubt, still holds.
    assert {"1S110DD04500", "1S2E01BD  -03600", "1S2E04DD  -06600"} <= set(_listed())


def test_a_lot_noted_for_its_own_building_is_cleared_and_never_held() -> None:
    noted = {t for t, words in reader_notes.load().items() if words.endswith("(FOLLOWUPS 669)")}
    status = {t: {p.status for p in across.load() if p.tlid == t} for t in noted}
    assert noted and not noted & set(_listed()) and all(s == {across.CLEAR} for s in status.values())


def test_a_pair_twice_or_with_a_status_nobody_knows_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "pairs.csv"
    for rows in ("A,B,3,maybe,,\n", "A,B,3,look,,\nA,B,4,clear,,\n", "A,A,3,look,,\n"):
        path.write_text(",".join(across.FIELDS) + "\n" + rows, encoding="utf-8")
        with pytest.raises(ValueError, match="pairs.csv"):
            across.load(path)


def test_a_wall_two_feet_over_is_a_crossing_and_a_map_that_disagrees_by_one_is_not() -> None:
    lots = {"A": box(0, 0, 50, 100), "B": box(50, 0, 100, 100), "FAR": box(150, 0, 200, 100)}
    green = {"A": lots["A"]}
    def asked(b: Any, green: dict[str, Any] = green, same: bool | None = True) -> dict[tuple[str, str], float]:
        return {k: d for k, c in finder.crossings(green, lots, [(b, True)]).items() if (d := c.asked(same))}

    assert asked(box(20, 20, 54, 60)) == asked(box(20, 20, 54, 60), same=None) == {("A", "B"): 4.0}
    # 40 sq ft still stand 2 ft inside: enough for one owner, and short of 3 ft for two.
    assert asked(box(20, 20, 52.5, 120)) == {} and asked(box(20, 0, 52.9, 99)) == {("A", "B"): 2.0}
    assert asked(box(20, 0, 52.9, 99), same=False) == {}
    assert asked(box(20, 20, 51, 60)) == {} and asked(box(20, 20, 54, 60), {"FAR": lots["FAR"]}) == {}


def test_between_two_owners_a_small_garage_counts_and_a_shed_does_not() -> None:
    lots = {"1S2E04DD  -1": box(0, 0, 50, 100), "1S2E04DD  -2": box(50, 0, 100, 100)}
    pair = tuple(lots)

    def two(b: Any, surveyed: bool = True, **kw: Any) -> float:
        return finder.crossings({pair[0]: lots[pair[0]]}, lots, [(b, surveyed)], **kw).get(pair, finder.Crossing()).asked(False)

    # A garage of 11 by 20 ft, 3.2 ft over: under the 40 sq ft rule nothing stands 2 ft inside.
    garage = box(42.2, 20, 53.2, 40)
    assert two(garage) == 3.2
    assert two(box(46, 20, 54, 40)) == 0.0  # a shed of 160 sq ft
    # The city's outlines lie off as a whole; either reading is enough to ask a person.
    west = box(33.2, 20, 53.2, 40)
    assert two(west, surveyed=False) == 6.8
    east = box(46.8, 20, 66.8, 40)  # 3.2 ft over as drawn, clear once nudged east
    assert two(east, surveyed=False) == 3.2
    # Where a person read the block's shift, the lot lines are put right first.
    assert two(garage, shifts={pair[0]: (3.0, 0.0)}) == 0.0 and two(garage, shifts={pair[0]: (-3.0, 0.0)}) == 4.8


def test_one_owner_is_told_by_name_or_by_mailing_address() -> None:
    a = {"OWNER1": "OAK COURT LLC", "OWNERADDR": "1 MAIN ST", "OWNERZIP": "97200-1111"}
    assert finder.same_owner(a, {"OWNER1": "THE OAK COURT, L L C"})
    assert finder.same_owner(a, {"OWNER1": "ELM", "OWNERADDR": "1 Main St", "OWNERZIP": "97200"})
    assert finder.same_owner(a, {"OWNER1": "ELM", "OWNERADDR": "2 MAIN ST", "OWNERZIP": "97200"}) is False
    assert finder.same_owner(a, None) is None and finder.same_owner(a, {"OWNER1": None}) is None


def test_the_finder_adds_only_new_pairs_and_writes_no_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def feature(t: str, x: float) -> str:
        ring = [[x, 0.0], [x + 50, 0.0], [x + 50, 100.0], [x, 100.0], [x, 0.0]]
        return json.dumps({"type": "Feature", "properties": {"TLID": t}, "geometry": {"type": "Polygon", "coordinates": [ring]}},
                          separators=(",", ":"))

    maps, prints, table, out = (tmp_path / n for n in ("lots.geojson", "f.gz", "lots.parquet", "out.csv"))
    maps.write_text("\n".join([*(feature(t, 50.0 * i) + "," for i, t in enumerate("ABCDEF")), "]}"]), encoding="utf-8")
    with gzip.open(prints, "wt", encoding="utf-8") as f:
        for x in (30, 130, 230):
            ring = [[x, 10], [x + 40, 10], [x + 40, 60], [x, 60], [x, 10]]
            f.write(json.dumps({"p": {}, "g": {"type": "Polygon", "coordinates": [ring]}}) + "\n")
    _frame(("A", "green"), ("C", "green"), ("E", "green"), ("B", "yellow")).to_parquet(table)
    out.write_text("# kept\n" + ",".join(across.FIELDS) + "\nE,F,15,clear,2026-01-01,read\n", encoding="utf-8")
    who = {t: {"OWNER1": n} for t, n in {"A": "SMITH", "B": "SMITH", "C": "JONES", "D": "BROWN"}.items()}
    monkeypatch.setattr(finder, "owners", lambda tlids: {t: who[t] for t in tlids})
    assert finder.main([str(table), str(maps), str(prints), "--out", str(out), "--seen", "2026-12-30"]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# kept\n") and "SMITH" not in text
    assert [(p.tlid, p.neighbour, p.status) for p in across.load(out)] == [("A", "B", "look"), ("C", "D", "look"), ("E", "F", "clear")]
    assert [p.note for p in across.load(out)] == ["", across.TWO_OWNERS, "read"]
