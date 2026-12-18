"""The drawn parking court is held to the code's parking setback from the
street (``parking_street_setback_ft``; :func:`flats.ingest.quadfit.
court_setback_lines`).

The rel20 move-read found 1S2E17BD08000 (5417 SE 72nd Ave, Portland CM1, a
76 x 115 ft corner lot) GREEN with a 104 x 36 ft parallel court behind the
building ending 0.1 ft from the front lot line: the 76 ft street line, the
shorter, which 33.910 makes the front. PCC 33.266.120.C.2: "parking spaces are
not allowed within the first 10 feet from a front lot line, and on corner lots,
parking spaces are not allowed within the side street setback"
(``or/multnomah/portland/33.266/33.266.120.txt#L25-L26``). CM1's front setback
is 0, so the envelope did not keep the court off the line, and nothing else
read the ten feet against a court behind or beside the building: the number
sized only the court beside the building (:func:`flats.score.paper.side_court`).

The drawing now keeps every window whose court stands within the setback out
of its choice and its listings (:func:`flats.fit.draw._setback_bad`), and
:func:`flats.ingest.quadfit.court_in_front_yard` -- which every placement step
and :func:`flats.ingest.quadfit.court_yard_checked` read -- holds a plan whose
court still stands there out of GREEN (COURT_FRONT_YARD).
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from flats.encode.load import load_trusted
from flats.fit.draw import _box_segment_distance, _setback_bad, draw
from flats.fit.rectangle import Fitter
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest.quadfit import (
    COURT_STREET_SETBACK_TOL_FT,
    court_in_front_yard,
    court_setback_lines,
)

pytestmark = pytest.mark.unit

F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side

#: 1S2E17BD08000's shape: 76 ft along the north street (the front, the
#: shorter street line) and 115 ft along SE 72nd (the side street, east).
NORTH = (76.0, 115.0, 0.0, 115.0)
EAST = (76.0, 0.0, 76.0, 115.0)


def _edges(*spec) -> LotEdges:
    return LotEdges(
        Tier.corner,
        tuple(
            Edge(x1, y1, x2, y2, float(np.hypot(x2 - x1, y2 - y1)), 0.0, cls)
            for x1, y1, x2, y2, cls in spec
        ),
        (0.0, 90.0),
        76.0,
        1.0,
    )


CORNER = _edges(
    (*NORTH, F), (*EAST, SS), (76.0, 0.0, 0.0, 0.0, R), (0.0, 0.0, 0.0, 115.0, S)
)


def _ring(g):
    return [list(p) for p in g.exterior.coords]


#: The building along the side street at CM1's zero setbacks, its end on the
#: front lot line; the court on its west flank, 104 x 36.
BUILDING = shapely.box(40.0, 35.0, 76.0, 115.0)


def _court(gap_ft: float):
    """The 104 x 36 court, ``gap_ft`` off the front lot line."""
    top = 115.0 - gap_ft
    return shapely.box(0.0, top - 104.0, 36.0, top)


def _plan(rules, court, edges=CORNER):
    return SimpleNamespace(
        lot=SimpleNamespace(edges=edges, access=()),
        rules=rules,
        street_edges=None,
        drawing={"fits": True, "building": _ring(BUILDING), "court": _ring(court)},
    )


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def cm1(corpus):
    return corpus.resolve("or/multnomah/portland", "CM1")


def test_portland_cm1_holds_the_ten_feet_of_the_front_lot_line(cm1) -> None:
    assert cm1.get("parking_street_setback_ft") == 10
    assert cm1.get("parking_street_setback_front_only") is True
    assert cm1.get("setback_front_ft") == 0


def test_the_rel20_court_ending_at_the_front_lot_line_is_held(cm1) -> None:
    """1S2E17BD08000: the court beside the building ends 0.1 ft from the
    front lot line. Not between the building and any street, and not past
    any street's building line -- but inside C.2's first ten feet."""
    s = _plan(cm1, _court(0.1))
    assert court_setback_lines(s)[0] == (*NORTH, 10.0)
    assert court_in_front_yard(s)


def test_a_court_ten_feet_or_more_back_stands(cm1) -> None:
    assert not court_in_front_yard(_plan(cm1, _court(10.0)))
    assert not court_in_front_yard(_plan(cm1, _court(12.0)))
    # The drawing's rounding is slack, no more.
    assert not court_in_front_yard(_plan(cm1, _court(10.0 - COURT_STREET_SETBACK_TOL_FT / 2)))
    assert court_in_front_yard(_plan(cm1, _court(9.5)))


class _Rules(dict):
    """A zone's rules as :func:`court_setback_lines` reads them."""

    def __init__(self, *args, borrowed: str | None = None, **kw) -> None:
        super().__init__(*args, **kw)
        self.exempted: tuple[str, ...] = ()
        self.held = {} if borrowed is None else {
            "parking_street_setback_ft": SimpleNamespace(same_as=borrowed)
        }

    @property
    def values(self):  # the resolution's Resolved map, not dict.values
        return self.held


