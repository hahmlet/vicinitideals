"""Doors that face a street from across the lot's own yard (FOLLOWUPS 367).

The drawn-door hold wants the door wall within 20 ft of the building's nearest
reach to any street (``DOOR_STREET_REACH_FT``), a figure of our own. The codes
that take the state's Large Cities Model Code entrance text print an angle and
no distance, so there a corner building end-on to one street, its doors looking
across its own yard at the other, meets them (:mod:`flats.geom.door_far`;
rulings.yaml 2026-12-23-doors-face-a-street-across-their-own-yard).

W02, 12E29CC10100 (unincorporated Clackamas R10, ZDO 845.02(B)): the pod
stands end-on to Queen Rd, 18 ft off it, its 80 ft wall 43 ft off Linwood Ave
with nothing but the lot's yard between.
"""

from __future__ import annotations

import dataclasses
import math
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import shapely
import yaml
from shapely import affinity

from flats.designs.model import Plat
from flats.geom import door_far
from flats.geom.edges import EdgeClass, bearing_deg
from flats.ingest import far_doors
from flats.ingest.quadfit import (
    _BAND_FT,
    DOOR_LINE_MIN_FT,
    _doors_face_a_street,
    drawn_door_turned,
    drawn_doors_far,
    entrance_drawn_checked,
    lot_edges,
)
from flats.score import flags as flag_plan
from flats.score.paper import door_limit, drawn_door_limit
from flats.score.screen import Triage
from flats.tests.test_court_front_yard import _green_plan, corpus  # noqa: F401

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "flats/provenance/docs"
RULING = "2026-12-23-doors-face-a-street-across-their-own-yard"

#: W02 as screened in rel28b (feet, moved to its own corner).
X, Y = 7663500.0, 656000.0
W02_LOT = [(17.75, 198.15), (112.7, 195.18), (107.1, 17.27), (7.48, 20.38)]
W02_POD = [(81.3, 116.1), (56.3, 117.6), (51.7, 37.7), (76.7, 36.3), (81.3, 116.1)]
W02_COURT = [(95.0, 162.4), (59.1, 164.5), (56.3, 117.6), (92.3, 115.5), (95.0, 162.4)]
QUEEN = (107.1, 17.27, 7.48, 20.38)
LINWOOD = (7.48, 20.38, 17.75, 198.15)


def _pts(line):
    return ((line[0], line[1]), (line[2], line[3]))


def _far(drawing, *, lines=(QUEEN, LINWOOD), lot=W02_LOT, angle=45.0, streets=(QUEEN, LINWOOD)) -> bool:
    return door_far.faces(
        drawing, streets, [_pts(ln) for ln in lines], shapely.Polygon(lot),
        angle, DOOR_LINE_MIN_FT, _BAND_FT,
    )


# --- the sections -----------------------------------------------------------------


def _said(ref: str) -> str:
    path, _, spans = ref.partition("#")
    lines = (DOCS / path).read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for span in spans.split(","):
        a, _, b = span.replace("L", "").partition("-")
        out += lines[int(a) - 1 : int(b or a)]
    return " ".join(" ".join(out).split())


@pytest.mark.parametrize("section", door_far.sections(), ids=lambda s: s.name)
def test_each_section_prints_an_angle_and_no_distance_from_the_street(section) -> None:
    # The printed angle is on the angle's own line, and what the entry says
    # the code says is on the lines it names.
    assert re.search(r"\b(45|forty-five)\b", _said(section.angle), re.I)
    assert " ".join(section.says.split()) in _said(section.choice)
    # Every distance in the entrance text is the door's place along the wall
    # (8 ft; Beaverton 10), never one from the street.
    said = _said(section.choice)
    assert not re.search(r"(feet|ft)\s+(of|from)\s+(the|a|any)\s+(street|front|property)\b", said, re.I)


def test_portland_defines_street_facing_by_the_angle_alone() -> None:
    assert (
        "at an angle of 45 degrees or less from a street lot line"
        in _said("or/multnomah/portland/33.910/33.910.030.txt#L957")
    )
    assert "The longest wall that faces a street" in _said(
        "or/multnomah/portland/33.910/33.910.030.txt#L480"
    )


