"""A lot a reader would not pass is never GREEN, and nothing else changes (FOLLOWUPS 503)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import reader_holds
from flats.ingest.lot_map import HOLD_COLUMNS


def _frame() -> pd.DataFrame:
    rows = [
        {"TLID": "1N1E01AA  -00100", "colour": "green", "triage": "green", "if_signed": "green"},
        {"TLID": "1N1E01AA  -00200", "colour": "red", "triage": "red", "if_signed": "red"},
        {"TLID": "1N1E01AA  -00300", "colour": "green", "triage": "green", "if_signed": "green"},
    ]
    base = dict.fromkeys(HOLD_COLUMNS, "")
    return pd.DataFrame([{**base, "flags": "[]", **r} for r in rows])


def _list(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "reader_holds.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_listed_green_is_held_and_a_red_and_an_unlisted_lot_are_left_alone(tmp_path: Path) -> None:
    said = '{item: 503, why: "the drive misses the parking"}'
    holds = reader_holds.load(_list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n  "1N1E01AA  -00200": {said}\n'))
    frame, held = reader_holds.held(_frame(), holds)
    assert held == ["1N1E01AA  -00100"]
    assert list(frame["colour"]) == ["yellow", "red", "green"]
    assert "the drive misses the parking" in json.dumps(json.loads(frame.loc[0, "flags"]))
    assert reader_holds.READER_HOLD in frame.loc[0, "reasons"] and frame.loc[1, "reasons"] == ""


@pytest.mark.parametrize("said", ['{why: "x"}', "{item: 503}", '{item: 503, why: ""}'])
def test_a_hold_nobody_can_settle_is_refused(tmp_path: Path, said: str) -> None:
    with pytest.raises(ValueError, match="needs a why and an item"):
        reader_holds.load(_list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n'))


def test_a_settled_hold_names_its_ruling_and_nothing_else_will_do(tmp_path: Path) -> None:
    """FOLLOWUPS 533: Steph has answered, so the lot waits on no item."""
    said = '{ruling: 2026-12-27-deep-sewer-easement-yellow, why: "a sewer tunnel"}'
    words = reader_holds.load(_list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n'))["1N1E01AA  -00100"]
    assert "settled, ruling 2026-12-27-deep-sewer-easement-yellow" in words


def test_the_committed_list_names_rulings_that_exist() -> None:
    import yaml

    from flats import rulings

    assert isinstance(reader_holds.load(), dict)
    rows = yaml.safe_load(reader_holds.CONFIG.read_text(encoding="utf-8"))["lots"]
    ruled = {t: r["ruling"] for t, r in rows.items() if "ruling" in r}
    assert {"1N1E07AC  -06000", "1N1E07CA  -05900", "1N1E07BD  -04900"} <= set(ruled)
    assert set(ruled.values()) <= {r.id for r in rulings.load()}
    # A lot ruled RED is not also held YELLOW: the bank in San Rafael Center (Steph 2026-12-27).
    assert "1N2E26CC  -04300" not in rows


def test_no_lot_is_both_red_by_name_and_held() -> None:
    """A lot ruled RED by name leaves the holds (Steph 2026-12-27, preschools): the hold
    would say a question is open that she has answered."""
    from flats.geom import roll

    red = {t for tier in roll.load_rules().tiers for _, t in tier.lots}
    assert red and not red & set(reader_holds.load())


def test_a_hold_that_cites_the_code_names_lines_we_hold() -> None:
    """The citation is a field of its own, so the words on the lot page stay plain (FOLLOWUPS 570, 572)."""
    import yaml

    docs = reader_holds.CONFIG.parents[1] / "provenance" / "docs"
    rows = yaml.safe_load(reader_holds.CONFIG.read_text(encoding="utf-8"))["lots"]
    cited = {t: r["cite"] for t, r in rows.items() if "cite" in r}
    assert {"21E01DC08803", "21E01DC08804", "1S111DC01400"} <= set(cited)
    for tlid, cites in cited.items():
        for cite in cites:
            path, _, lines = cite.partition("#")
            text = (docs / path).read_text(encoding="utf-8").splitlines()
            first, *last = (int(n.removeprefix("L")) for n in lines.split("-"))
            assert 0 < first <= (last or [first])[0] <= len(text) and text[first - 1].strip(), (tlid, cite)
        assert "#L" not in rows[tlid]["why"] and tlid.rstrip() in reader_holds.load()


def test_the_code_a_hold_cites_is_stored_with_the_reason(tmp_path) -> None:
    """The lane sentence stood on the page without the fire code's link (release 39).
    That hold is gone (FOLLOWUPS 587), so it is written out here."""
    import yaml

    from flats.score import cites

    lot = "1S2E15DD  -01700"
    rows = yaml.safe_load(reader_holds.CONFIG.read_text(encoding="utf-8"))["lots"]
    one = tmp_path / "holds.yaml"
    one.write_text('lots: {"' + lot + '": {item: 587, why: "a private lane about 18 feet wide", cite: ["or/ofc.2025.applications-guide.txt#L171-L173"]}}', encoding="utf-8")
    frame = _frame()
    frame.loc[0, "TLID"] = lot
    frame, held = reader_holds.held(frame, reader_holds.load(one))
    assert held == [lot]
    flag = json.loads(frame.loc[0, "flags"])[0]
    assert flag["cite"] == cites.resolve(flag).key and flag["cite"] != cites.resolve({**flag, "source": ""}).key
    assert cites.resolve(flag).code == ("or/ofc.2025.applications-guide.txt#L171-L173",)
    words = reader_holds.load()
    for tlid, said in rows.items():
        code = cites.resolve({**flag, "source": words[tlid.rstrip()]}).code
        assert set(said.get("cite") or ()) <= set(code), (tlid, code)


def test_a_hold_lifted_on_a_lot_nobody_screens_again_stops_the_release(tmp_path: Path, capsys) -> None:
    """Without a new screen the lot would go out on its old GREEN (FOLLOWUPS 572)."""
    said = '{item: 572, why: "a narrow strip"}'
    before = _list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n  "21E01DC08803": {said}\n  "1N1E01AA  -00300": {said}\n')
    after, screened = tmp_path / "after.yaml", tmp_path / "scan.txt"
    after.write_text(f'lots:\n  "1N1E01AA  -00300": {said}\n', encoding="utf-8")
    ask = ["--before", str(before), "--after", str(after), "--screened", str(screened)]
    screened.write_text("1N1E01AA  -00100\n", encoding="utf-8")
    assert reader_holds.main(ask) == 1 and "'21E01DC08803'" in capsys.readouterr().out
    screened.write_text("1N1E01AA  -00100\n21E01DC08803  \n", encoding="utf-8")
    assert reader_holds.main(ask) == 0
    # A misspelt lot is a lot nobody screens.
    screened.write_text("1N1E01AA -00100\n21E01DC08803\n", encoding="utf-8")
    assert reader_holds.main(ask) == 1


def test_the_six_lots_held_for_steps_on_a_private_road_are_the_screens_to_answer() -> None:
    """Lifted with the check that reads it, so the two leave or stay together (FOLLOWUPS 578)."""
    import inspect

    from flats.ingest import foundation_cap

    six = {
        "1S2E15BB  -08100", "1S2E15BB  -09200", "1S2E15DD  -01700", "1S2E15DD  -02000", "1S2E15DD  -02100",
        "1S2E21CC  -03400",
    }
    held = {tlid: why for tlid, why in reader_holds.load().items() if tlid in six}
    # Three are held again since 2026-12-28 for other faults (587, 589), never for the steps.
    assert not [tlid for tlid, why in held.items() if "FOLLOWUPS 578" in why or "step" in why]
    assert "others" in inspect.signature(foundation_cap.stair_room_of).parameters


LISTS = """lists:
  widths.csv:
    item: 648
    cite: ["or/a.txt#L1"]
    groups: {narrow: {says: "Street looks narrow", hold: true}, unsure: {says: "Not settled", hold: %s}}
