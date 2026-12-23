"""No GREEN rests on a drive onto a state highway (FOLLOWUPS 343).

OAR 734-051-4020 spaces a driveway on a state highway from the neighbours'
driveways, which no map holds, so 47 lots shown GREEN with their drawn drive
on Powell, Sandy, Lombard, Farmington and the like rested on nothing. A plan
whose every drive opens on one is YELLOW with the busy-road flag; a lot that
only touches one is left alone; never RED.
"""

from __future__ import annotations

import dataclasses
import json
import re

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import LineString  # noqa: E402

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.durham_apron import StreetNetwork  # noqa: E402
from flats.geom.edges import EdgeClass  # noqa: E402
from flats.ingest import court_spot, drive_elsewhere, quadfit, side_drive  # noqa: E402
from flats.ingest import state_highway as sh  # noqa: E402
from flats.rules.loader import CONFIG_ROOT  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import STATE_HIGHWAY_DRIVEWAY, Triage  # noqa: E402
from flats.tests.test_court_end import _box, _edge  # noqa: E402
from flats.tests.test_drive_spot import FRONT, SIDE, _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

DOCS = CONFIG_ROOT.parents[1] / "provenance" / "docs"
CONFIG = sh._config()
ON_FRONT = ((FRONT, "Mt. Hood (state highway 026)"),)
ON_SIDE = ((SIDE, "Mt. Hood (state highway 026)"),)


# --- the state's table ----------------------------------------------------------


def _cited(cite: str) -> str:
    path, at = cite.split("#")
    lines = (DOCS / path).read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for part in at.split(","):
        a, _, b = part.replace("L", "").partition("-")
        out += lines[int(a) - 1 : int(b or a)]
    return " ".join(" ".join(out).split())


def test_every_figure_is_the_printed_one() -> None:
    """Each table's rows, read off the stored bulletin."""

    def rows(cite: str) -> list[list[int | None]]:
        text = _cited(cite)
        got = []
        for head in ("55 (?:mph )?or(?: higher)?", "50(?: mph)?", "40 & 45(?: mph)?", "30 & 35(?: mph)?", "25 (?:& lower|mph &)"):
            m = re.search(rf"(?<![\d,]){head}((?: (?:[\d,]+|-)(?: feet)?)+)", text)
            assert m, (cite, head)
            got.append([None if x == "-" else int(x.replace(",", "")) for x in re.findall(r"[\d,]+|-", m[1])])
        return got

    for table in CONFIG["tables"]:
        printed = rows(table["quote"])
        if table["low_volume"]:
            # Region & District (rural and urban); Statewide rural; urban; UIC.
            urban, rural = (2, 1) if table["classes"] == ["Statewide"] else (0, 0)
        else:
            assert table["expressway_rural"] == [r[0] for r in printed]
            assert table["expressway_urban"] == [r[1] for r in printed]
            urban, rural = 3, 2
        assert table["urban"] == [r[urban] for r in printed]
        assert table["rural"] == [r[rural] for r in printed]
    figures = [f for t in CONFIG["tables"] for k in ("urban", "rural") for f in t[k]]
    assert min(figures) == CONFIG["least_ft"]
    assert "5000 or less" in _cited(CONFIG["low_volume_quote"])
    assert "greater than 5000" in _cited(CONFIG["low_volume_quote"])
    assert CONFIG["quote"] in _cited(CONFIG["rule"])
    assert "from the center of an existing or proposed private approach" in _cited(CONFIG["rule"])


