"""No GREEN rests on a drive onto somebody else's ground (FOLLOWUPS 546).

quadfit s4 draws a street line wherever a street runs within 50 ft of the lot,
whatever lies between, so a hundred GREEN drawings of run 158 left the lot onto
another tax lot. Read on the photos, most were a private street's own tract; the
rest drove over a planted strip, a neighbour's lot or the lane of the homes
behind. The drive keeps off those where the lot has another street.
"""

from __future__ import annotations

import dataclasses
import inspect
import json

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import LineString, box  # noqa: E402

from flats.geom import drive_ground as dg  # noqa: E402
from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.ingest import all_holds, court_spot, drive_elsewhere, quadfit, side_drive  # noqa: E402
from flats.ingest import others_ground as og  # noqa: E402
from flats.ingest import plat_road as pl  # noqa: E402
from flats.ingest import state_highway as sh  # noqa: E402
from flats.score.screen import DRIVE_ON_OTHERS_GROUND, STATE_HIGHWAY_DRIVEWAY, Triage  # noqa: E402
from flats.tests.test_drive_spot import FRONT, SIDE, _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_state_highway_343 import _on  # noqa: E402

pytestmark = pytest.mark.unit

#: The lot, 100 by 100, its front on Main St to the south (30 ft off, in the
#: right-of-way) and a second street line to the north.
LOT = box(0, 0, 100, 100)
SOUTH = [0, 0, 100, 0, "F"]
NORTH = [100, 100, 0, 100, "F"]
SIDES = [[100, 0, 100, 100, "S"], [0, 100, 0, 0, "S"]]
MAIN = ("MAIN", "ST", 1500, -30.0)


def _ground(lots=(), ways=(MAIN,), addresses=None) -> dg.Ground:
    """``lots``: (ring, nobody's); ``ways``: (name, suffix, type, y), each along
    the lot east to west."""
    polys = np.array([LOT, *(g for g, _ in lots)], dtype=object)
    lines = np.array([LineString([(-200, y), (300, y)]) for *_, y in ways], dtype=object)
    return dg.Ground(
        polys, shapely.STRtree(polys), np.array([False, *(n for _, n in lots)]),
        lines, shapely.STRtree(lines),
        np.array([w[0] for w in ways], dtype=object), np.array([w[1] for w in ways], dtype=object),
        np.array([w[2] for w in ways]), addresses or {},
    )


def _why(lots, ways, address="", edges=(SOUTH, NORTH, *SIDES), kinds=None) -> list[str]:
    return [b[4] for b in dg.barred(list(edges), kinds, LOT, address, _ground(lots, (MAIN, *ways)))]


BEHIND = box(-50, 100, 150, 150)

CASES = {
    # 1S2E10AB  -04100: the next complex's parking, its own drive through it.
    "a neighbour's drive": ([(BEHIND, False)], [("", "", 1800, 129.5)], "", ["lot"]),
    # 1S110BD12100: the paved lane of the homes behind, a tract with no name.
    "an unnamed lane": ([(BEHIND, True)], [("", "", 1800, 108.0)], "", ["lane"]),
    # 1S206D000800, 990 SE 8th Ave: its own private street, Hollow St past it.
    "the address's lane before a public street": (
        [(BEHIND, True)], [("8TH", "AVE", 1700, 128.0), ("HOLLOW", "ST", 1500, 132.0)], "990 SE 8TH AVE", [],
    ),
    "the address's lane past a public street": (
        [(box(-50, 100, 150, 120), True)], [("HOLLOW", "ST", 1500, 128.0), ("8TH", "AVE", 1700, 132.0)],
        "990 SE 8TH AVE", ["strip"],
    ),
    # 1N232BA03900: a planted strip before a public street.
    "a strip before a street": ([(box(-50, 100, 150, 120), True)], [("BARBERRY", "DR", 1500, 148.0)], "", ["strip"]),
    # 1S201DD03900: another's bare lot before a private street.
    "a lot before a private street": ([(BEHIND, False)], [("MOBILE", "LN", 1700, 136.0)], "", ["lot"]),
    # 1S119BC01100: the street's own tract, and a row of trees between.
    "a tract's far side": ([(BEHIND, True)], [("BETHEL", "CT", 1700, 127.2)], "", ["strip"]),
    # 1S213DC08000: a private street's own tract.
    "a named private street": ([(BEHIND, True)], [("GRAYSON", "ST", 1700, 113.9)], "", []),
    # 1N128DC00901, 2305 NW 133RD PL: the same, wider, and the lot's address.
    "the lot's own street": ([(BEHIND, True)], [("133RD", "PL", 1700, 131.8)], "2305 NW 133RD PL", []),
    # 1S125AD00500, 8700 SW FIR LANE TER: on a neighbour's lot, and the address.
    "addressed over a neighbour": ([(BEHIND, False)], [("FIR LANE", "TER", 1700, 114.1)], "8700 SW FIR LANE TER", []),
    # 1S113DB01400, 5195 SW DOGWOOD LN: Dogwood Pl is another street.
    "a namesake of the address": ([(BEHIND, False)], [("DOGWOOD", "PL", 1700, 119.5)], "5195 SW DOGWOOD LN", ["lot"]),
    # An old lot drawn to the middle of its road.
    "the middle of the road": ([(BEHIND, False)], [("OLD", "RD", 1450, 101.0)], "", []),
    # A public street on ground of no value, or held by a public body.
    "a street the county keeps": ([(BEHIND, True)], [("GRANT", "ST", 1500, 125.0)], "", []),
    # The right-of-way: no tax lot at all.
    "the right-of-way": ([], [("GRANT", "ST", 1500, 125.0)], "", []),
}