lots:
  "1N1E01AA  -00300": {item: 503, why: "the drive misses the parking"}
"""


def _with_list(tmp_path: Path, unsure: str, rows: str) -> dict[str, str]:
    (tmp_path / "widths.csv").write_text("# why\ntlid,group,why,read\n" + rows, encoding="utf-8")
    return reader_holds.load(_list(tmp_path, LISTS % unsure))


def test_a_list_file_holds_its_lots_and_a_group_is_lifted_as_one(tmp_path: Path) -> None:
    """648: hundreds of lots of one kind, one row each, lifted by the lot or by the group."""
    rows = "1N1E01AA  -00100,narrow,it looks 17 feet wide,\n1N1E01AA  -00200,unsure,in shade,\n1N1E01AA  -00300,narrow,\"16, or 18\",\n"
    got = _with_list(tmp_path, "true", rows)
    assert got["1N1E01AA  -00100"] == "a person read this lot's plan: Street looks narrow: it looks 17 feet wide (FOLLOWUPS 648; or/a.txt#L1)"
    # A group with no words of its own adds none.
    (tmp_path / "plain.yaml").write_text((LISTS % "true").replace('"Street looks narrow"', '""'), encoding="utf-8")
    assert "plan: it looks 17 feet wide (" in reader_holds.load(tmp_path / "plain.yaml")["1N1E01AA  -00100"]
    # Held already: both reasons, in one closing bracket.
    assert got["1N1E01AA  -00300"].endswith("misses the parking. Also: Street looks narrow: 16, or 18 (FOLLOWUPS 503; FOLLOWUPS 648; or/a.txt#L1)")
    assert set(got) - set(_with_list(tmp_path, "false", rows)) == {"1N1E01AA  -00200"}
    frame, held = reader_holds.held(_frame(), got)
    assert held == ["1N1E01AA  -00100", "1N1E01AA  -00300"] and list(frame["colour"]) == ["yellow", "red", "yellow"]


@pytest.mark.parametrize("rows", ["A,nobody,x,\n", "A,narrow,,\n", "A,narrow,x,\nA,unsure,y,\n"])
def test_a_list_row_with_no_group_or_reason_or_twice_is_refused(tmp_path: Path, rows: str) -> None:
    with pytest.raises(ValueError, match="widths.csv"):
        _with_list(tmp_path, "false", rows)


def test_a_list_file_that_is_missing_stops_the_load(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        reader_holds.load(_list(tmp_path, LISTS % "true"))


def test_a_kind_of_plan_is_held_as_a_whole_and_only_where_it_is_the_green(tmp_path: Path) -> None:
    """FOLLOWUPS 660: the parking along the drive waits on Steph; a no must reach every such lot, with no scan."""
    frame = _frame()
    frame["reasons"] = ["RULE_UNVERIFIED,CARS_ALONG_DRIVE,RAISED_WALK_DRIVE", "CARS_ALONG_DRIVE", "RULE_UNVERIFIED,RAISED_WALK"]
    text = 'plans:\n  CARS_ALONG_DRIVE: {item: 660, hold: %s, why: "cars in line"}\n  RAISED_WALK_DRIVE: {item: 660, hold: %s, why: "one walk"}\nlots: {}\n'
    for along, walk, colours in (("false", "false", "green red green"), ("true", "false", "yellow red green"), ("false", "true", "yellow red green")):
        got, held = reader_holds.held_plans(frame, reader_holds.load_plans(_list(tmp_path, text % (along, walk))))
        assert " ".join(got["colour"]) == colours and held == (["1N1E01AA  -00100"] if "yellow" in colours else [])
    assert reader_holds.READER_HOLD in got.loc[0, "reasons"] and "one walk" in got.loc[0, "flags"] and "cars in line" not in got.loc[0, "flags"]


def test_the_committed_kinds_of_plan_are_notes_the_screen_writes() -> None:
    import yaml

    from flats.ingest import drive_parking

    plans = yaml.safe_load(reader_holds.CONFIG.read_text(encoding="utf-8"))["plans"]
    assert set(plans) == {code for _flag, code, _word in drive_parking.NOTES.values()}
    assert isinstance(reader_holds.load_plans(), dict)
