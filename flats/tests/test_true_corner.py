"""Do two of a lot's streets really meet at the lot (FOLLOWUPS 590;
:mod:`flats.ingest.true_corner`). Shapes are drawn from the lots that showed each."""

from __future__ import annotations

import pytest

from flats.ingest.true_corner import APART_FT, LEG_FT, corner, meets, read_by_hand

pytestmark = pytest.mark.unit


def _ring(*points):
    """``(x, y, letter)`` round the lot, the letter the line leaving that point."""
    return [[a[0], a[1], b[0], b[1], a[2]] for a, b in zip(points, points[1:] + points[:1], strict=True)]


def _meets(ring):
    both = [ring, [[e[2], e[3], e[0], e[1], e[4]] for e in reversed(ring)]]  # drawn the other way round
    got = {meets(r[k:] + r[:k], [e[4] == "F" for e in r[k:] + r[:k]]) for r in both for k in range(len(r))}
    assert len(got) == 1, "the answer turns on where the ring starts or which way it runs"
    return got.pop()


SQUARE = _ring((0, 0, "F"), (100, 0, "F"), (100, 120, "S"), (0, 120, "S"))
#: The corner rounded by the street in three pieces.
ROUNDED = _ring((0, 0, "F"), (80, 0, "F"), (92, 4, "F"), (98, 12, "F"), (100, 25, "F"), (100, 120, "S"), (0, 120, "S"))
#: The corner cut off by the street.
CUT = _ring((0, 0, "F"), (75, 0, "F"), (100, 25, "F"), (100, 120, "S"), (0, 120, "S"))
#: 1N1E22DC  -09400: a strip to the second street, houses on the corner between.
STRIP = _ring((0, 0, "F"), (180, 0, "S"), (180, 220, "F"), (154, 220, "S"), (154, 100, "S"), (0, 100, "S"))
#: 1N1E14AB  -02000: a neighbour stands on the corner.
NEIGHBOUR = _ring((0, 0, "S"), (89, 0, "S"), (89, -46, "F"), (384, -46, "S"), (384, 216, "S"), (0, 216, "F"))
#: 1S3E06CA  -08800: a street that ends at the lot's side.
ENDS_AT_THE_SIDE = _ring((0, 0, "F"), (150, 0, "S"), (150, 255, "F"), (150, 305, "S"), (0, 305, "S"))
#: 1N230AA03200: a sign tract on the corner, 35 ft across.
SIGN_TRACT = _ring((0, 0, "F"), (75, 0, "S"), (100, 25, "F"), (100, 120, "S"), (0, 120, "S"))
#: 1S1E19DC  -07400: one street, its line stepping 10 ft.
JOG = _ring((0, 0, "F"), (48, 0, "F"), (48, 10, "F"), (142, 10, "S"), (142, 110, "S"), (0, 110, "S"))
#: 1N2E26DB  -10500: a cul-de-sac's bulb takes the lot's back corner; the front is another street.
BULB = _ring((0, 0, "F"), (99, 0, "S"), (99, 206, "F"), (99, 225, "F"), (75, 225, "S"), (0, 225, "S"))
#: A street's end 30 ft square biting into the lot's corner: its lines touch, turning inward.
BITE = _ring((0, 0, "S"), (150, 0, "S"), (150, 100, "F"), (120, 100, "F"), (120, 130, "S"), (0, 130, "S"))
THROUGH = _ring((0, 0, "F"), (100, 0, "S"), (100, 120, "F"), (0, 120, "S"))


@pytest.mark.parametrize("ring", [SQUARE, ROUNDED, CUT], ids=["square", "rounded", "cut off"])
def test_two_streets_meet_at_a_square_a_rounded_and_a_cut_off_corner(ring):
    assert _meets(ring)


@pytest.mark.parametrize(
    "ring", [STRIP, NEIGHBOUR, ENDS_AT_THE_SIDE, SIGN_TRACT, JOG, BULB, BITE, THROUGH],
    ids=["strip", "neighbour", "ends at the side", "sign tract", "jog", "bulb", "bite", "through"],
)
def test_two_streets_that_run_two_ways_and_never_meet_do_not(ring):
    assert not _meets(ring)


def test_each_street_needs_its_length_of_line_and_a_whole_block_has_corners():
    def side(ft):
        return _ring((0, 0, "F"), (100, 0, "F"), (100, ft, "S"), (0, ft, "S"))

    assert _meets(side(LEG_FT)) and not _meets(side(LEG_FT - 1))
    assert _meets(_ring((0, 0, "F"), (100, 0, "F"), (100, 100, "F"), (0, 100, "F")))
    assert not _meets(_ring((0, 0, "S"), (100, 0, "S"), (100, 100, "S"), (0, 100, "S")))


@pytest.mark.parametrize("turn_ft,corner", [(99, True), (90, False)])
def test_a_street_that_bends_less_than_45_degrees_is_one_way(turn_ft, corner):
    # The second line climbs turn_ft over 98 ft: 45.3 degrees, and 42.6.
    assert _meets(_ring((0, 0, "F"), (100, 0, "F"), (198, turn_ft, "S"), (0, 200, "S"))) is corner


# --- the screen's own fact (FOLLOWUPS 592) -------------------------------------------


def _corner(ring, tlid=""):
    return corner(ring, [e[4] == "F" for e in ring], tlid)


@pytest.mark.parametrize("ring", [SQUARE, ROUNDED, CUT], ids=["square", "rounded", "cut off"])
def test_a_lot_whose_streets_meet_keeps_its_corner_duties(ring):
    assert _corner(ring) is True


@pytest.mark.parametrize("ring", [STRIP, NEIGHBOUR, ENDS_AT_THE_SIDE, THROUGH], ids=["strip", "neighbour", "ends at the side", "through"])
def test_somebody_elses_lot_on_the_corner_makes_it_no_corner_lot(ring):
    assert _corner(ring) is False


@pytest.mark.parametrize("ring", [SIGN_TRACT, JOG, BITE], ids=["sign tract", "jog", "bite"])
def test_a_small_gap_or_a_line_that_only_turns_is_left_unanswered(ring):
    """A cut corner lettered as somebody's line reads the same as a sign tract."""
    assert _corner(ring) is None


def test_the_ground_between_two_streets_is_a_house_lots_width():
    def gap(ft):
        return _ring((0, 0, "F"), (100, 0, "S"), (100, ft, "F"), (100, ft + 90, "S"), (0, ft + 90, "S"))

    assert _corner(gap(APART_FT)) is False and _corner(gap(APART_FT - 1)) is None


def test_a_corner_somebody_read_is_one_whatever_the_map_shows():
    (lot,) = read_by_hand()
    assert _corner(STRIP, lot) is True and _corner(STRIP, "1N1E22DC  -09400") is False