@pytest.mark.parametrize(
    ("props", "want"),
    [
        ({"CLASS": "District", "SPEED": 30, "AADT": 23164}, (6, 350, 400)),
        ({"CLASS": "District", "SPEED": 30, "AADT": 5000}, (3, 250, 250)),
        ({"CLASS": "Statewide", "SPEED": 45, "AADT": 28526}, (4, 800, 990)),
        ({"CLASS": "Regional", "SPEED": 20, "AADT": 9000}, (5, 250, 450)),
        # An expressway takes Tables 4-6 whatever its traffic.
        ({"CLASS": "Statewide", "SPEED": 55, "AADT": 900, "EXPRESSWAY": True}, (4, 2640, 5280)),
        ({"CLASS": "Statewide", "SPEED": 35, "AADT": 9000, "EXPRESSWAY": True}, None),
        # A frontage road is an unclassified highway; a ramp of no class is unread.
        ({"CLASS": None, "RDWY_TYP": "frt", "SPEED": 25, "AADT": 1445}, (3, 150, 150)),
        ({"CLASS": None, "RDWY_TYP": "con", "SPEED": 25, "AADT": 1445}, None),
        ({"CLASS": "District", "SPEED": None, "AADT": 9000}, None),
        ({"CLASS": "District", "SPEED": 30, "AADT": None}, None),
        ({"CLASS": "Interstate", "SPEED": 65, "AADT": 90000}, None),
    ],
)
def test_the_table_a_stretch_is_read_by(props, want) -> None:
    assert sh.spacing_of(props, CONFIG) == want
    assert ("unread" in sh.words_of({"HWYNUMB": "026", **props}, CONFIG)) is (want is None)


# --- the inventory ----------------------------------------------------------------


def test_the_inventory_is_dated_and_holds_what_the_state_owns() -> None:
    from shapely.geometry import Point

    data = json.loads((CONFIG_ROOT.parent / "areas" / CONFIG["map"]).read_text(encoding="utf-8"))
    source = data["source"]
    assert source["fetched"] and all(x["url"] and x["processed"] for x in source["layers"].values())
    lines = shapely.union_all(sh.load().lines)

    def off(x: float, y: float) -> float:
        return lines.distance(Point(x, y))

    assert off(7663182, 674375) < 150  # SE Powell near 60th: the state's
    # Handed over, and another's on ODOT's ownership layer (mid-stretch):
    assert off(7669290, 679655) > 500  # 82nd Ave, "CITY - PORTLAND", mp 0 to 7.01
    assert off(7703463, 673338) > 500  # Powell Blvd, "CITY - GRESHAM", mp 0 to 4.109
    assert off(7696700, 691252) > 500  # Sandy Blvd, "CITY - GRESHAM", mp 0 to 1.808


# --- which street lines are on one ------------------------------------------------


def _read(lines, highways, streets):
    held = sh.Highways(tuple(highways), tuple(f"hwy {i}" for i in range(len(highways))))
    return sh.lines_of(lines, held, sh.class_map(held, StreetNetwork.build(streets, [f"ST {i}" for i in range(len(streets))])))


FRONT_ST = LineString(((-300, -30), (400, -30)))
SIDE_ST = LineString(((-30, -300), (-30, 400)))


def test_the_line_beside_the_highway_and_not_the_side_street() -> None:
    got = _read([FRONT, SIDE], [LineString(((-300, -34), (400, -34)))], [FRONT_ST, SIDE_ST])
    assert got == ((FRONT, "hwy 0"),)


def test_a_street_between_the_lot_and_the_highway_is_not_the_highway() -> None:
    # A city frontage road (Powell's own) with the highway 60 ft past it.
    assert _read([FRONT], [LineString(((-300, -90), (400, -90)))], [FRONT_ST]) == ()


def test_a_line_with_no_street_read_takes_the_highway_abreast_of_it() -> None:
    assert _read([FRONT], [LineString(((-300, -70), (400, -70)))], [SIDE_ST]) == ((FRONT, "hwy 0"),)
    assert _read([FRONT], [LineString(((-300, -90), (400, -90)))], [SIDE_ST]) == ()


def test_a_corner_piece_or_a_jog_takes_the_highway_it_joins() -> None:
    lines = [(0.0, 12.0, 12.0, 0.0), (12.0, 0.0, 100.0, 0.0), (100.0, 0.0, 100.0, 4.0), (0.0, 150.0, 0.0, 12.0)]
    got = _read(lines, [FRONT_ST], [FRONT_ST, SIDE_ST])
    assert [line for line, _ in got] == lines[:3]


def test_the_same_road_past_the_states_end_is_still_the_highway() -> None:
    """1S224CA01400: the state's ownership ends abreast of the lot; the line
    past it, over a 4 ft jog, is the same road. A side street is not."""
    lines = [(0.0, 0.0, 60.0, 0.0), (60.0, 0.0, 60.0, 4.0), (60.0, 4.0, 150.0, 4.0), (0.0, 150.0, 0.0, 0.0)]
    streets = [LineString(((-300, -30), (60, -30))), LineString(((60, -30), (400, -30))), SIDE_ST]
    got = _read(lines, [streets[1]], streets)
    assert [line for line, _ in got] == lines[:3]