REACHED = [
    ("or/multnomah/portland", "R5"),
    ("or/multnomah/portland", "CM2"),
    ("or/multnomah/portland", "EX"),
    ("or/multnomah/_unincorporated", "R7"),
    ("or/washington/_unincorporated", "R-5"),
    ("or/clackamas/_unincorporated", "R10"),
    ("or/washington/beaverton", "RMB"),
    ("or/washington/hillsboro", "R-7"),
    ("or/clackamas/oregon-city", "R-6"),
    ("or/washington/forest-grove", "R-7"),
    ("or/clackamas/milwaukie", "R-MD"),
    ("or/multnomah/troutdale", "MDR"),
]
#: The code names the street, prints no angle, or says "adjacent".
NOT_REACHED = [
    ("or/multnomah/portland", "RM1"),  # 33.120.231.B.3: the transit street
    ("or/multnomah/portland", "RM2"),
    ("or/multnomah/fairview", "RM"),  # 19.13.060: faces and is adjacent
    ("or/multnomah/gresham", "LDR-5"),  # 7.0420: the front lot line
    ("or/washington/beaverton", "RC-BC"),  # Downtown S9: primary frontage
    ("or/clackamas/milwaukie", "DMU"),  # 19.508.4
    ("or/washington/_unincorporated", "TO:R24-40"),  # 431-5.2 B(2): no angle
    ("or/washington/_unincorporated", "NMU"),
]


@pytest.mark.parametrize(("layer", "zone"), REACHED)
def test_the_zones_whose_code_prints_no_distance_are_reached(corpus, layer, zone) -> None:  # noqa: F811
    assert door_far.reached(corpus.resolve(layer, zone))


@pytest.mark.parametrize(("layer", "zone"), NOT_REACHED)
def test_a_zone_whose_code_names_the_street_or_prints_no_angle_is_not(corpus, layer, zone) -> None:  # noqa: F811
    assert not door_far.reached(corpus.resolve(layer, zone))


def test_every_section_reaches_a_zone(corpus) -> None:  # noqa: F811
    """A section whose citation moves in a jurisdiction file would go quiet
    (the hold stays): this says so."""
    got = set()
    for layer_id, layer in corpus.layers.items():
        for zone in layer.zones:
            rules = corpus.resolve(layer_id, zone)
            if door_far.reached(rules):
                got.add(rules.values["entrance_faces_street"].prov.quote)
    assert got == {s.faces for s in door_far.sections()}


# --- the geometry -------------------------------------------------------------------


def test_w02_faces_linwood_across_its_own_yard() -> None:
    plan = {"building": W02_POD, "court": W02_COURT, "lane": None}
    # The nearer reading never credits it: 43 ft against 18 + 20.
    assert not _doors_face_a_street(W02_POD, 80.0, (QUEEN, LINWOOD), 45.0)
    assert _far(plan)
    # Only Queen Rd a street: it lies off the building's end, not in front.
    assert not _far(plan, lines=(QUEEN,), streets=(QUEEN,))


def test_nothing_drawn_may_stand_between_the_doors_and_the_street() -> None:
    between = [(20.0, 60.0), (45.0, 60.0), (45.0, 100.0), (20.0, 100.0), (20.0, 60.0)]
    assert not _far({"building": W02_POD, "court": between, "lane": None})
    assert not _far({"building": W02_POD, "court": W02_COURT, "lane": between})


def test_another_owners_land_between_is_not_the_lots_yard() -> None:
    # The same street with a 10 ft strip of other land along it.
    cut = [(27.75, 198.15), (112.7, 195.18), (107.1, 17.27), (17.48, 20.1)]
    assert not _far({"building": W02_POD, "court": W02_COURT}, lot=cut)


def test_the_front_wall_is_the_one_read_not_either_long_wall() -> None:
    # Queen Rd runs along the building's far side: the wall nearest a street
    # line is the other one, so the doors and their steps stand there.
    east = (100.0, 30.0, 104.0, 120.0)
    assert not _far({"building": W02_POD, "court": W02_COURT}, lines=(LINWOOD,), streets=(LINWOOD, east))


def test_a_street_the_wall_only_lines_up_with_is_not_faced() -> None:
    # Parallel to the wall but past the building's end: under 20 ft of it
    # lies straight out in front.
    short = (12.3, 103.0, 17.75, 198.15)
    assert not _far({"building": W02_POD, "court": None}, lines=(short,))
    assert _far({"building": W02_POD, "court": None}, lines=((10.9, 80.0, 17.75, 198.15),))


