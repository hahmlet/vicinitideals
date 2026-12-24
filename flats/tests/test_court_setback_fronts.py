"""The court-setback hold on a corner's front, and only ever lowering
(court-setback-2: the rel20b move read of the court-setback hold).

Finding 1: a Portland corner whose alley runs with the LONGER street names no
front (:func:`flats.geom.corner.front_bearings`), so both street lines were
held at 33.266.120.C.2's 10 ft. The code's front is still the shortest street
line (33.910, ``or/multnomah/portland/33.910/33.910.030.txt#L537``), and the
hold now reads it (:func:`flats.geom.corner.code_fronts`).

Finding 2: where the owner may choose (``#L544``, equal lines), the court is
held only where it stands in the setback under every front on offer; a plan
the screen named one front on is screened again under the other, whole
(:func:`flats.ingest.quadfit.court_setback_settled`).

Findings 3 to 5: the redraw that searches for a clear court turned plans RED
on other checks, and raised others. The answer with the hold off is now the
ceiling: the redraw is kept only at the same colours, else the first answer
is held YELLOW on the court.

The lot shapes are the real ones (Multnomah taxlots, quadfit s1), moved to the
origin, their lines named as the screen names them.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from flats.encode.load import load_trusted
from flats.fit.draw import _setback_bad
from flats.geom.corner import code_fronts, front_bearings
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest import quadfit as q
from flats.ingest.quadfit import (
    court_in_street_setback,
    court_setback_lines,
    court_setback_readings,
)
from flats.score.flags import Colour

pytestmark = pytest.mark.unit

F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side


def _edges(spec, bearings) -> LotEdges:
    return LotEdges(
        Tier.corner,
        tuple(
            Edge(x1, y1, x2, y2, float(np.hypot(x2 - x1, y2 - y1)), b, cls, alley=alley)
            for x1, y1, x2, y2, b, cls, alley in spec
        ),
        bearings,
        200.0,
        1.0,
    )


#: 1N1E24BA  -00100: streets along the east line (139.6 ft) and the north line
#: (100 ft, the shorter: the front); the alley along the west line, running
#: with the LONGER street. The south line is an interior line.
ALLEY_CORNER = _edges(
    (
        (103.8, 139.5, 100.0, 0.0, 88.4, F, False),  # east street, 139.6 ft
        (100.0, 0.0, 0.0, 2.1, 178.8, R, False),  # south, interior
        (0.0, 2.1, 3.8, 141.6, 88.4, R, True),  # west, the alley
        (3.8, 141.6, 103.8, 139.5, 178.8, F, False),  # north street, 100 ft
    ),
    (88.4, 178.8),
)
EAST_24BA = (103.8, 139.5, 100.0, 0.0)
NORTH_24BA = (3.8, 141.6, 103.8, 139.5)

#: 1S2E02CC  -05700: 100 x 100, streets along the east line (100.0 ft) and
#: the south line (100.2 ft): equal within a foot, the owner's choice.
TIE_CORNER = _edges(
    (
        (2.4, 103.4, 102.4, 100.0, 178.1, R, False),  # north, interior
        (102.4, 100.0, 100.2, 0.0, 88.7, F, False),  # east street
        (100.2, 0.0, 0.0, 3.4, 178.1, F, False),  # south street
        (0.0, 3.4, 2.4, 103.4, 88.6, R, False),  # west, interior
    ),
    (178.1, 88.7),
)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def cm1(corpus):
    return corpus.resolve("or/multnomah/portland", "CM1")


def _plan(rules, edges, court, *, front_deg=None):
    return SimpleNamespace(
        lot=SimpleNamespace(edges=edges, access=()),
        rules=rules,
        street_edges=None,
        front_deg=front_deg,
        design=None,
        court=court,
    )


def _held(s) -> bool:
    return court_in_street_setback(s, s.court)


def test_the_front_only_places_name_the_shortest_street_line(corpus) -> None:
    """Portland (33.910), unincorporated Multnomah (39.2000, its Portland
    pockets hold C.2) and Canby (16.04.320) state the parking setback of the
    front lot line alone, and each makes a corner's front its shortest street
    line: the hold reads that line wherever the plan named none."""
    for layer, zone in (
        ("or/multnomah/portland", "CM1"),
        ("or/multnomah/_unincorporated", "R5"),
        ("or/clackamas/canby", "R-1"),
    ):
        got = corpus.resolve(layer, zone)
        assert got.get("front_lot_line_corner") == "shortest", (layer, zone)


def test_an_alley_corner_is_held_against_its_code_front_only(cm1) -> None:
    """Finding 1, 1N1E24BA  -00100: the screen names no front (the alley would
    turn from a rear into a side under the shortest line), but the hold reads
    33.910's front, the 100 ft north line, at 10 ft; the east street is the
    side street, held to CM1's street setback, 0."""
    assert cm1.get("front_lot_line_corner") == "shortest"
    assert front_bearings(ALLEY_CORNER, "shortest") == ()
    assert code_fronts(ALLEY_CORNER, "shortest") == (178.8,)
    # A court 2 ft off the east street and 30 ft back from the north line.
    beside = shapely.box(60.0, 20.0, 97.0, 108.0)
    s = _plan(cm1, ALLEY_CORNER, beside)
    assert court_setback_readings(s) == (((*NORTH_24BA, 10.0),),)
    assert not _held(s)
    # Inside the north line's first ten feet: held.
    near = shapely.box(20.0, 100.0, 60.0, 135.0)
    assert _held(_plan(cm1, ALLEY_CORNER, near))
    # Unread or ``both``: every street line a front, as before.
    both = q.court_setback_readings(_plan(_Rules(front_lot_line_corner="both"), ALLEY_CORNER, beside))
    assert both == (((*EAST_24BA, 10.0), (*NORTH_24BA, 10.0)),)