def test_rows_are_marked_by_their_own_lines_and_their_second_readings() -> None:
    held = sh.Highways((FRONT_ST,), ("hwy",))
    network = StreetNetwork.build([FRONT_ST, SIDE_ST], ["A", "B"])
    side = [*SIDE, "F"]
    rows = [
        {"edges_json": json.dumps([[*FRONT, "F"], side])},
        {"edges_json": json.dumps([side]), "sans_drive_json": json.dumps({"k": {"edges": [[*FRONT, "F"]]}})},
        {"edges_json": json.dumps([side, [*FRONT, "S"]])},  # a side line is no street line
        {"edges_json": "[]"},
        {},
    ]
    assert sh.mark(rows, network, held) == 2
    assert [r.get(sh.ROW_KEY) for r in rows] == [((FRONT, "hwy"),), ((FRONT, "hwy"),), None, None, None]


def test_the_scan_marks_every_row_and_the_lot_carries_it() -> None:
    import inspect

    assert "state_highway.mark(rows, load_street_network(roads))" in inspect.getsource(quadfit)
    assert "state_highway_at=tuple(row.get(state_highway.ROW_KEY) or ())" in inspect.getsource(quadfit.lot_from_row)


# --- the screen -------------------------------------------------------------------


def _on(s, at):
    """``s``'s lot a corner, its west line a street too, with ``at`` on a highway."""
    sides = [(0, 0, 100, 0, EdgeClass.front), (100, 0, 100, 150, EdgeClass.side),
             (100, 150, 0, 150, EdgeClass.rear), (0, 150, 0, 0, EdgeClass.street_side)]
    edges = dataclasses.replace(s.lot.edges, edges=tuple(_edge(*e) for e in sides))
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges, state_highway_at=at))


def _held(s) -> bool:
    flags = [f for f in s.signed.flags if f.code == sh.FLAG]
    return (
        s.signed.triage is Triage.yellow
        and s.screening.triage is not Triage.red
        and STATE_HIGHWAY_DRIVEWAY in s.signed.reasons
        and len(flags) == 1
        and "Mt. Hood" in flags[0].source
    )


@pytest.mark.parametrize("at", [(), (((FRONT,), ds.CLEAR, (), None),)])
def test_a_drive_onto_a_highway_is_held_yellow(corpus, policies, at) -> None:  # noqa: F811
    """Where the city spaces drives and clears this one, and where none does."""
    s = _plan(corpus, policies, lane_x=10, at=at)
    assert quadfit.drive_spot_checked(s, s.lot) is s
    s = _on(s, ON_FRONT)
    assert _held(quadfit.drive_spot_checked(s, s.lot))


@pytest.mark.parametrize("at", [(), (((FRONT,), ds.CLEAR, (), None),)])
def test_a_lot_that_only_touches_a_highway_stays_green(corpus, policies, at) -> None:  # noqa: F811
    s = _on(_plan(corpus, policies, lane_x=10, at=at), ON_SIDE)
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_no_plan_drawn_beside_a_highway_is_held(corpus, policies) -> None:  # noqa: F811
    s = _on(_plan(corpus, policies, lane_x=10, at=(), drawn=False), ON_FRONT)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert got.signed.triage is Triage.yellow and STATE_HIGHWAY_DRIVEWAY in got.signed.reasons


def test_the_drive_shown_is_the_one_read(corpus, policies) -> None:  # noqa: F811
    """The strip's route, the drive the row draws, runs out on the highway."""
    s = _on(_plan(corpus, policies, lane_x=10, at=()), ON_SIDE)
    route = {"building": s.drawing["building"], "drive": _box(shapely.box(0, 30, 20, 42))}
    s = dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})
    assert _held(quadfit.drive_spot_checked(s, s.lot))