def test_a_wall_past_the_printed_angle_is_not_facing() -> None:
    turned = shapely.Polygon(W02_POD)
    lot = [(-300, -300), (400, -300), (400, 400), (-300, 400)]
    for deg, faces in ((44.0, True), (46.0, False)):
        ring = list(affinity.rotate(turned, deg, origin="centroid").exterior.coords)
        # Its front wall named by Linwood Ave alone, long enough to be in
        # front of the wall however it turns.
        street = (-8.0, -248.0, 25.0, 323.0)
        got = _far({"building": ring, "court": None}, lines=(street,), streets=(street,), lot=lot)
        assert got is faces, deg


# --- the hold ------------------------------------------------------------------------


def _corner(s, rules, kinds=("street", "street"), quotes=True):
    """``s`` stood on W02 with the entrance rule ``rules`` resolves."""
    row = {
        "TLID": "12E29CC10100",
        "jurisdiction": "clackamas_unincorporated",
        "edges_json": str(
            [
                [X + 17.75, Y + 198.15, X + 112.7, Y + 195.18, "R"],
                [X + 112.7, Y + 195.18, X + 107.1, Y + 17.27, "R"],
                [X + 107.1, Y + 17.27, X + 7.48, Y + 20.38, "F"],
                [X + 7.48, Y + 20.38, X + 17.75, Y + 198.15, "F"],
            ]
        ).replace("'", '"'),
        "front_bearings_json": "[86.69, 178.21]",
        "street_kind_json": f'[null, null, "{kinds[0]}", "{kinds[1]}"]',
    }
    edges = lot_edges(row, None, (), {"or/clackamas/_unincorporated": SimpleNamespace(private_drives=None, neighbours={})})
    lot = dataclasses.replace(
        s.lot, edges=edges, front_bearings=edges.front_bearings,
        lot_geom=shapely.Polygon([(X + x, Y + y) for x, y in W02_LOT]),
    )
    fields = ("entrance_faces_street", "entrance_angle_max_deg")
    values = {**s.rules.values, **{f: rules.values[f] for f in fields if f in rules.values}}
    move = lambda ring: [[X + x, Y + y] for x, y in ring]  # noqa: E731
    design = s.design.model_copy(
        update={
            "door_face": "width",
            "footprint": s.design.footprint.model_copy(update={"width_ft": 80.0, "depth_ft": 25.0}),
        }
    )
    return dataclasses.replace(
        s, lot=lot, front_deg=None, design=design, rules=dataclasses.replace(s.rules, values=values),
        drawing={"fits": True, "building": move(W02_POD), "court": move(W02_COURT), "lane": None},
    )


def test_w02_is_no_longer_held_on_the_doors(corpus, monkeypatch) -> None:  # noqa: F811
    # The county's text until 2026-12-31: any street serves. Its 2027 text names
    # the nearest (flats/config/door_nearest.yaml), so the day is fixed here.
    monkeypatch.setenv("FLATS_LAW_ON", "2026-12-31")
    s, policy = _green_plan(corpus, shapely.box(0, 0, 1, 1))
    w02 = _corner(s, corpus.resolve("or/clackamas/_unincorporated", "R10"))
    # The searches' own reading is unchanged: they still want a nearer spot.
    assert drawn_door_turned(w02)
    assert drawn_doors_far(w02)
    assert w02.screening.triage is Triage.green
    # Held on the first screen, as every search asks; on the second look not.
    assert entrance_drawn_checked(w02, policy=policy, relief=None).facts.entrance_drawn_turned
    again = dataclasses.replace(w02, lot=far_doors.allowed(w02.lot))
    assert entrance_drawn_checked(again, policy=policy, relief=None) is again


