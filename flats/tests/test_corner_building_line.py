"""Portland keeps the parking court behind EVERY street's building line
(FOLLOWUPS 223; PCC 33.266.120.C.1.a(1), "Parking spaces located entirely
behind the front and side street building lines of a primary structure are
allowed"; 33.910, Building Line, "A line running parallel to a lot line, that
is the same distance from the lot line as the closest portion of a building").

The front-yard reading (:func:`flats.fit.draw.court_between`, FOLLOWUPS 142)
asks whether the court comes nearer a street than the building over the
stretch of the line BOTH face. On a corner lot the court behind the building
faces a stretch of the side street the building does not, so a court reaching
past the building's flank toward the side street passed: the green check of
2026-11-27 found the class, and run 137's drawn plans held 134 Portland corner
GREENs whose court stood more than a foot nearer the side street than the
building. ``building_line`` reads the building whole.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from flats.encode.load import load_trusted
from flats.fit.draw import COURT_BUILDING_LINE_SLIVER_FT, _between_boxes, court_between, draw
from flats.fit.rectangle import Fitter
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest.quadfit import court_behind_lines, court_in_front_yard, court_yard_lines

pytestmark = pytest.mark.unit

#: The corner: a front street along y = 0 and a side street along x = 50.
FRONT = (0.0, 0.0, 50.0, 0.0)
SIDE = (50.0, 0.0, 50.0, 100.0)


def _ring(g):
    return [list(p) for p in g.exterior.coords]


def test_a_court_reaching_past_the_flank_is_in_front_of_the_side_street_building_line() -> None:
    """The building 25 ft wide stands 25 ft off the side street; the court
    behind it runs 40 ft across, to 10 ft off it. Over the stretch both face
    there is none -- the front-yard reading passes it -- but the court is 15
    ft nearer the side street than the building's closest portion."""
    building = shapely.box(0, 10, 25, 50)
    court = shapely.box(0, 55, 40, 90)
    assert not court_between(building, court, (SIDE,))
    assert court_between(building, court, (SIDE,), building_line=True)
    # Kept within the building's flank, it is behind the line.
    assert not court_between(building, shapely.box(0, 55, 25, 90), (SIDE,), building_line=True)
    # A court that faces no stretch of the line is not read against it.
    short = (50.0, 0.0, 50.0, 40.0)
    assert not court_between(building, court, (short,), building_line=True)
    # The front's building line: a court behind the building is behind it.
    assert not court_between(building, court, (FRONT,), building_line=True)
    # Within the tolerance a court flush with the building's face is behind.
    assert not court_between(building, shapely.box(0, 55, 25.9, 90), (SIDE,), building_line=True)


def test_a_sliver_under_3_ft_past_the_building_line_is_ignored() -> None:
    """Steph 2026-11-28, "Ignore under 3 ft" (rulings.yaml
    ``2026-11-28-corner-court-sliver-3ft``): the skew class of FOLLOWUPS 223,
    a court whose far corner drifts a foot or two past the side street
    building line, is behind it; past 3 ft it is not. The ordinary
    front-yard reading keeps its 1 ft."""
    building = shapely.box(0, 10, 25, 50)
    assert COURT_BUILDING_LINE_SLIVER_FT == 3.0
    # 2.9 ft past the side street building line: ignored.
    assert not court_between(building, shapely.box(0, 55, 27.9, 90), (SIDE,), building_line=True)
    # 3.5 ft past: in front of it.
    assert court_between(building, shapely.box(0, 55, 28.5, 90), (SIDE,), building_line=True)
    # The window test agrees.
    for x1, want in ((27.9, False), (28.5, True)):
        got = _between_boxes(
            tuple(np.array([v]) for v in (0.0, 10.0, 25.0, 50.0)),
            tuple(np.array([v]) for v in (0.0, 55.0, x1, 90.0)),
            np.array([SIDE]),
            building_line=True,
        )[0]
        assert bool(got) is want
    # Between the building and the street, 2 ft nearer still counts.
    assert court_between(building, shapely.box(0, 0, 25, 8), (FRONT,))