class _Rules(dict):
    """Portland's front-only 10 ft, with ``front_lot_line_corner`` as given."""

    def __init__(self, **kw) -> None:
        super().__init__(
            parking_street_setback_ft=10,
            parking_street_setback_front_only=True,
            setback_front_ft=0,
            **kw,
        )
        self.exempted: tuple[str, ...] = ()

    @property
    def values(self):
        return {}


def test_a_tie_corner_named_no_front_is_held_only_under_both_fronts(cm1) -> None:
    """Finding 2, 1S2E02CC  -05700 read with no front named: the owner may
    name either street. A court 3 ft off the east street but 40 ft off the
    south is clear with the south named the front; one in the corner, inside
    both lines' ten feet, is held whichever is named."""
    s = _plan(cm1, TIE_CORNER, shapely.box(60.0, 40.0, 97.0, 90.0))
    readings = court_setback_readings(s)
    assert len(readings) == 2
    assert not _held(s)
    corner = _plan(cm1, TIE_CORNER, shapely.box(70.0, 4.0, 97.0, 40.0))
    assert _held(corner)
    # Named: one front, as the plan was screened.
    named = _plan(cm1, TIE_CORNER, shapely.box(60.0, 40.0, 97.0, 90.0), front_deg=88.7)
    assert len(court_setback_readings(named)) == 1
    assert _held(named)
    # The drawing's rows carry the reading; the window test agrees.
    rows = np.array(court_setback_lines(s))
    assert rows.shape[1] == 6
    for box in (shapely.box(60.0, 40.0, 97.0, 90.0), shapely.box(70.0, 4.0, 97.0, 40.0)):
        boxed = tuple(np.array([v]) for v in box.bounds)
        assert bool(_setback_bad(boxed, rows)[0]) is _held(
            _plan(cm1, TIE_CORNER, box)
        )


# --- the settled answer: the hold only ever lowers ------------------------------


def _shot(name, colour, *, held=False, front=None, offer=()):
    return SimpleNamespace(
        name=name,
        design=SimpleNamespace(key="pod"),
        signed=SimpleNamespace(colour=colour),
        screening=SimpleNamespace(colour=colour),
        held=held,
        front_deg=front,
        offer=offer,
    )


G, Y, RD = Colour.green, Colour.yellow, Colour.red


@pytest.fixture
def settle(monkeypatch):
    """:func:`court_setback_settled` over a stub screen: ``answers`` maps
    (hold on?, front taken) to the plan that screen draws."""
    monkeypatch.setattr(q, "setback_held", lambda s: s.held)
    monkeypatch.setattr(q, "_fronts_on_offer", lambda lot, s: s.offer)
    monkeypatch.setattr(
        q, "_court_held", lambda s: _shot(s.name + "+hold", Y, held=True, front=s.front_deg, offer=s.offer)
    )

    def run_with(answers):
        calls: list[tuple] = []

        def run(designs):
            key = (q._COURT_SETBACK.get(), q._FRONT_TAKEN.get())
            calls.append(key)
            return [answers[key]]

        (got,) = q.court_setback_settled(SimpleNamespace(), [SimpleNamespace(key="pod")], run)
        return got, calls

    return run_with