@pytest.mark.parametrize("case", CASES)
def test_where_a_drive_may_land(case) -> None:
    lots, ways, address, want = CASES[case]
    assert _why(lots, ways, address) == want


def _bare(ways, share=False, road=None) -> list[str]:
    """Nothing on the tax lot map north of the lot."""
    g = _ground((), (MAIN, *ways))
    if road is not None:
        g = dataclasses.replace(g, road_tree=shapely.STRtree([road]))
    return [b[4] for b in dg.barred([SOUTH, NORTH, *SIDES], None, LOT, "", g, share)]


def test_a_private_lane_on_no_tax_lot_is_no_street() -> None:
    """1N2E22CC  -02801: the lane is Tract A of the plat next door, which no tax
    lot map we hold draws (FOLLOWUPS 562)."""
    lane = ("", "", 1800, 112.0)
    assert _bare([lane]) == ["lane"]
    # 1N2E22CA  -10200: the roll gives it a share of the tract.
    assert _bare([lane], share=True) == []
    # 22E08AD02100: the county draws the ground as road.
    assert _bare([lane], road=BEHIND) == []
    # A public street as near as a street's half width: its right-of-way.
    assert _bare([lane, ("CENTER", "ST", 1500, 122.0)]) == []
    assert _bare([lane, ("CENTER", "ST", 1500, 140.0)]) == ["lane"]
    assert _bare([("88TH", "AVE", 1700, 112.0)]) == []


def test_the_roll_says_who_owns_a_share_of_a_tract() -> None:
    from flats.ingest import tract_shares as ts

    assert ts.owns("GOODALE PARK, LOT 1, INC UND 1/7 INT TRACT A&B")
    assert ts.owns("BLUE POINTE, LOT 13, UND INT IN TRACT C")
    assert not ts.owns("CULP ESTATES, LOT 1") and not ts.owns("D W ESTATES, TRACT A") and not ts.owns(None)
    held = ts.load()
    assert {"1N2E22CA  -10200", "1S3E07BA  -04900"} <= held and "1N2E22CC  -03200" not in held


def test_a_lot_with_no_other_street_keeps_its_way_in() -> None:
    """Steph 2026-12-05, "Assume the right exists"; an alley is no other street."""
    lots, ways = [(BEHIND, False)], [("", "", 1800, 110.0)]
    assert _why(lots, ways, edges=(NORTH, *SIDES)) == []
    assert _why(lots, ways, edges=(NORTH, [0, 0, 100, 0, "A"], *SIDES)) == []
    # A freeway, or fifteen feet of a street's end, is none either.
    assert _why(lots, ways, edges=(SOUTH, NORTH, *SIDES), kinds=["freeway", "drive", None, None]) == []
    assert _why(lots, ways, edges=([0, 0, 15, 0, "F"], NORTH, *SIDES)) == []
    assert _why(lots, ways, edges=(SOUTH, NORTH, *SIDES), kinds=["street", "drive", None, None]) == ["lot"]


def test_only_the_stretch_beside_the_neighbour_is_barred() -> None:
    got = dg.barred([SOUTH, NORTH], None, LOT, "", _ground([(box(-50, 100, 40, 150), False)], (MAIN, ("GRANT", "ST", 1500, 125.0))))
    assert len(got) == 1 and got[0][4] == "lot"
    assert 30 <= LineString((got[0][:2], got[0][2:4])).length <= 50
    assert max(got[0][0], got[0][2]) <= 50


