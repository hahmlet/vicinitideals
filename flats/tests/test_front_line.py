"""The shortest street line, measured, is a corner lot's front (FOLLOWUPS 361).

Real lots (quadfit s4), moved to the origin. Until 2026-12-23 each street was
as long as the whole lot is along it, which named the longer street wherever
the lines slant, step, or run on behind a neighbour.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from flats.geom.corner import code_fronts, front_bearings, front_doubt, line_length
from flats.geom.edges import EdgeClass, LotEdges, Tier
from flats.geom.front_line import shortest, street_lines_ft
from flats.ingest import quadfit as qf
from flats.provenance.store import ProvenanceStore
from flats.tests.test_corner import corner_lot, edge
from flats.tests.test_corner_worse import _canby_corner, corpus, policies  # noqa: F401
from flats.tests.test_quadfit_bridge import pod

pytestmark = pytest.mark.unit

_CLS = {"F": EdgeClass.front, "R": EdgeClass.rear, "S": EdgeClass.side}


def _lot(bearings: tuple[float, float], *lines: tuple) -> LotEdges:
    return LotEdges(
        tier=Tier.corner,
        edges=tuple(edge(*line[:4], _CLS[line[4]], alley=len(line) > 5) for line in lines),
        front_bearings=bearings,
        frontage_ft=200.0,
        convexity=1.0,
    )


#: 22E28BD00800, Oregon City: 471 ft on one street, 354 on the slanted other.
SLANTED = _lot(
    (88.71, 37.94),
    (289.6, 0.0, 0.0, 9.2, "R"),
    (0.0, 9.2, 6.2, 255.6, "R"),
    (6.2, 255.6, 261.0, 461.1, "F"),
    (261.0, 461.1, 276.7, 466.7, "F"),
    (276.7, 466.7, 286.9, 464.5, "F"),
    (286.9, 464.5, 293.9, 459.9, "F"),
    (293.9, 459.9, 299.9, 451.3, "F"),
    (299.9, 451.3, 301.7, 443.1, "F"),
    (301.7, 443.1, 289.6, 0.0, "F"),
)
#: 1N2E27DD  -08500, Portland: 98 ft on the street the lot is 158 ft along.
STEPPED = _lot(
    (178.94, 88.05),
    (137.9, 56.0, 21.0, 60.0, "R"),
    (21.0, 60.0, 19.0, 0.0, "R"),
    (19.0, 0.0, 0.0, 0.7, "R"),
    (0.0, 0.7, 5.3, 156.7, "R"),
    (5.3, 156.7, 141.3, 154.2, "F"),
    (141.3, 154.2, 137.9, 56.0, "F"),
)
#: 32E06BC01800, Oregon City: the second street meets 53 ft of a 405 ft line.
STREET_END = _lot(
    (92.82, 2.82),
    (404.8, 128.8, 410.1, 19.9, "R"),
    (410.1, 19.9, 5.4, 0.0, "R"),
    (5.4, 0.0, 0.0, 108.9, "F"),
    (0.0, 108.9, 254.2, 121.4, "S"),
    (254.2, 121.4, 306.9, 124.0, "F"),
    (306.9, 124.0, 404.8, 128.8, "S"),
)
#: 1N1E35AB  -04900, Portland: the end of a block, streets on three sides.
BLOCK_END = _lot(
    (178.2, 88.22),
    (106.2, 199.9, 100.0, 0.0, "R"),
    (100.0, 0.0, 0.0, 3.1, "F"),
    (0.0, 3.1, 6.2, 203.0, "F"),
    (6.2, 203.0, 106.2, 199.9, "F"),
)
#: 1N1E15AC  -06000, Portland: 102.1 and 99.9 ft; along the streets the lot is
#: 102.6 and 101.9, "equal" within a foot.
NEAR_SQUARE = _lot(
    (88.5, 177.64),
    (102.5, 100.6, 99.9, 0.0, "R"),
    (99.9, 0.0, 0.0, 2.6, "R"),
    (0.0, 2.6, 2.7, 104.7, "F"),
    (2.7, 104.7, 102.5, 100.6, "F"),
)
#: 1S110AA03805, unincorporated Washington County: 142 and 141 ft, where the
#: lot is 144 and 165 along the streets.
TOO_CLOSE = _lot(
    (156.28, 72.06),
    (176.5, 136.3, 104.7, 0.0, "R"),
    (104.7, 0.0, 0.0, 59.0, "R"),
    (0.0, 59.0, 1.1, 80.6, "F"),
    (1.1, 80.6, 40.7, 184.6, "F"),
    (40.7, 184.6, 46.0, 190.2, "F"),
    (46.0, 190.2, 52.8, 190.7, "F"),
    (52.8, 190.7, 96.1, 173.9, "F"),
    (96.1, 173.9, 176.5, 136.3, "F"),
)
#: 1S1E19CC  -06800, Portland: 95 ft on one street, and 87 or 100 on the other
#: by which street the cut corner's 13 ft chord is given to.
CUT_CORNER = _lot(
    (176.94, 90.49),
    (107.5, 102.3, 102.1, 0.0, "R"),
    (102.1, 0.0, 15.1, 4.6, "F"),
    (15.1, 4.6, 3.3, 10.8, "F"),
    (3.3, 10.8, 0.0, 21.1, "F"),
    (0.0, 21.1, 2.5, 105.5, "F"),
    (2.5, 105.5, 107.5, 102.3, "R"),
)


def test_the_codes_measure_the_line_along_the_street() -> None:
    store = ProvenanceStore()

    def text(quote: str) -> str:
        return " ".join(store.quote(quote).replace("\xad", "").split())

    assert "shortest of the lot lines that abut a street" in text(
        "or/multnomah/portland/33.910/33.910.030.txt#L541-L543"
    )
    assert "that portion of a parcel of property which abuts" in text(
        "or/clackamas/oregon-city/17.zoning.txt#L1715-L1718"
    )
    assert "narrowest frontage from the street" in text(
        "or/washington/_unincorporated/cdc.106.definitions.txt#L627-L629"
    )


@pytest.mark.parametrize(
    ("lot", "front", "lines"),
    [(SLANTED, 37.94, (471, 354)), (STEPPED, 88.05, (136, 98))],
)
def test_a_clear_street_line_decides_over_the_lots_extent(lot, front, lines) -> None:
    streets = lot.front_bearings
    assert min(streets, key=lambda b: line_length(lot, b)) != front
    got = [min(ft for ft, _, _ in line) for line in street_lines_ft(lot)]
    assert got == pytest.approx(lines, abs=4.0)
    assert shortest(lot) == ((front,), False)
    assert front_bearings(lot, "shortest") == code_fronts(lot, "shortest") == (front,)
    assert not front_doubt(lot, "shortest")


def test_each_end_of_a_block_is_a_line_of_its_own_and_never_summed() -> None:
    # fcea6d57: 100 + 100 against 200 took the long side for the front.
    assert [len(line) for line in street_lines_ft(BLOCK_END)] == [2, 1]
    assert front_bearings(BLOCK_END, "shortest") == (178.2,)


def test_a_jog_is_not_a_street() -> None:
    # A 30 ft step in the 130 ft south frontage of a lot 100 ft deep, whose
    # second street is the west line.
    jog = _lot(
        (0.0, 90.0),
        (0, 0, 60, 0, "F"),
        (60, 0, 60, 30, "F"),
        (60, 30, 130, 30, "F"),
        (130, 30, 130, 100, "R"),
        (130, 100, 0, 100, "R"),
        (0, 100, 0, 0, "F"),
    )
    assert front_bearings(jog, "shortest") == (90.0,)
    assert not front_doubt(jog, "shortest")


@pytest.mark.parametrize("lot", [STREET_END, TOO_CLOSE, CUT_CORNER])
def test_a_front_nobody_can_name_offers_both_as_a_doubt(lot) -> None:
    assert set(front_bearings(lot, "shortest")) == set(lot.front_bearings)
    assert front_doubt(lot, "shortest")
    # Only the shortest-line rule asks it.
    assert not front_doubt(lot, "owner")


def test_the_owners_choice_stands_only_where_neither_reading_takes_it_away() -> None:
    assert front_bearings(NEAR_SQUARE, "shortest") == (177.64,)
    assert not front_doubt(NEAR_SQUARE, "shortest")
    square = corner_lot(80.0, 80.5)
    assert set(front_bearings(square, "shortest")) == {0.0, 90.0}
    assert not front_doubt(square, "shortest")


def test_a_doubt_an_alley_would_settle_names_no_front() -> None:
    # The alley lies behind one of the two: naming that one alone would drop
    # the other reading, so every street line stays a front.
    edges = list(STREET_END.edges)
    edges[0] = edge(404.8, 128.8, 410.1, 19.9, EdgeClass.rear, alley=True)
    lot = LotEdges(Tier.corner, tuple(edges), STREET_END.front_bearings, 162.0, 1.0)
    assert front_doubt(lot, "shortest")
    assert front_bearings(lot, "shortest") == ()


class _Rules(dict):
    exempted: tuple[str, ...] = ()
    values: dict[str, object] = {}


def test_a_court_must_clear_the_setback_of_each_front_in_doubt() -> None:
    rules = _Rules(
        parking_street_setback_ft=10,
        parking_street_setback_front_only=True,
        setback_front_ft=0,
        front_lot_line_corner="shortest",
    )
    s = SimpleNamespace(
        lot=SimpleNamespace(edges=STREET_END, access=()), rules=rules, street_edges=None, front_deg=None, design=None
    )
    (reading,) = qf.court_setback_readings(s)
    assert {line[:4] for line in reading} == {(5.4, 0.0, 0.0, 108.9), (254.2, 121.4, 306.9, 124.0)}


def test_the_cap_on_parking_in_front_reads_every_street_where_the_front_is_in_doubt() -> None:
    rules = _Rules(front_lot_line_corner="shortest")
    assert qf._code_front(SLANTED, rules) == 37.94
    assert qf._code_front(STREET_END, rules) is None


def _screened(corpus, policies):  # noqa: F811
    lot = qf.lot_from_row(_canby_corner(100.0, 180.0), corpus.layers)
    (s,) = qf.screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, s


def test_a_plan_that_fails_with_the_other_front_is_yellow_never_red(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The 100 x 180 Canby corner fits fronting the 100 ft street and is RED
    fronting the other. Named: the front that fits. In doubt: not RED for a
    front the city may not name, and never GREEN on one it may not."""
    from flats.geom import front_line

    _, named = _screened(corpus, policies)
    assert named.front_deg == 0.0
    monkeypatch.setattr(front_line, "shortest", lambda e: front_line.Shortest(tuple(e.front_bearings[:2]), True))
    lot, s = _screened(corpus, policies)
    assert s.signed.colour.value == "yellow"
    assert s.front_deg == 0.0
    # No owner's choice is offered, and no planner's pick is noted.
    assert qf._fronts_on_offer(lot, s) == ()
    assert not any(f.code == "CORNER-FRONT-PLANNER" for f in s.signed.flags)
    assert 90.0 in {r.plan for r in s.other_lines}
