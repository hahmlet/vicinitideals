"""An alley that exists only on the map is no alley: the lot is screened on the map's
own lines and uses its street (Steph 2026-12-28, FOLLOWUPS 593)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import blocked_alley, map_only_alley as moa
from flats.ingest import missed_streets as ms
from flats.ingest import strip_lines as sl

pytestmark = pytest.mark.unit

FIRST = ("12E29CA07700", "12E29CA07800")
#: 12E29CA07700's lines as the lot table holds them: its rear line is an ordinary one.
OWN = (
    '[[7665394.78, 658150.53, 7665392.17, 658050.56, "S"], [7665392.17, 658050.56, 7665292.22, 658053.74, "F"], '
    '[7665292.22, 658053.74, 7665294.83, 658153.7, "S"], [7665294.83, 658153.7, 7665394.78, 658150.53, "R"]]'
)
HEAD = "tlid,place,saw,photos,reader_1,read_1,says_1,reader_2,read_2,says_2\n"
ROW = f"X,{moa.PLACE},lawn and sheds,winter 2024,a,2026-12-28,no car,b,2026-12-28,no car\n"


def _lot(kind=ms.ALLEY, letters="SFSA", own="SFSR", tlid="X"):
    def lines(of):
        return json.dumps([[i, 0, i, 9, c] for i, c in enumerate(of)])

    return {"tlid": tlid, "kind": kind, "was": sl.lines_key(lines(own)), "columns": {"edges_json": lines(letters)}}


def test_the_first_two_lots_are_screened_on_the_maps_own_lines_alone() -> None:
    assert set(FIRST) <= set(moa.load()) and not set(FIRST) & set(ms.load())
    frame = pd.DataFrame({"TLID": [FIRST[0]], "jurisdiction": [moa.JURISDICTION], "edges_json": [OWN], "alley_width_ft": [None]})
    got, opened = sl.both(frame)
    rows = sl.fold(moa.out_of_place(got).to_dict("records"), opened)
    assert opened == 0 and rows[0]["edges_json"] == OWN  # one reading, and no line of it an alley's
    assert not any(rows[0].get(c) for c in (sl.OPEN, ms.MARK, ms.KIND, "alley_width_ft"))


def test_the_same_lot_not_listed_keeps_its_alley_reading(monkeypatch) -> None:
    monkeypatch.setattr(moa, "load", lambda: {})
    ms._held.cache_clear()
    try:
        assert {ms.load()[t]["kind"] for t in FIRST} == {ms.ALLEY}
    finally:
        ms._held.cache_clear()


def test_only_an_alley_that_is_all_that_parts_the_two_readings_is_set_aside() -> None:
    lots = {"X": "lawn"}
    assert moa.set_aside(_lot(), lots)
    assert moa.set_aside(_lot(own="SFSS"), lots)
    assert moa.set_aside(_lot(ms.EITHER, "SFSF"), lots) and moa.set_aside(_lot(ms.EITHER, "SFSA"), lots)
    assert not moa.set_aside(_lot(tlid="Y"), lots)  # nobody read it
    assert not moa.set_aside(_lot(letters="FFSA"), lots)  # the reading adds a street as well
    assert not moa.set_aside(_lot(letters="SFAA"), lots)
    assert not moa.set_aside({"tlid": "X", "kind": ms.ALLEY, "was": None, "columns": None}, lots)  # a mark alone
    for kind in set(ms.DOUBTS) - ms.HOLDS_ACCESS:
        assert not moa.set_aside(_lot(kind), lots), kind


def test_a_lot_is_listed_only_on_two_readers_who_agree_and_in_the_county(tmp_path: Path) -> None:
    def load(name, row):
        path = tmp_path / f"{name}.csv"
        path.write_text("# a note\n" + HEAD + row, encoding="utf-8")
        return moa.load(path)

    assert load("ok", ROW) == {"X": "lawn and sheds"}
    for name, row, says in (
        ("one", ROW.replace(",b,2026-12-28,no car", ",,,"), "two readers"),
        ("same", ROW.replace(",b,", ",a,"), "two readers"),
        ("undated", ROW.replace(",b,2026-12-28", ",b,"), "two readers"),
        ("differ", ROW.replace("b,2026-12-28,no car", "b,2026-12-28,a car could"), "both readers say"),
        ("nothing", ROW.replace("lawn and sheds", ""), "what was seen"),
        ("portland", ROW.replace(moa.PLACE, "or/multnomah/portland"), "reaches"),
        ("twice", ROW + ROW, "twice"),
    ):
        with pytest.raises(ValueError, match=says):
            load(name, row)


def test_a_listed_lot_a_city_took_in_is_held_and_no_other_row_changes() -> None:
    frame = pd.DataFrame({"TLID": ["X", "Y", "Z"], "jurisdiction": ["Milwaukie", "Milwaukie", moa.JURISDICTION]}, index=[4, 7, 9])
    got = moa.out_of_place(frame, {"X": "lawn", "Z": "lawn"})
    assert got[ms.MARK].tolist() == [ms.ALLEY, None, None]
    marked = frame.assign(**{ms.MARK: [None, ms.STREET, None]})
    assert moa.out_of_place(marked, {"X": "lawn"})[ms.MARK].tolist() == [ms.ALLEY, ms.STREET, None]
    assert moa.out_of_place(frame, {"Z": "lawn"}) is frame


def test_every_listed_lot_is_set_aside_and_none_is_portlands() -> None:
    held = {json.loads(x)["tlid"]: json.loads(x) for x in ms.PATH.read_text(encoding="utf-8").splitlines() if x.strip()}
    for tlid in moa.load():
        assert moa.set_aside(held[tlid]), f"{tlid}: listed, but still held -- its reading is not of the alley alone"
    assert not set(moa.load()) & (set(blocked_alley.load()) | set(blocked_alley.load(part="notes")))