def test_the_window_test_reads_the_building_line_as_the_drawing_test_does() -> None:
    """:func:`_between_boxes` answers as :func:`court_between`, box for box,
    at any angle, with ``building_line`` too."""
    rng = np.random.default_rng(223)
    for _ in range(600):
        bx0, by0 = rng.uniform(0, 100, 2)
        bx1, by1 = bx0 + rng.uniform(5, 60), by0 + rng.uniform(5, 60)
        cx0, cy0 = rng.uniform(-20, 120, 2)
        cx1, cy1 = cx0 + rng.uniform(5, 60), cy0 + rng.uniform(5, 60)
        lines = [tuple(rng.uniform(-50, 200, 4)) for _ in range(int(rng.integers(1, 3)))]
        fast = _between_boxes(
            tuple(np.array([v]) for v in (bx0, by0, bx1, by1)),
            tuple(np.array([v]) for v in (cx0, cy0, cx1, cy1)),
            np.array(lines),
            building_line=True,
        )[0]
        slow = court_between(
            shapely.box(bx0, by0, bx1, by1),
            shapely.box(cx0, cy0, cx1, cy1),
            lines,
            building_line=True,
        )
        assert bool(fast) is slow


# --- the drawing ------------------------------------------------------------------

#: A 60 x 140 envelope, a street along its south end, a side street on its east.
ENVELOPE = shapely.box(0, 0, 60, 140)
SOUTH = (0.0, -10.0, 60.0, -10.0)
EAST = (70.0, 0.0, 70.0, 140.0)
WEST = (-10.0, 140.0, -10.0, 0.0)


def _fit():
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    return fitter, fit


def _plan(fitter, fit, *, street=(SOUTH,), side=(), behind=(), listing=None):
    return draw(
        fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
        court_beyond_ft=10.0, street=street, side_streets=side, behind=behind,
        listing=listing,
    )


def test_the_drawing_keeps_the_court_behind_the_side_street_building_line() -> None:
    """The court stands the room's width -- building and lane -- so it is
    behind the side street's building line only where the building, not the
    lane, takes the side street's flank. Every window the listing offers
    keeps it there, and the drawing chosen does."""
    fitter, fit = _fit()
    kept = _plan(fitter, fit, side=(EAST,), behind=(SOUTH, EAST))
    assert kept is not None and kept.fits
    assert not court_between(kept.building, kept.court, (SOUTH, EAST), building_line=True)
    assert kept.building.bounds[2] >= kept.court.bounds[2] - 1.0
    listed: list = []
    _plan(fitter, fit, side=(EAST,), behind=(SOUTH, EAST), listing=listed)
    assert listed
    for where in listed:
        got = draw(
            fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
            court_beyond_ft=10.0, street=(SOUTH,), side_streets=(EAST,), where=where,
        )
        assert not court_between(got.building, got.court, (EAST,), building_line=True)


def test_streets_on_both_flanks_leave_no_window_and_the_drawing_says_so() -> None:
    """A street on either flank: wherever the lane goes, the court beside it
    stands nearer that street than the building. The nearest window is still
    drawn, so the caller reads the court in front of the building line, and
    the listing holds nothing."""
    fitter, fit = _fit()
    lines = (SOUTH, EAST, WEST)
    got = _plan(fitter, fit, side=(EAST, WEST), behind=lines)
    assert got is not None and got.fits
    assert court_between(got.building, got.court, lines, building_line=True)
    listed: list = []
    _plan(fitter, fit, side=(EAST, WEST), behind=lines, listing=listed)
    assert listed == []
    plain: list = []
    _plan(fitter, fit, side=(EAST, WEST), listing=plain)
    assert plain


# --- which lines, and the hold ------------------------------------------------------


def _edges(*spec) -> LotEdges:
    return LotEdges(
        Tier.corner,
        tuple(Edge(x1, y1, x2, y2, 1.0, 0.0, cls) for x1, y1, x2, y2, cls in spec),
        (0.0, 90.0),
        50.0,
        1.0,
    )


class _Rules(dict):
    exempted: tuple[str, ...] = ()


F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side
CORNER = _edges((0, 0, 50, 0, F), (50, 0, 50, 100, SS), (50, 100, 0, 100, R), (0, 100, 0, 0, S))


def _screened(rules, court):
    building = shapely.box(0, 10, 25, 50)
    return SimpleNamespace(
        lot=SimpleNamespace(edges=CORNER, access=()),
        rules=rules,
        street_edges=None,
        drawing={"fits": True, "building": _ring(building), "court": _ring(court)},
    )


