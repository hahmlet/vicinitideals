"""A building over the line to a lot of the same owner: held until read; one home on two lots is a note (FOLLOWUPS 632)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pandas as pd
import pytest
from shapely.geometry import box

from flats.ingest import building_across as across
from flats.ingest import reader_holds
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
    assert got.at[1, "reasons"] == "RULE_UNVERIFIED" and [_codes(got, i) for i in (2, 3, 4, 5)] == [[]] * 4


def test_every_pair_in_the_file_was_read_and_a_held_one_is_held_by_name() -> None:
    pairs = across.load()
    assert {p.tlid for p in pairs if p.status == across.HELD} <= set(reader_holds.load())
    home = across.one_home(pairs)
    # The side lot of 4775 SE Stark St, and the house's own lot.
    assert home["1N2E31CD  -15000"] == ("1N2E31CD  -15100",) and home["1N2E31CD  -15100"] == ("1N2E31CD  -15000",)
    assert not set(home) & set(reader_holds.load())


def test_a_pair_twice_or_with_a_status_nobody_knows_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "pairs.csv"
    for rows in ("A,B,3,maybe,,\n", "A,B,3,look,,\nA,B,4,clear,,\n", "A,A,3,look,,\n"):
        path.write_text(",".join(across.FIELDS) + "\n" + rows, encoding="utf-8")
        with pytest.raises(ValueError, match="pairs.csv"):
            across.load(path)


def test_a_wall_two_feet_over_is_a_crossing_and_a_map_that_disagrees_by_one_is_not() -> None:
    lots = {"A": box(0, 0, 50, 100), "B": box(50, 0, 100, 100), "FAR": box(150, 0, 200, 100)}
    green = {"A": lots["A"]}
    assert finder.crossings(green, lots, [box(20, 20, 54, 60)]) == {("A", "B"): 3.0}
    assert finder.crossings(green, lots, [box(20, 20, 51, 60)]) == {}
    assert finder.crossings({"FAR": lots["FAR"]}, lots, [box(20, 20, 54, 60)]) == {}


def test_one_owner_is_told_by_name_or_by_mailing_address() -> None:
    a = {"OWNER1": "OAK COURT LLC", "OWNERADDR": "1 MAIN ST", "OWNERZIP": "97200-1111"}
    assert finder.same_owner(a, {"OWNER1": "THE OAK COURT, L L C"})
    assert finder.same_owner(a, {"OWNER1": "ELM", "OWNERADDR": "1 Main St", "OWNERZIP": "97200"})
    assert finder.same_owner(a, {"OWNER1": "ELM", "OWNERADDR": "2 MAIN ST", "OWNERZIP": "97200"}) is False
    assert finder.same_owner(a, None) is None and finder.same_owner(a, {"OWNER1": None}) is None


def test_the_finder_adds_only_new_pairs_of_one_owner_and_writes_no_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert [(p.tlid, p.neighbour, p.status) for p in across.load(out)] == [("A", "B", "look"), ("E", "F", "clear")]