def test_one_drive_must_clear_the_spacing_and_the_highway(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """A court fed out either end: one end clears the city's spacing on the
    highway, the other is off the highway too near a corner. Neither stands."""
    at = (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.CLEAR, ((0.0, 150.0),), None))
    s = _on(_plan(corpus, policies, lane_x=10, at=at), ON_FRONT)
    south, west = shapely.box(10, 0, 22, 20), shapely.box(0, 80, 20, 92)
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: (south, west))
    assert _held(quadfit.drive_spot_checked(s, s.lot))
    at = (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.CLEAR, (), None))
    s = _on(_plan(corpus, policies, lane_x=10, at=at), ON_FRONT)
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_a_fact_every_answer_to_which_stops_at_the_highway_says_so(corpus, policies) -> None:  # noqa: F811
    """1S2E11BD  -02100: both answers to an unread fact stop at the highway,
    so the fact holds the row YELLOW, and the highway is still named."""
    fact = flag_plan.Flag("FACT-ABUTS-NONRESIDENTIAL-ZONE", flag_plan.LOT, "", source=sorted(quadfit._BOUNDABLE)[0])

    def ask(x):
        return dataclasses.replace(x, triage=Triage.yellow, flags=(*x.flags, fact))

    s = _on(_plan(corpus, policies, lane_x=10, at=()), ON_FRONT)
    s = dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))
    assert not quadfit._shown_green(s) and quadfit._green_once_bounded(s)
    assert _held(quadfit.drive_spot_checked(s, s.lot))
    # Too near a corner on the highway: the city's own hold is named (1N2E24DD  -00602).
    near = _on(s, ON_FRONT)
    near = dataclasses.replace(near, lot=dataclasses.replace(near.lot, driveway_spacing_at=(((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)))
    assert quadfit.DRIVE_SPOT in {f.code for f in quadfit.drive_spot_checked(near, near.lot).signed.flags}
    off = dataclasses.replace(s, lot=dataclasses.replace(s.lot, state_highway_at=()))
    assert quadfit.drive_spot_checked(off, off.lot) is off


def test_the_citys_own_hold_is_said_first(corpus, policies) -> None:  # noqa: F811
    s = _on(_plan(corpus, policies, lane_x=10, at=(((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)), ON_FRONT)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert got.signed.triage is Triage.yellow
    assert {f.code for f in got.signed.flags} >= {quadfit.DRIVE_SPOT} and STATE_HIGHWAY_DRIVEWAY not in got.signed.reasons


def test_a_mouth_that_brushes_the_corner_is_on_its_own_street() -> None:
    assert sh.met(ON_FRONT, LineString(((0, 0), (0, 20)))) is None
    assert sh.met(ON_FRONT, LineString(((50, 0.5), (62, 0.5))))
    assert sh.met((), LineString(((50, 0), (62, 0)))) is None


def test_the_searches_read_it() -> None:
    import inspect

    assert {"STATE_HIGHWAY_DRIVEWAY", sh.FLAG} <= court_spot.SPOT_READ
    assert "state_highway.met(at, m)" in inspect.getsource(side_drive._first_sound)


@pytest.mark.parametrize("at", [(), (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.CLEAR, (), None))])
def test_another_drive_may_be_looked_for(corpus, policies, at, monkeypatch) -> None:  # noqa: F811
    """A plan held at the highway is one :mod:`drive_elsewhere` searches,
    where a street off the highway is left for it."""
    by = drive_elsewhere.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
    monkeypatch.setattr(drive_elsewhere, "street_lets", lambda s, by: lambda mouth: True)
    monkeypatch.setattr(drive_elsewhere, "_streets", lambda s, by: [((FRONT,), True), ((SIDE,), True)])
    s = _on(_plan(corpus, policies, lane_x=10, at=at), ON_FRONT)
    held = quadfit.drive_spot_checked(s, s.lot)
    assert held.drive_held and {sh.FLAG, STATE_HIGHWAY_DRIVEWAY} <= drive_elsewhere.DRIVE_HELD
    assert not drive_elsewhere.stands(s, s.lot, by)
    assert drive_elsewhere.worth_trying(s, s.lot, by)
    both = _on(s, ON_FRONT + ON_SIDE)
    assert not drive_elsewhere.worth_trying(both, both.lot, by)
    off = _on(s, ON_SIDE)
    assert drive_elsewhere.stands(off, off.lot, by)