def test_the_lines_are_every_street_where_the_code_says_building_lines() -> None:
    both = _Rules({"parking_front_prohibited": True, "parking_behind_building_lines": True})
    assert court_behind_lines(_screened(both, shapely.box(0, 55, 25, 90))) == (FRONT, SIDE)
    ban_only = _Rules({"parking_front_prohibited": True})
    assert court_behind_lines(_screened(ban_only, shapely.box(0, 55, 25, 90))) == ()
    waived = _Rules({"parking_behind_building_lines": True})
    waived.exempted = ("parking_behind_building_lines",)
    assert court_behind_lines(_screened(waived, shapely.box(0, 55, 25, 90))) == ()


def test_a_court_past_the_flank_is_held_where_the_code_says_building_lines() -> None:
    """The same drawing, the ban alone (Milwaukie's "directly between"): not
    held. With Portland's building lines: held out of GREEN
    (:func:`flats.ingest.quadfit.court_yard_checked`, COURT_FRONT_YARD)."""
    wide = shapely.box(0, 55, 40, 90)
    ban_only = _Rules({"parking_front_prohibited": True})
    s = _screened(ban_only, wide)
    assert SIDE in court_yard_lines(s)
    assert not court_in_front_yard(s)
    both = _Rules({"parking_front_prohibited": True, "parking_behind_building_lines": True})
    assert court_in_front_yard(_screened(both, wide))
    assert not court_in_front_yard(_screened(both, shapely.box(0, 55, 25, 90)))


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_portland_and_its_pockets_say_building_lines_and_milwaukie_does_not(corpus) -> None:
    for zone in ("R5", "R2.5", "RM1", "CM2"):
        got = corpus.resolve("or/multnomah/portland", zone)
        assert got.get("parking_behind_building_lines") is True, zone
    for zone in ("R5", "R7", "R10", "R20"):
        got = corpus.resolve("or/multnomah/_unincorporated", zone)
        assert got.get("parking_behind_building_lines") is True, zone
    assert corpus.resolve("or/clackamas/milwaukie", "R-MD").get(
        "parking_behind_building_lines"
    ) is None


def test_codes_outside_portland_that_say_the_same_ground(corpus) -> None:
    """FOLLOWUPS 223's open part (2026-12-05): codes whose parking rule is
    measured from the BUILDING on every street line, read whole.

    Sherwood: no parking in the front yard (16.14.010 F), a front yard runs
    the full width of the lot to the building's nearest point, and a corner
    lot has a front line on every street (16.10.020). Fairview TCC: corner
    yards closed to surface parking (19.65.100(A)(2)), a yard measured from
    the building (19.13). Cornelius GMU and CMU: no parking in the street
    side yard setback, a street side yard on every street line to the
    building's nearest point (18.195). The codes that say only "between the
    building and the street" (Hillsboro, King City, Gladstone CC) or "beside
    or behind" stay on `parking_front_prohibited` alone."""
    for juris, zone in (
        ("or/washington/sherwood", "MDRL"),
        ("or/washington/sherwood", "HDR"),
        ("or/multnomah/fairview", "TCC"),
        ("or/washington/cornelius", "GMU"),
        ("or/washington/cornelius", "CMU"),
    ):
        got = corpus.resolve(juris, zone)
        assert got.get("parking_behind_building_lines") is True, (juris, zone)
    for juris, zone in (
        ("or/multnomah/fairview", "R-6"),
        ("or/washington/cornelius", "R-7"),
        ("or/washington/king-city", "R-9"),
    ):
        got = corpus.resolve(juris, zone)
        assert got.get("parking_behind_building_lines") is None, (juris, zone)
    # Gladstone's silent zones keep the front yard clear (FOLLOWUPS 322); C2
    # states its own ban, and only that is read.
    c2 = corpus.resolve("or/clackamas/gladstone", "C2")
    assert c2.get("parking_front_prohibited") is True
    assert court_behind_lines(_screened(c2, shapely.box(0, 55, 40, 90))) == ()