def test_the_ground_is_read_off_the_scans_own_files(tmp_path) -> None:
    pd = pytest.importorskip("pandas")
    zero = {"LANDVAL": 0.0, "BLDGVAL": 0.0, "TOTALVAL": 0.0, "ASSESSVAL": 0.0}
    worth = {**zero, "LANDVAL": 100.0}
    pd.DataFrame(
        [
            {"TLID": "1N1E01AA00100 ", "PROP_CODE": "101", "SITEADDR": "1 MAIN ST", **worth, "wkb": LOT.wkb},
            {"TLID": "1N1E01AA00200", "PROP_CODE": "910", "SITEADDR": None, **worth, "wkb": BEHIND.wkb},
            {"TLID": "1N1E01AAROW", "PROP_CODE": "", "SITEADDR": None, **zero, "wkb": box(0, -60, 100, 0).wkb},
        ]
    ).to_parquet(tmp_path / "lots.parquet")
    pd.DataFrame(
        [
            {"name": "Main", "ftype": "ST", "type": 1500, "wkb": LineString([(0, -30), (100, -30)]).wkb},
            {"name": None, "ftype": None, "type": 1600, "wkb": LineString([(0, 110), (100, 110)]).wkb},
        ]
    ).to_parquet(tmp_path / "streets.parquet")
    g = dg.load(tmp_path / "lots.parquet", tmp_path / "streets.parquet")
    assert len(g.polys) == 2 and list(g.nobodys) == [False, True]
    assert list(g.names) == ["MAIN"] and g.addresses == {"1N1E01AA00100": "1 MAIN ST"}


# --- the row and the screen ---------------------------------------------------------


def test_the_scan_marks_every_row(monkeypatch) -> None:
    ground = _ground([(BEHIND, False)], (MAIN, ("", "", 1800, 129.5)), {"L1": "1 MAIN ST"})
    monkeypatch.setattr(dg, "load", lambda *_: ground)
    monkeypatch.setattr(pl, "load", lambda *_: pl.Homes())
    row = {"TLID": "L1 ", "lot_wkb": LOT.wkb, "edges_json": json.dumps([SOUTH, NORTH]), "street_kind_json": None}
    rows = [dict(row), {**row, sh.ROW_KEY: ((FRONT, "hwy"),)}, {**row, "edges_json": json.dumps([SOUTH])}, {**row, "lot_wkb": None}]
    counts = og.mark(rows, None, None)
    assert counts == {"lot": 2, "lots": 2}
    assert rows[0][sh.ROW_KEY] == (((100.0, 100.0, 0.0, 100.0), og.MARK + dg.WORDS["lot"]),)
    assert rows[1][sh.ROW_KEY][0] == (FRONT, "hwy") and len(rows[1][sh.ROW_KEY]) == 2
    assert sh.ROW_KEY not in rows[2] and sh.ROW_KEY not in rows[3]
    assert "others_ground.mark(rows, fabric, roads, log)" in inspect.getsource(quadfit)


CYBER = ("CYBER", "CT", 1700, 113.9)


def _court(tlid="L1", homes=None, kinds=("street", "drive"), edges=(SOUTH, NORTH), way=CYBER) -> list[list]:
    """The lines barred on a lot with Cyber Ct's own tract to the north."""
    g = _ground([(BEHIND, True)], (MAIN, way))
    found = pl.courts(edges, list(kinds), tlid, g, homes or pl.Homes())
    return dg.barred(edges, list(kinds), LOT, "15015 SW MAIN ST", g, False, found)


def test_the_court_of_the_plat_next_door_takes_no_drive() -> None:
    """15015 SW Trenton Ct (FOLLOWUPS 622): Cyber Ct's own tract, a public street in front."""
    assert _court() == [[100, 100, 0, 100, "court"]]
    # Part of a line is no way out either: the court is barred whole.
    assert _court(edges=(SOUTH, [100, 100, 60, 100, "F"], [60, 100, 0, 100, "F"]), kinds=("street", "drive", "drive")) == [
        [100, 100, 60, 100, "court"], [60, 100, 0, 100, "court"]]