def test_a_place_without_the_key_is_unchanged() -> None:
    """No parking setback stated: no line, no hold, whatever the court."""
    s = _plan(_Rules({"setback_front_ft": 0}), _court(0.1))
    assert court_setback_lines(s) == ()
    assert not court_in_front_yard(s)


def test_an_exempted_setback_holds_nothing() -> None:
    rules = _Rules({"parking_street_setback_ft": 10})
    rules.exempted = ("parking_street_setback_ft",)
    assert court_setback_lines(_plan(rules, _court(0.1))) == ()


def test_the_corner_side_street_where_the_code_reaches_it() -> None:
    """A number stated of every street lot line ("from the right-of-way",
    West Linn 54.020(B)(3)(h)) reaches the side street too; one stated of the
    front lot line only (Portland, Canby 16.41) or as the building setback
    (``same_as``; Troutdale 9.095(D)) holds the side street to its own
    setback; a side street with none adds no line."""
    every = _Rules({"parking_street_setback_ft": 15, "setback_street_side_ft": 10})
    assert court_setback_lines(_plan(every, _court(20))) == ((*NORTH, 15.0), (*EAST, 15.0))
    front = _Rules(
        {
            "parking_street_setback_ft": 10,
            "parking_street_setback_front_only": True,
            "setback_street_side_ft": 7.5,
        }
    )
    assert court_setback_lines(_plan(front, _court(20))) == ((*NORTH, 10.0), (*EAST, 7.5))
    borrowed = _Rules(
        {"parking_street_setback_ft": 20, "setback_street_side_ft": 10},
        borrowed="setback_front_ft",
    )
    assert court_setback_lines(_plan(borrowed, _court(20))) == ((*NORTH, 20.0), (*EAST, 10.0))
    no_side = _Rules({"parking_street_setback_ft": 10, "parking_street_setback_front_only": True})
    no_side["setback_street_side_ft"] = 0
    assert court_setback_lines(_plan(no_side, _court(20))) == ((*NORTH, 10.0),)
    # No street-side number: the front's, as the envelope reads it
    # (Portland's commercial zones state one street lot line setback).
    one = _Rules(
        {
            "parking_street_setback_ft": 10,
            "parking_street_setback_front_only": True,
            "setback_front_ft": 5,
        }
    )
    assert court_setback_lines(_plan(one, _court(20))) == ((*NORTH, 10.0), (*EAST, 5.0))
    # Both unread under a front-only number: the number.
    unread = _Rules({"parking_street_setback_ft": 10, "parking_street_setback_front_only": True})
    assert court_setback_lines(_plan(unread, _court(20))) == ((*NORTH, 10.0), (*EAST, 10.0))



def test_the_side_street_takes_the_envelope_cut_where_one_was_made() -> None:
    """Under a front-only number the side street is held to the setback the
    envelope cut on that line: Portland's commercial zones state one street
    lot line number and a Map 130-1 off-corridor one, 0 in CM1."""
    from flats.geom.envelope import Setbacks

    front = _Rules({"parking_street_setback_ft": 10, "parking_street_setback_front_only": True})

    def cut(edges, setbacks):
        s = _plan(front, _court(20), edges=edges)
        s.envelope = SimpleNamespace(setbacks=setbacks)
        return court_setback_lines(s)

    assert cut(CORNER, Setbacks(front_ft=0.0, street_side_ft=5.0)) == (
        (*NORTH, 10.0),
        (*EAST, 5.0),
    )
    off = dataclasses.replace(
        CORNER,
        edges=tuple(
            dataclasses.replace(e, off_corridor=e.cls is SS) for e in CORNER.edges
        ),
    )
    assert cut(off, Setbacks(front_ft=4.0, street_off_corridor_ft=0.0)) == ((*NORTH, 10.0),)
    # An every-street number never reads the cut.
    every = _Rules({"parking_street_setback_ft": 15})
    s = _plan(every, _court(20))
    s.envelope = SimpleNamespace(setbacks=Setbacks(street_side_ft=5.0))
    assert court_setback_lines(s) == ((*NORTH, 15.0), (*EAST, 15.0))