def test_a_corner_rear_court_that_crossed_the_side_street_building_line_now_does_not() -> None:
    """FOLLOWUPS 223 end to end, on the drawing's own lot: a corner lot, the
    front street on the south, the side street on the east. Stood without
    the building lines (a step that does not name the side street), the
    building takes the west flank and the rear court, which stands the
    room's whole width, reaches 12 ft nearer the side street than the
    building's closest portion: in front of the side street building line
    (PCC 33.266.120.C.1.a(1), 33.266.120.txt#L17; 33.910.030.txt#L61), and
    the lot is held. Redrawn behind :func:`court_behind_lines` -- what
    :func:`flats.ingest.quadfit.drawing_for` passes ``draw`` -- the building
    takes the side street's flank, the lane the inner one, and the same
    court is behind every street's building line: not held. The lane is
    the driveway C.1.a(2) allows to such parking (33.266.120.txt#L18)."""
    fitter, fit = _fit()
    edges = _edges(
        (*SOUTH, F), (*EAST, SS), (70.0, 150.0, -10.0, 150.0, R), (*WEST, S)
    )
    rules = _Rules({"parking_front_prohibited": True, "parking_behind_building_lines": True})

    def screened(drawn):
        return SimpleNamespace(
            lot=SimpleNamespace(edges=edges, access=()),
            rules=rules,
            street_edges=None,
            drawing={
                "fits": drawn.fits,
                "building": _ring(drawn.building),
                "court": _ring(drawn.court),
            },
        )

    lines = court_behind_lines(screened(_plan(fitter, fit)))
    assert set(lines) == {SOUTH, EAST}
    crossed = _plan(fitter, fit)
    assert crossed.fits
    assert crossed.court.bounds[2] - crossed.building.bounds[2] > COURT_BUILDING_LINE_SLIVER_FT
    assert court_between(crossed.building, crossed.court, (EAST,), building_line=True)
    assert court_in_front_yard(screened(crossed))
    clipped = _plan(fitter, fit, behind=lines)
    assert clipped.fits
    assert clipped.building.bounds[2] >= clipped.court.bounds[2] - 1.0
    assert not court_between(clipped.building, clipped.court, lines, building_line=True)
    assert not court_in_front_yard(screened(clipped))
    # The lane runs on the inner flank, not between the building and the side street.
    assert clipped.lane.bounds[2] <= clipped.building.bounds[0] + 1.0


def test_a_code_naming_one_street_releases_only_lines_read_as_another_street() -> None:
    """Steph 2026-12-08 (rulings.yaml
    ``2026-12-08-estacada-ncr-eagle-creek-side-only``): Estacada NCR keeps the
    court behind the building line of Eagle Creek Rd only. A line read as
    another street is released; a line whose name is unread is held as the
    named street; ``every`` keeps every line."""
    import dataclasses

    def named(front: str | None, side: str | None) -> LotEdges:
        edges = list(CORNER.edges)
        edges[0] = dataclasses.replace(edges[0], street_name=front)
        edges[1] = dataclasses.replace(edges[1], street_name=side)
        return dataclasses.replace(CORNER, edges=tuple(edges))

    rules = _Rules(
        {"parking_behind_building_lines": True, "parking_behind_building_lines_street": "EAGLE CREEK RD"}
    )
    court = shapely.box(0, 55, 40, 90)

    def lines(edges: LotEdges, r=rules):
        s = _screened(r, court)
        s.lot = SimpleNamespace(edges=edges, access=())
        return court_behind_lines(s)

    assert lines(named("EAGLE CREEK RD", "6TH AVE")) == (FRONT,)
    assert lines(named("6TH AVE", "EAGLE CREEK RD")) == (SIDE,)
    assert lines(named("6TH AVE", "WADE ST")) == ()
    # Unread names are held as the named street.
    assert lines(named(None, "WADE ST")) == (FRONT,)
    assert lines(named(None, None)) == (FRONT, SIDE)
    # ``every`` (or no street named) keeps every street line.
    every = _Rules({"parking_behind_building_lines": True, "parking_behind_building_lines_street": "every"})
    assert lines(named("6TH AVE", "WADE ST"), every) == (FRONT, SIDE)
    # The court past the side street's flank breaks only an Eagle Creek side street.
    s = _screened(rules, court)
    s.lot = SimpleNamespace(edges=named("6TH AVE", "EAGLE CREEK RD"), access=())
    assert court_in_front_yard(s)
    s.lot = SimpleNamespace(edges=named("EAGLE CREEK RD", "6TH AVE"), access=())
    assert not court_in_front_yard(s)