def test_a_court_of_the_lots_own_and_the_only_way_in_still_take_one() -> None:
    assert _court(homes=pl.Homes({"L1": "15020 SW CYBER CT"})) == []
    assert _court(homes=pl.Homes(plat={"L1": "P"}, on_plat={"P": {"15030 SW CYBER CT"}})) == []
    assert _court(homes=pl.Homes(shares=frozenset({"L1"}))) == []
    # Steph 2026-12-05, "Assume the right exists": no public street, or only 15 ft of one.
    assert _court(edges=(NORTH,), kinds=("drive",)) == []
    assert _court(kinds=("drive", "drive")) == []
    assert _court(edges=([0, 0, 15, 0, "F"], NORTH)) == []
    # A public street is nobody's court; a lane with no name is read off its ground.
    assert _court(kinds=("street", "street")) == []
    assert [b[4] for b in _court(way=("", "", 1800, 113.9))] == ["lane"]


def test_the_scan_marks_the_court(monkeypatch) -> None:
    monkeypatch.setattr(dg, "load", lambda *_: _ground([(BEHIND, True)], (MAIN, CYBER)))
    monkeypatch.setattr(pl, "load", lambda fabric, asked: pl.Homes({t.rstrip(): "15020 SW CYBER CT" for t in asked if t.startswith("L2")}))
    row = {"lot_wkb": LOT.wkb, "edges_json": json.dumps([SOUTH, NORTH]), "street_kind_json": json.dumps(["street", "drive"])}
    rows = [{"TLID": "L1 ", **row}, {"TLID": "L2 ", **row}]
    assert og.mark(rows, None, None) == {"court": 1, "lots": 1}
    assert rows[0][sh.ROW_KEY] == (((100.0, 100.0, 0.0, 100.0), og.MARK + dg.WORDS["court"]),) and sh.ROW_KEY not in rows[1]


OURS = ((FRONT, og.MARK + dg.WORDS["lane"]),)
THEIRS = ((SIDE, og.MARK + dg.WORDS["lane"]),)


def test_a_drive_onto_anothers_ground_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    s = _on(_plan(corpus, policies, lane_x=10, at=()), OURS)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert got.signed.triage is Triage.yellow and got.screening.triage is not Triage.red
    assert DRIVE_ON_OTHERS_GROUND in got.signed.reasons and STATE_HIGHWAY_DRIVEWAY not in got.signed.reasons
    flag = next(f for f in got.signed.flags if f.code == og.FLAG)
    assert "private lane with no name" in flag.source
    off = _on(s, THEIRS)
    assert quadfit.drive_spot_checked(off, off.lot) is off


def test_the_plan_is_drawn_again_on_the_other_street(corpus, policies, monkeypatch) -> None:  # noqa: F811
    by = drive_elsewhere.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
    monkeypatch.setattr(drive_elsewhere, "street_lets", lambda s, by: lambda mouth: True)
    monkeypatch.setattr(drive_elsewhere, "_streets", lambda s, by: [((FRONT,), True), ((SIDE,), True)])
    s = _on(_plan(corpus, policies, lane_x=10, at=()), OURS)
    assert quadfit.drive_spot_checked(s, s.lot).drive_held
    assert {og.FLAG, DRIVE_ON_OTHERS_GROUND} <= drive_elsewhere.DRIVE_HELD & court_spot.SPOT_READ
    assert og.FLAG in all_holds.ONE_HELD & all_holds.DRIVE_DRAWN
    assert not drive_elsewhere.stands(s, s.lot, by) and drive_elsewhere.worth_trying(s, s.lot, by)
    both = _on(s, OURS + THEIRS)
    assert not drive_elsewhere.worth_trying(both, both.lot, by)
    assert "state_highway.met(at, m)" in inspect.getsource(side_drive._first_sound)


def test_a_street_barred_in_part_is_still_somewhere_to_drive(corpus, policies, monkeypatch) -> None:  # noqa: F811
    by = drive_elsewhere.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
    monkeypatch.setattr(drive_elsewhere, "_streets", lambda s, by: [((FRONT,), True)])
    x1, y1, x2, y2 = FRONT
    part = (x1, y1, x1 + (x2 - x1) * 0.6, y1 + (y2 - y1) * 0.6)
    for at in ((), (((FRONT,), ds.CLEAR, (), None),)):
        s = _on(_plan(corpus, policies, lane_x=10, at=at), ((part, og.MARK + "x"),))
        assert drive_elsewhere.worth_trying(s, s.lot, by)
    assert sh.left_ft(((part, "x"),), FRONT) == pytest.approx(0.4 * LineString((FRONT[:2], FRONT[2:])).length, abs=2.1)
