"""A Portland fourplex needs frontage on a street somebody maintains (FOLLOWUPS 608).

Read by hand on 2026-12-30: 171 GREEN lots whose only street is public land that no
city, county or state keeps up, where PCC 33.110.265.E prohibits a fourplex. Nothing
had asked. The lots on the committed map below are real ones, by their own lot lines.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

from flats.geom import street_upkeep as su
from flats.ingest import maintained_street as ms
from flats.ingest import reader_holds
from flats.ingest.window_check import AGAIN

pytestmark = pytest.mark.unit

LOT = "1S2E05DA  -01900"
#: 100 x 100 with its south line on the street; the street's middle is 25 ft out.
SOUTH = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"], [100, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]]


def _map(*rows: tuple[str, str, list]) -> su.Upkeep:
    names, what, lines = zip(*rows, strict=True)
    return su.Upkeep(np.asarray([shapely.LineString(x) for x in lines], dtype=object), np.asarray(what, dtype=object), np.asarray(names, dtype=object))


def _why(upkeep: su.Upkeep, edges: list = SOUTH, kinds: list | None = None) -> str | None:
    said = ms.why(upkeep.front(edges, kinds or ["street" if e[4] == "F" else None for e in edges]))
    return said and said[0]


KEPT = ("SE KEPT ST", su.KEPT, [[-500, -25], [500, -25]])
BARE = ("SE BARE ST", su.NOT_KEPT, [[-500, -25], [500, -25]])


@pytest.mark.parametrize(("row", "said"), [
    (KEPT, None), (BARE, ms.NOT_MAINTAINED), (("SE COUNTY ST", su.UNREAD, KEPT[2]), ms.UPKEEP_UNREAD),
    (("SE FAR ST", su.KEPT, [[-500, -90], [500, -90]]), ms.UPKEEP_UNREAD),  # nothing drawn in front of the lot
    (("SE BEHIND ST", su.KEPT, [[-500, 125], [500, 125]]), ms.UPKEEP_UNREAD),  # behind the lot, not its street
])
def test_what_the_map_says_in_front_of_the_street_line_decides(row: tuple, said: str | None) -> None:
    assert _why(_map(row)) == said
    assert _why(_map(row), [[c, b, a, d, k] for a, b, c, d, k in ([e[0], e[3], e[2], e[1], e[4]] for e in SOUTH[::-1])]) == said


@pytest.mark.parametrize(("feet", "said"), [(4, ms.UPKEEP_UNREAD), (14, ms.UPKEEP_UNREAD), (22, None)])
def test_a_kept_stretch_that_only_touches_the_corner_is_no_answer(feet: int, said: str | None) -> None:
    """2635 SE 167th Ave and 13 more, where the kept part of the street ends at the lot."""
    ends = _map(("SE X ST", su.KEPT, [[-500, -25], [feet, -25]]), ("SE X ST", su.NOT_KEPT, [[feet, -25], [500, -25]]))
    assert _why(ends) == said
    if said:
        assert f"along only {feet} ft" in ms.why(ends.front(SOUTH, ["street", None, None, None]))[1]


def test_a_kept_street_across_the_way_that_ends_there_is_not_the_lots() -> None:
    """1541 NE 142nd Ave: NE Weidler St, kept, meets 142nd opposite the lot."""
    assert _why(_map(BARE, ("SE ACROSS ST", su.KEPT, [[50, -30], [50, -400]]))) == ms.NOT_MAINTAINED


def test_one_kept_street_is_enough_on_a_corner() -> None:
    """6101 SE 122nd Ave: SE Martins St is not kept up, SE 122nd Ave is."""
    corner = [SOUTH[0], [100, 0, 100, 100, "F"], *SOUTH[2:]]
    assert _why(_map(BARE, ("SE 122ND AVE", su.KEPT, [[130, -500], [130, 500]])), corner) is None


@pytest.mark.parametrize("what", [su.KEPT, su.NOT_KEPT])
def test_a_flag_pole_and_a_dead_end_are_asked_of_all_the_line_they_have(what: str) -> None:
    said = None if what == su.KEPT else ms.NOT_MAINTAINED
    pole = [[0, 0, 15, 0, "F"], [15, 0, 15, 100, "S"], [15, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]]
    assert _why(_map(("SE X ST", what, KEPT[2])), pole) == said
    # 1S3E06BA 11100: the street runs straight at the lot and stops at its line.
    end = [[0, 0, 40, 0, "S"], [40, 0, 90, 0, "F"], *SOUTH[1:]]
    assert _why(_map(("SE X ST", what, [[65, 0], [65, -400]])), end) == said


def test_a_dead_end_beside_a_street_nobody_drew_is_not_the_lots_frontage() -> None:
    """The kept street stops at the middle of the one the lot fronts, 25 ft out."""
    assert _why(_map(("SE X ST", su.KEPT, [[50, -25], [50, -400]]))) == ms.UPKEEP_UNREAD


def test_a_private_road_passes_where_it_joins_a_kept_street_and_not_an_unkept_one() -> None:
    drive = ["drive", None, None, None]
    assert _why(_map(("SE NEAR ST", su.KEPT, [[-500, -200], [500, -200]])), SOUTH, drive) is None
    assert _why(_map(("SE NEAR ST", su.NOT_KEPT, [[-500, -200], [500, -200]])), SOUTH, drive) == ms.UPKEEP_UNREAD
    # 1N2E36DB 04600: a private road on one side, NE 156th Ave, not kept, on the other.
    corner = [SOUTH[0], [100, 0, 100, 100, "F"], *SOUTH[2:]]
    beside = _map(("NE 156TH AVE", su.NOT_KEPT, [[125, -500], [125, 500]]))
    assert _why(beside, corner, ["drive", "street", None, None]) == ms.NOT_MAINTAINED


@pytest.mark.parametrize("kind", sorted(su.NOT_A_STREET))
def test_a_line_that_is_no_street_for_a_car_is_no_frontage(kind: str) -> None:
    assert _map(KEPT).front(SOUTH, [kind, None, None, None]).feet == {}


@pytest.mark.parametrize(("owner", "kept_by", "said"), [
    ("PDXTRANS", "PDXTRANS", su.KEPT), ("CLACKCO", "PDXTRANS", su.KEPT), ("ODOT", "ODOT", su.KEPT),
    ("PDXTRANS", "PRIVATE", su.NOT_KEPT), ("WASHCO", "PRIVATE", su.UNREAD), ("PDXTRANS", "PDXPARKS", su.UNREAD), ("X", "", su.UNREAD),
])
def test_the_records_words(owner: str, kept_by: str, said: str) -> None:
    assert su.read(owner, kept_by) == said


def _frame(**over: str) -> pd.DataFrame:
    row = {"TLID": LOT, "colour": "green", "triage": "unknown", "if_signed": "green", "design": "d", "reasons": "RULE_UNVERIFIED",
           "if_signed_reasons": "", "binds": None, "forms": "{}", "flags": "[]", "layer_id": "or/multnomah/portland", "zone": "R5", **over}
    return pd.DataFrame([row])


def _quadfit(at: Path, edges: list | None = SOUTH, tlid: str = LOT) -> Path:
    pd.DataFrame([{"TLID": tlid, "edges_json": edges and json.dumps(edges), "street_kind_json": '["street",null,null,null]'}]).to_parquet(at / "s4_lots.parquet")
    return at


@pytest.fixture
def bare(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(su, "load", lambda: _map(BARE))


@pytest.mark.usefixtures("bare")
def test_a_green_goes_yellow_with_the_reason_and_the_words(tmp_path: Path) -> None:
    frame, got = ms.run(_frame(), _quadfit(tmp_path))
    assert got == {ms.NOT_MAINTAINED: [LOT], ms.UPKEEP_UNREAD: []}
    row = frame.iloc[0]
    assert (row["colour"], row["reasons"]) == ("yellow", f"RULE_UNVERIFIED,{ms.NOT_MAINTAINED}")
    flag, = json.loads(row["flags"])
    assert (flag["code"], flag["by"], flag["source"]) == (ms.FLAG, ms.NOT_MAINTAINED, ms.BARRED) and flag["cite"]


@pytest.mark.usefixtures("bare")
@pytest.mark.parametrize("over", [
    {"colour": "red"}, {"zone": "RM1"}, {"zone": "CM2"}, {"layer_id": "or/multnomah/gresham"},
])
def test_no_other_row_is_asked(tmp_path: Path, over: dict) -> None:
    before = _frame(**over)
    frame, got = ms.run(before, _quadfit(tmp_path))
    assert frame is before and not any(got.values())


@pytest.mark.usefixtures("bare")
def test_the_county_pockets_carry_the_same_sentence(tmp_path: Path) -> None:
    code = (Path(ms.__file__).parents[1] / "config/jurisdictions/or/multnomah/_unincorporated/33.110.txt")
    if code.is_file():
        assert "maintained street" in code.read_text(encoding="utf-8")
    _frame_, got = ms.run(_frame(layer_id="or/multnomah/_unincorporated", zone="R10"), _quadfit(tmp_path))
    assert got[ms.NOT_MAINTAINED] == [LOT]


@pytest.mark.usefixtures("bare")
def test_a_green_nobody_read_a_line_of_is_held_and_a_yellow_one_says_so_already(tmp_path: Path) -> None:
    for quadfit in (None, _quadfit(tmp_path, None), _quadfit(tmp_path, SOUTH, "1N1E01AA  -00100")):
        assert ms.run(_frame(), quadfit)[1][ms.UPKEEP_UNREAD] == [LOT]
        assert not any(ms.run(_frame(colour="yellow"), quadfit)[1].values())


def test_a_lot_with_two_readings_passes_on_both_or_not_at_all() -> None:
    upkeep = _map(BARE, ("SE KEPT AVE", su.KEPT, [[125, -500], [125, 500]]))
    street = {"edges_json": json.dumps(SOUTH), "street_kind_json": '["street",null,null,null]'}
    corner = {"edges_json": json.dumps([SOUTH[0], [100, 0, 100, 100, "F"], *SOUTH[2:]]), "street_kind_json": '["street","street",null,null]'}
    assert ms.plan({LOT: corner}, [LOT], [LOT], upkeep) == {}
    for one, other in ((corner, street), (street, corner)):
        assert ms.plan({LOT: {**one, AGAIN: other}}, [LOT], [LOT], upkeep)[LOT] == (ms.NOT_MAINTAINED, ms.BARRED)


#: TLID -> its lot lines as the lot table has them, what each street line is, the answer.
REAL = {
    "1N2E18CA  -03000": ([[7661765.8, 700275.0, 7661761.9, 700130.0, "S"], [7661761.9, 700130.0, 7661650.7, 700134.5, "R"], [7661650.7, 700134.5, 7661654.6, 700278.5, "S"], [7661654.6, 700278.5, 7661765.8, 700275.0, "F"]], "street", ms.NOT_MAINTAINED),
    # A flag lot's 25 ft on the end of SW 54th Ave.
    "1S1E19DC  -05300": ([[7629560.7, 662973.8, 7629558.5, 662894.3, "S"], [7629558.5, 662894.3, 7629437.2, 662897.8, "S"], [7629437.2, 662897.8, 7629412.2, 662898.5, "F"], [7629412.2, 662898.5, 7629414.3, 662978.2, "S"], [7629414.3, 662978.2, 7629560.7, 662973.8, "R"]], "street", ms.NOT_MAINTAINED),
    # SE Rhine St is kept up along 22 ft of the lot, SE Washington St to where it stops at the lot.
    "1S2E11AD  -10000": ([[7684271.7, 673870.7, 7684267.5, 673720.7, "S"], [7684267.5, 673720.7, 7684186.8, 673723.6, "R"], [7684186.8, 673723.6, 7684190.9, 673873.6, "S"], [7684190.9, 673873.6, 7684271.7, 673870.7, "F"]], "street", None),
    "1S3E06BA  -11100": ([[7691741.6, 681498.0, 7691908.5, 681494.8, "S"], [7691908.5, 681494.8, 7691903.0, 681235.2, "R"], [7691903.0, 681235.2, 7691734.3, 681239.2, "S"], [7691734.3, 681239.2, 7691736.9, 681332.2, "S"], [7691736.9, 681332.2, 7691738.3, 681382.1, "F"], [7691738.3, 681382.1, 7691741.6, 681498.0, "S"]], "street", None),
    # On a private road off SE 147th Ave, which is not kept up there.
    "1S2E01CA  -07803": ([[7686426.4, 678385.1, 7686503.4, 678382.9, "R"], [7686503.4, 678382.9, 7686500.8, 678279.9, "S"], [7686500.8, 678279.9, 7686423.8, 678282.2, "F"], [7686423.8, 678282.2, 7686426.4, 678385.1, "S"]], "drive", ms.UPKEEP_UNREAD),
}


def test_the_committed_map_answers_real_lots() -> None:
    upkeep = su.load()
    assert len(upkeep.geoms) > 29_000 and set(upkeep.what) == {su.KEPT, su.NOT_KEPT, su.UNREAD}
    assert {t: _why(upkeep, edges, [kind if e[4] == "F" else None for e in edges]) for t, (edges, kind, _said) in REAL.items()} == {
        t: said for t, (_edges, _kind, said) in REAL.items()}


def test_the_171_are_no_longer_held_by_name() -> None:
    assert "1N2E18CA  -03000" not in {t.rstrip() for t in reader_holds.load()}