def test_a_corner_the_plan_named_a_front_on_has_one_front() -> None:
    """Both street lines read as fronts until the plan names one
    (``Screened.front_deg``; Portland 33.910, the shortest street line):
    then the other is the side street, held to its own setback under a
    front-only number."""
    both = LotEdges(
        Tier.corner,
        (
            Edge(*NORTH, 76.0, 0.0, F),
            Edge(*EAST, 115.0, 90.0, F),
            Edge(76.0, 0.0, 0.0, 0.0, 76.0, 0.0, R),
            Edge(0.0, 0.0, 0.0, 115.0, 115.0, 90.0, S),
        ),
        (0.0, 90.0),
        191.0,
        1.0,
    )
    front = _Rules(
        {
            "parking_street_setback_ft": 10,
            "parking_street_setback_front_only": True,
            "setback_street_side_ft": 0,
        }
    )
    s = _plan(front, _court(20), edges=both)
    s.front_deg = None
    assert court_setback_lines(s) == ((*NORTH, 10.0), (*EAST, 10.0))
    s.front_deg = 0.0
    assert court_setback_lines(s) == ((*NORTH, 10.0),)
    s.front_deg = 90.0
    assert court_setback_lines(s) == ((*EAST, 10.0),)

def test_alleys_are_not_streets() -> None:
    alley = LotEdges(
        Tier.corner,
        (
            Edge(*NORTH, 76.0, 0.0, F),
            Edge(76.0, 0.0, 0.0, 0.0, 76.0, 0.0, R, alley=True),
        ),
        (0.0,),
        76.0,
        1.0,
    )
    every = _Rules({"parking_street_setback_ft": 15})
    assert court_setback_lines(_plan(every, _court(20), edges=alley)) == ((*NORTH, 15.0),)


# --- the drawing's search -------------------------------------------------------


def test_the_window_distance_is_the_shapely_distance() -> None:
    rng = np.random.default_rng(1217)
    for _ in range(400):
        x0, y0 = rng.uniform(-50, 100, 2)
        x1, y1 = x0 + rng.uniform(1, 60), y0 + rng.uniform(1, 60)
        px, py, qx, qy = rng.uniform(-80, 180, 4)
        if rng.random() < 0.1:
            qx = px  # a line square to the frame
        got = _box_segment_distance(
            np.array([x0]), np.array([y0]), np.array([x1]), np.array([y1]), px, py, qx, qy
        )[0]
        want = shapely.box(x0, y0, x1, y1).distance(shapely.LineString([(px, py), (qx, qy)]))
        assert got == pytest.approx(want, abs=1e-6)


def test_the_window_test_reads_what_the_drawing_test_reads() -> None:
    box = tuple(np.array([v]) for v in (0.0, 10.9, 36.0, 114.9))
    assert _setback_bad(box, np.array([[*NORTH, 10.0]]))[0]
    clear = tuple(np.array([v]) for v in (0.0, 1.0, 36.0, 105.0))
    assert not _setback_bad(clear, np.array([[*NORTH, 10.0]]))[0]


#: A 60 x 140 envelope, the street off its south end and a side street off
#: its east flank, 10 ft beyond it.
ENVELOPE = shapely.box(0, 0, 60, 140)
SOUTH = (0.0, -10.0, 60.0, -10.0)
SIDE = (70.0, -10.0, 70.0, 150.0)


def _fit():
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    return fitter, fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)


def _drawn(setback=(), listing=None):
    fitter, fit = _fit()
    return draw(
        fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
        court_beyond_ft=10.0, street=(SOUTH,), side_streets=(SIDE,), setback=setback,
        listing=listing,
    )


def _off(court, line) -> float:
    return court.distance(shapely.LineString([line[:2], line[2:4]]))


def test_the_drawing_stands_the_court_clear_of_the_setback_where_a_window_does() -> None:
    """The room is 48 ft across in a 60 ft envelope: a court 15 ft off the
    side street (5 ft past the envelope's own 10) has windows, and the
    drawing takes one; every window listed is clear."""
    plain = _drawn()
    assert plain is not None and plain.fits
    kept = _drawn(setback=((*SIDE, 15.0),))
    assert kept is not None and kept.fits
    assert _off(kept.court, SIDE) >= 15.0 - COURT_STREET_SETBACK_TOL_FT
    # The same distance from the street: only moved across.
    assert kept.building.bounds[1] == pytest.approx(plain.building.bounds[1])
    listed: list = []
    _drawn(setback=((*SIDE, 15.0),), listing=listed)
    assert listed
    fitter, fit = _fit()
    for where in listed:
        got = draw(
            fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
            court_beyond_ft=10.0, street=(SOUTH,), side_streets=(SIDE,), where=where,
        )
        assert _off(got.court, SIDE) >= 15.0 - COURT_STREET_SETBACK_TOL_FT


def test_no_window_clears_a_setback_wider_than_the_room_leaves() -> None:
    """30 ft off the side street leaves 40 ft of the envelope's 60 for a
    48 ft court: no window clears it, the nearest is still drawn for the
    caller to read, and the listing holds nothing."""
    got = _drawn(setback=((*SIDE, 30.0),))
    assert got is not None and got.fits
    assert _off(got.court, SIDE) < 30.0 - COURT_STREET_SETBACK_TOL_FT
    listed: list = []
    _drawn(setback=((*SIDE, 30.0),), listing=listed)
    assert listed == []