def test_a_court_clear_of_the_setback_is_the_answer_without_the_hold(settle) -> None:
    got, calls = settle({(False, None): _shot("P", G)})
    assert got.name == "P" and calls == [(False, None)]


def test_a_red_plan_is_not_drawn_again(settle) -> None:
    """Finding 5's 1S2E07DD-06900 rose RED to YELLOW on the redraw: a RED
    plan is now the answer with the hold off, and is not drawn again."""
    got, calls = settle({(False, None): _shot("P", RD, held=False)})
    assert got.name == "P" and calls == [(False, None)]


def test_a_redraw_that_clears_the_court_keeps_the_green(settle) -> None:
    got, _ = settle({(False, None): _shot("P", G, held=True), (True, None): _shot("R", G)})
    assert got.name == "R"


def test_a_redraw_turned_red_leaves_the_yellow_of_the_hold(settle) -> None:
    """Findings 3 and 4 (1N1E06CD-18400 front max 40.65; the 30 Y->R): the
    redraw found no clear window and failed another check. The first plan
    is held YELLOW on the court, not RED."""
    green, _ = settle({(False, None): _shot("P", G, held=True), (True, None): _shot("R", RD)})
    assert green.name == "P+hold" and green.signed.colour is Y
    yellow, _ = settle({(False, None): _shot("P", Y, held=True), (True, None): _shot("R", RD)})
    assert yellow.name == "P+hold" and yellow.signed.colour is Y


def test_a_redraw_never_raises_a_colour(settle) -> None:
    """Finding 5's 1S2E15DD-02700: YELLOW on slope, the redraw moved the
    building onto flatter ground and read GREEN. Not taken: YELLOW, held."""
    got, _ = settle({(False, None): _shot("P", Y, held=True), (True, None): _shot("R", G)})
    assert got.name == "P+hold" and got.signed.colour is Y


def test_a_tie_corner_held_under_one_front_is_screened_under_the_other(settle) -> None:
    """Finding 2 (1S2E02CC-05700 and 31 more): held under the front the
    screen chose; under the other front, the whole plan screened again,
    its court sits by the side street and clears. GREEN, under one front."""
    got, calls = settle(
        {
            (False, None): _shot("A", G, held=True, front=88.7, offer=(178.1,)),
            (True, None): _shot("A-redrawn", Y, held=True, front=88.7, offer=(178.1,)),
            (False, 178.1): _shot("B", G, front=178.1),
        }
    )
    assert got.name == "B" and got.front_deg == 178.1
    assert (False, 178.1) in calls


def test_the_other_front_is_never_better_than_the_first_answer(settle) -> None:
    """The first answer with the hold off is the ceiling, the other front
    too: a plan YELLOW on something else under front A is not raised to
    GREEN by front B."""
    got, _ = settle(
        {
            (False, None): _shot("A", Y, held=True, front=88.7, offer=(178.1,)),
            (True, None): _shot("A-redrawn", Y, held=True, front=88.7, offer=(178.1,)),
            (False, 178.1): _shot("B", G, front=178.1),
        }
    )
    assert got.name == "A-redrawn" and got.signed.colour is Y


def test_the_hold_lowers_a_final_answer_without_screening_it_again(corpus) -> None:
    """:func:`flats.ingest.quadfit._court_held`: GREEN to YELLOW with the
    court's reason and flag; a RED reading is left as it is."""
    from flats.score.screen import COURT_FRONT_YARD
    from flats.tests.test_court_front_yard import _green_plan
    from flats.tests.test_quadfit_bridge import X0, Y0

    s, _ = _green_plan(corpus, shapely.box(X0 + 5, Y0 + 50, X0 + 41, Y0 + 80))
    assert s.signed.colour is Colour.green
    held = q._court_held(s)
    assert held.signed.colour is Colour.yellow and held.screening.colour is Colour.yellow
    assert COURT_FRONT_YARD in held.signed.reasons
    assert [f.code for f in held.signed.flags].count("PARKING-COURT-FRONT-YARD") == 1
    assert held.facts.court_front_yard
    assert q._court_held(held).signed.flags == held.signed.flags