def test_w02_is_held_again_under_the_2027_text(corpus, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setenv("FLATS_LAW_ON", "2027-01-01")
    s, policy = _green_plan(corpus, shapely.box(0, 0, 1, 1))
    w02 = _corner(s, corpus.resolve("or/clackamas/_unincorporated", "R10"))
    assert drawn_door_turned(w02) and not drawn_doors_far(w02)
    again = dataclasses.replace(w02, lot=far_doors.allowed(w02.lot))
    out = entrance_drawn_checked(again, policy=policy, relief=None)
    assert out.facts.entrance_drawn_turned
    assert out.screening.triage not in (Triage.green, Triage.red)


def test_the_hold_stays_where_the_code_names_the_street(corpus) -> None:  # noqa: F811
    s, policy = _green_plan(corpus, shapely.box(0, 0, 1, 1))
    held = _corner(s, corpus.resolve("or/multnomah/portland", "RM2"))
    assert not drawn_doors_far(held)
    held = dataclasses.replace(held, lot=far_doors.allowed(held.lot))
    out = entrance_drawn_checked(held, policy=policy, relief=None)
    assert out.facts.entrance_drawn_turned
    assert out.screening.triage not in (Triage.green, Triage.red)


def test_the_hold_stays_where_the_far_street_is_not_public(corpus) -> None:  # noqa: F811
    # Portland 33.110.230.B.3: with a private and a public street, the public
    # one governs. No private road is credited from across a yard anywhere.
    s, _ = _green_plan(corpus, shapely.box(0, 0, 1, 1))
    rules = corpus.resolve("or/multnomah/portland", "R5")
    assert drawn_doors_far(_corner(s, rules))
    assert not drawn_doors_far(_corner(s, rules, kinds=("street", "private")))


def test_a_side_door_fit_is_left_to_its_own_ruling(corpus) -> None:  # noqa: F811
    # rulings.yaml 2026-11-10-side-door-fit-yellow.
    s, _ = _green_plan(corpus, shapely.box(0, 0, 1, 1))
    w02 = _corner(s, corpus.resolve("or/clackamas/_unincorporated", "R10"))
    side = dataclasses.replace(
        w02, lot=dataclasses.replace(w02.lot, facts=dataclasses.replace(w02.lot.facts, entrance_side_fit=(40.0, 80.0)))
    )
    assert not drawn_doors_far(side)


# --- the second look -------------------------------------------------------------------


def _view(*codes, green=False):
    reg = flag_plan.registry()
    return SimpleNamespace(
        reasons=(), binds=(), flags=tuple(SimpleNamespace(code=c, severity=None) for c in codes),
        colour=flag_plan.Colour.green if green else flag_plan.Colour.yellow, reg=reg,
    )


@pytest.fixture()
def plain_holds(monkeypatch):
    """Every flag of a view a hold: only the choice between answers is under test."""
    monkeypatch.setattr(far_doors, "held", lambda x: frozenset(f.code for f in x.flags))
    monkeypatch.setattr(far_doors.door_far, "reached", lambda rules: rules == "printed angle")


def _answer(*codes, green=False, rules="printed angle"):
    return SimpleNamespace(signed=_view(*codes, green=green), screening=_view(*codes, green=green), rules=rules)


@dataclasses.dataclass(frozen=True)
class _Lot:
    second: object = None
    doors_far: bool = False


def _screened(first, other):
    asked = []

    def run(lot, designs):
        asked.append(lot.doors_far)
        return [other if lot.doors_far else first]

    (got,) = far_doors.screened(_Lot(), ["pod"], run)
    return got, asked


def test_a_lot_not_held_on_its_doors_is_never_read_again(plain_holds) -> None:
    # 1S2E06AB  -01500 and 1S1E07DC  -06100: GREEN on another plan, and lost
    # when the far doors were read inside the screen.
    for first in (_answer(green=True), _answer("SLOPE-GRADE"), _answer("ENTRANCE-DRAWN", rules="names the street")):
        got, asked = _screened(first, _answer("FOUNDATION-NEAR-CAP"))
        assert got is first and asked == [False]


def test_the_second_answer_is_kept_only_where_it_is_better(plain_holds) -> None:
    first = _answer("ENTRANCE-DRAWN", "SLOPE-GRADE")
    for other, kept in (
        (_answer(green=True), True),
        (_answer("SLOPE-GRADE"), True),
        (_answer("ENTRANCE-DRAWN", "SLOPE-GRADE"), False),
        (_answer("FOUNDATION-NEAR-CAP"), False),
    ):
        got, asked = _screened(first, other)
        assert (got is other) is kept and asked == [False, True]


def test_both_readings_of_a_doubtful_lot_are_read_with_far_doors() -> None:
    lot = far_doors.allowed(_Lot(second=_Lot()))
    assert lot.doors_far and lot.second.doors_far


def test_the_ruling_is_registered() -> None:
    raw = yaml.safe_load((ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))
    got = [r for r in raw if r.get("id") == RULING]
    assert len(got) == 1 and "COORDINATOR CALL" in got[0]["ruling"]
    assert "flats/geom/door_far.py" in got[0]["encoded_in"]


# -- 20 ft of street ahead of any wall, near or far -----------------------------

NEAR_RULING = "2026-12-23-a-door-wall-has-20-ft-of-street-ahead-of-it"


def test_portland_asks_the_door_to_face_the_street() -> None:
    said = _said("or/multnomah/portland/33.110/33.110.230.txt#L15-L24")
    assert "Face the street" in said and "45 degrees from the street" in said


def test_a_near_wall_needs_20_ft_of_street_ahead_of_it() -> None:
    # An 80 by 25 building, its long wall 10 ft off the street line y = 0.
    ring = [(0.0, 10.0), (80.0, 10.0), (80.0, 35.0), (0.0, 35.0), (0.0, 10.0)]

    def faced(*lines, at=ring):
        return _doors_face_a_street(at, 80.0, lines, 45.0)

    assert faced((-20.0, 0.0, 100.0, 0.0))
    assert faced((0.0, 0.0, 20.0, 0.0)) and not faced((0.0, 0.0, 19.0, 0.0))
    # Two pieces of one street add up.
    assert faced((-30.0, 0.0, 12.0, 0.0), (12.0, 0.0, 21.0, 0.0))
    # Building end-on to one street, 8 ft off it: a short piece at the rounded
    # corner is in reach and the street it runs on into is 32 ft ahead.
    side = (-8.0, 60.0, -8.0, 5.0)
    corner = (-8.0, 5.0, -2.0, -9.0), (-2.0, -9.0, 12.0, -22.0)
    assert faced(side, *corner, (12.0, -22.0, 200.0, -24.0))
    # The same street not joined to it is past the reach, and the piece in
    # reach alone is too short.
    assert not faced(side, *corner, (20.0, -22.0, 200.0, -24.0))
    assert not faced(side, *corner)
    # A street beside the wall's end, or running on past the corner, is not
    # ahead of it, however long it is.
    assert not faced((80.0, 0.0, 200.0, 0.0)) and not faced((70.0, 0.0, 200.0, 0.0))
    # A street running off at 40 degrees counts by the wall it stands before,
    # not by its own length: 24 ft of it is ahead of 18 ft of the wall.
    assert not faced((-10.0, 0.0, 18.0, -23.5)) and faced((-10.0, 0.0, 22.0, -26.9))
    # A wall drawn on its street line still faces it.
    assert faced((0.0, 10.0, 80.0, 10.0))


def test_a_curve_off_the_walls_corner_is_not_a_street_ahead_of_it() -> None:
    # 1S204BA00103 (Hillsboro R-7, CDC 12.50.710.C.1.b) as drawn: 39th Ave
    # curves past the building's end, 23 ft of it ahead of 16 ft of the wall.
    ring = [(79.7, 31.9), (0.0, 24.9), (2.1, 0.0), (81.8, 7.0), (79.7, 31.9)]
    bend = [(-24.7, -27.6), (-22.9, 16.6), (-17.0, 41.8), (-5.4, 64.9), (11.3, 84.6)]
    assert not _doors_face_a_street(ring, 80.0, [(-24.7, -27.6, -22.9, 16.6)], 45.0, [bend], math.inf)
    seen = door_far.stretch_ahead(ring[:2], (40.9, 16.0), bend, 47.0, 0.0, _BAND_FT)
    assert seen is not None and seen.length > DOOR_LINE_MIN_FT


def test_the_near_wall_ruling_is_registered() -> None:
    raw = yaml.safe_load((ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))
    got = [r for r in raw if r.get("id") == NEAR_RULING]
    assert len(got) == 1 and "COORDINATOR CALL" in got[0]["ruling"]


#: Live GREEN lots of release 29 whose door walls look at a neighbour, as drawn
#: (feet, the building's corner at 0, 0), with the street lines they passed on.
LOOK_AT_A_NEIGHBOUR = {
    # Portland R10, 33.110.230.C: 47th Dr's bend lies behind the wall.
    "1S1E07DD  -01600": (
        [(69.7, 15.7), (19.5, 78.0), (0.0, 62.3), (50.2, 0.0)],
        [
            (95.3, -24.9, 73.2, -21.6),
            (73.2, -21.6, 28.5, -20.2),
            (-35.5, 105.5, -1.8, 132.7),
            (-1.8, 132.7, 12.9, 148.6),
        ],
    ),
    # Portland R7: a 25 ft street end past the building's own end.
    "1N2E27AA  -09100": (
        [(1.9, 80.6), (0.0, 0.7), (25.0, 0.0), (26.9, 80.0)],
        [(27.5, -40.1, 28.5, -15.1), (28.5, -15.1, -43.6, -13.3)],
    ),
    # Hillsboro MR-1, CDC 12.50: Walnut's stub starts 35 ft past the wall.
    "1S204AB01400": (
        [(3.0, 80.9), (0.0, 0.9), (25.0, 0.0), (28.0, 79.9)],
        [(71.7, -40.5, -47.5, -36.0), (-42.4, 116.1, -40.4, 172.2)],
    ),
    # Washington County R-6, CDC 430-84: the bulb ends 11 ft before the wall.
    "1S106AC12300": (
        [(0.8, 27.4), (0.0, 2.4), (80.0, 0.0), (80.7, 25.0)],
        [(103.5, 33.7, 100.8, -56.4), (-34.2, 32.8, -20.7, 39.0), (-20.7, 39.0, -10.0, 49.2)],
    ),
}


@pytest.mark.parametrize("tlid", LOOK_AT_A_NEIGHBOUR)
def test_doors_that_look_at_a_neighbour_do_not_face_the_street(tlid) -> None:
    ring, lines = LOOK_AT_A_NEIGHBOUR[tlid]
    assert not _doors_face_a_street(ring, 80.0, lines, 45.0)
    # The street carried on in front of the wall would do.
    (ax, ay), (bx, by) = max(
        ((ring[i], ring[(i + 1) % 4]) for i in range(4)),
        key=lambda w: (w[0][0] - w[1][0]) ** 2 + (w[0][1] - w[1][1]) ** 2,
    )
    assert _doors_face_a_street(ring, 80.0, [*lines, (ax, ay, bx, by)], 45.0)


@pytest.mark.parametrize(
    "cite, said",
    [
        ("or/washington/_unincorporated/cdc.430-84.middle-housing.txt#L156-L165", "street"),
        ("or/washington/hillsboro/cdc.12.50.700-920.design.txt#L40-L47", "street"),
    ],
)
def test_the_other_codes_ask_the_same_of_the_door(cite, said) -> None:
    assert said in _said(cite) and "45 degrees" in _said(cite)


def test_a_townhouse_row_slid_past_the_streets_end_is_held() -> None:
    # Townhouse lots keep the row's long side along the front, which is not in
    # front of it: read for street ahead of the wall, at any distance.
    rules = {"entrance_faces_street": "required", "entrance_angle_max_deg": 45, "orientation_constraint": "axis_required"}
    design = SimpleNamespace(door_face="width", plat=Plat.unit_lots, footprint=SimpleNamespace(width_ft=80.0))
    street = SimpleNamespace(
        x1=0.0, y1=0.0, x2=60.0, y2=0.0, bearing_deg=90.0, length_ft=60.0,
        door_street=True, public_road=True, alley=False, cls=EdgeClass.front,
    )

    def turned(x: float, y: float) -> bool:
        ring = [(x, y), (x + 80.0, y), (x + 80.0, y + 25.0), (x, y + 25.0), (x, y)]
        lot = SimpleNamespace(
            edges=SimpleNamespace(edges=(street,)), front_bearings=(90.0,),
            facts=SimpleNamespace(entrance_side_fit=None, end_door=False), lot_geom=shapely.box(-50.0, 0.0, 200.0, 300.0),
        )
        plan = SimpleNamespace(
            design=design, rules=rules, lot=lot, screened_on=None, front_deg=None,
            drawing={"fits": True, "building": ring},
        )
        return drawn_door_turned(plan)

    assert door_limit(rules, design) is None and drawn_door_limit(rules, design) == 45.0
    assert not turned(0.0, 20.0) and not turned(40.0, 20.0) and not turned(0.0, 150.0)
    assert turned(45.0, 20.0) and turned(70.0, 20.0)
    assert drawn_door_limit({**rules, "entrance_faces_street": "not_required"}, design) is None


# --- the ground between (FOLLOWUPS 531) -------------------------------------------

#: An 80 ft wall along y = 100 with the building north of it, and the street
#: along y = 0.
ROW = [(0.0, 100.0), (80.0, 100.0), (80.0, 125.0), (0.0, 125.0), (0.0, 100.0)]
SOUTH_ST = (-50.0, 0.0, 200.0, 0.0)


def _rect(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]


def _turned(court=None, *, row=True, lane=None, building=ROW, lines=(SOUTH_ST,), lot=None) -> bool:
    """Whether the plan is held on its doors, as a row of townhouse lots or as
    one building of four homes."""
    rules = {"entrance_faces_street": "required", "entrance_angle_max_deg": 45}
    if row:
        rules["orientation_constraint"] = "axis_required"
    design = SimpleNamespace(
        door_face="width", plat=Plat.unit_lots if row else Plat.one_lot, footprint=SimpleNamespace(width_ft=80.0)
    )
    edges = tuple(
        SimpleNamespace(
            x1=x1, y1=y1, x2=x2, y2=y2, bearing_deg=bearing_deg(x1, y1, x2, y2), length_ft=math.dist((x1, y1), (x2, y2)),
            door_street=True, public_road=True, alley=False, cls=EdgeClass.front,
        )
        for x1, y1, x2, y2 in lines
    )
    here = SimpleNamespace(
        edges=SimpleNamespace(edges=edges), front_bearings=(90.0,), facts=SimpleNamespace(entrance_side_fit=None, end_door=False),
        lot_geom=lot or shapely.box(-50.0, 0.0, 200.0, 300.0),
    )
    assert (door_limit(rules, design) is None) == row
    return drawn_door_turned(SimpleNamespace(
        design=design, rules=rules, lot=here, screened_on=None, front_deg=None,
        drawing={"fits": True, "building": building, "court": court, "lane": lane},
    ))


def test_a_row_across_its_own_parking_court_does_not_face_the_street() -> None:
    """1S135AD00100: a row of townhouse lots 58 ft off Pine St, its cars
    between. 1S213BA01800 and the rest of the eight are the same."""
    assert _turned(_rect(0, 40, 80, 100))
    assert not _turned(None)
    assert not _turned(_rect(0, 125, 80, 185))  # the court behind the row


def test_homes_whose_only_street_is_across_the_court_do_not_face_it() -> None:
    """1S113DB01400: the nearest street the doors may face is the one past the
    cars, so "20 ft more than the nearest" let it by."""
    for row in (True, False):
        assert _turned(_rect(0, 40, 80, 100), row=row)
    assert not _turned(None, row=False)


def test_a_court_before_part_of_the_wall_leaves_the_rest_of_it() -> None:
    assert not _turned(_rect(25, 40, 80, 100)) and _turned(_rect(15, 40, 80, 100))
    assert not _turned(_rect(25, 40, 80, 100), row=False) and _turned(_rect(15, 40, 80, 100), row=False)


def test_a_lane_across_the_front_within_reach_is_no_bar() -> None:
    """1N131DC00100, 1S2E01CC  -08800, 21E02BB02200: the drive crosses before
    the doors, as a front walk crosses any drive."""
    near = [(x, y - 80.0) for x, y in ROW]
    drive = _rect(-50, 5, 80, 15)
    assert not _turned(building=near, lane=drive, row=False)
    assert not _turned(building=near, lane=drive, lines=(SOUTH_ST, (-50.0, 0.0, -50.0, 300.0)))


def test_a_far_row_faces_the_street_across_its_own_open_yard() -> None:
    """1S3E09BB  -00900 (Division St) and 22E28CA00702: beside a street at
    the building's end, the doors look at the other over 100 ft of yard."""
    beside = (-10.0, 0.0, -10.0, 300.0)
    assert not _turned(lines=(SOUTH_ST, beside))
    assert _turned(lines=(SOUTH_ST, beside), lane=_rect(-10, 40, 90, 60))  # over the drive
    # Somebody else's ground before them.
    assert _turned(lines=(SOUTH_ST, beside), lot=shapely.box(-50, 0, 200, 300).difference(shapely.box(-50, 30, 200, 60)))


def test_a_frontage_that_bows_in_from_its_line_is_no_gap_in_the_yard() -> None:
    """22E28CA00702: 81 ft of a gentle curve read as one line, 1.3 ft out."""
    beside = (-10.0, 0.0, -10.0, 300.0)
    bowed = lambda ft: shapely.Polygon([(-50, 0), (40, ft), (200, 0), (200, 300), (-50, 300)])  # noqa: E731
    assert not _turned(lines=(SOUTH_ST, beside), lot=bowed(1.8))
    assert _turned(lines=(SOUTH_ST, beside), lot=bowed(6.0))
