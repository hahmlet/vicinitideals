"""The court BESIDE the building (FOLLOWUPS 4(a), the court's shape).

The screen charged one arrangement: a row of stalls ACROSS the lot behind
the building, reached by a lane down its flank. quadfit's s6s also draws
the stalls in a row ALONG the lot beside the building, the aisle between
them and the side wall and in from the street (``townhome_side_court``) --
the plan that fits a wide, shallow lot the row behind does not. These
tests hold what :func:`flats.score.paper.side_court` asks of the code
before it is offered, what the fit charges for it, and one real lot where
it is the difference.
"""

from __future__ import annotations

import dataclasses
import json
import math

import numpy as np
import pytest
import shapely
import yaml

from flats.designs.model import Design, Orientation, StairRoom
from flats.encode.load import load_trusted
from flats.fit.rectangle import Fitter
from flats.ingest.foundation_cap import standoff_of
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.score import relief, slack
from flats.score.paper import Alley, Beside, court_across, paved, side_court
from flats.score.screen import _beside_beyond, _beside_over
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

POD = """
version: 1
label: Four-plex pod
typology: townhome_rear_court
footprint: {width_ft: 56, depth_ft: 36}
units: 4
stories: 2
height_ft: 26
parking: {stalls_per_unit: 1.5, config: rear_court}
delivery: {method: modular, crane_required: true, crane_reach_ft: 60}
"""


def pod() -> Design:
    return Design(**{**yaml.safe_load(POD), "id": "pod"})


class Rules:
    """A resolution stub: the numbers, and the fields the code exempts."""

    def __init__(self, *exempted: str, **values: object) -> None:
        self.values = values
        self.exempted = exempted

    def get(self, name: str) -> object:
        return self.values.get(name)


OPEN = "parking_side_prohibited"


# --- what the code has to say before the court may stand there -------------


def test_unread_is_not_no() -> None:
    # The side of the building is offered only where the words leave it
    # open: waived, or stated False. Unread and stated True are not.
    assert side_court(pod(), Rules()) is None
    assert side_court(pod(), Rules(parking_side_prohibited=True)) is None
    assert side_court(pod(), Rules(OPEN)) is not None
    assert side_court(pod(), Rules(parking_side_prohibited=False)) is not None


def test_the_court_is_the_row_turned_along_the_lot() -> None:
    got = side_court(pod(), Rules(OPEN))
    row = court_across(pod(), Rules(OPEN))
    # Six stalls (1.5 a home), end to end along the building from its front
    # line; across, the standoff off the wall, the two-way aisle and a stall.
    assert got.stalls == row.stalls == 6
    assert got.length_ft == pytest.approx(6 * row.stall_ft)
    assert got.band_ft == pytest.approx(
        pod().parking.building_gap_ft + got.aisle_ft + got.stall_depth_ft
    )
    # The aisle is also the drive in from the street: never narrower.
    assert got.aisle_ft >= got.drive_ft >= pod().parking.lane_width_ft
    assert "parking_side_prohibited" in got.from_code


def test_a_city_asking_more_widens_it_and_less_narrows_it_to_the_drive() -> None:
    # A stated aisle governs either way (Steph 2026-09-29/30); it can narrow
    # the court no further than the drive in from the street, and the stall
    # keeps the design's depth.
    base = side_court(pod(), Rules(OPEN))
    more = side_court(pod(), Rules(OPEN, parking_aisle_two_way_ft=30, parking_building_buffer_ft=8))
    less = side_court(pod(), Rules(OPEN, parking_aisle_two_way_ft=10, parking_stall_depth_ft=12))
    assert more.band_ft - base.band_ft == pytest.approx((30 - base.aisle_ft) + (8 - 5))
    assert less.aisle_ft == pytest.approx(less.drive_ft)
    assert less.stall_depth_ft == pytest.approx(base.stall_depth_ft)
    assert less.band_ft == pytest.approx(base.band_ft - (base.aisle_ft - less.drive_ft))


def test_the_band_opens_with_a_strip_the_steps_may_stand_on() -> None:
    """FOLLOWUPS 333: the band is the strip, the aisle and the stalls; what
    of the strip is the code's walk beside the drive is not the steps'."""
    parking = pod().parking
    for asked, steps in (
        ({}, parking.building_gap_ft),
        ({"parking_building_buffer_ft": 8}, 8.0),
        ({"driveway_walkway_ft": 3}, parking.building_gap_ft - 3),
        ({"driveway_walkway_ft": 6}, 0.0),
    ):
        got = side_court(pod(), Rules(OPEN, **asked))
        assert got.gap_ft == pytest.approx(got.band_ft - got.aisle_ft - got.stall_depth_ft)
        assert got.steps_ft == pytest.approx(steps), asked


def test_a_parking_setback_from_the_street_pushes_the_row_back() -> None:
    # Happy Valley's parking stands back from the street as far as the house.
    base = side_court(pod(), Rules(OPEN))
    back = side_court(pod(), Rules(OPEN, parking_street_setback_ft=25, setback_front_ft=15))
    assert back.length_ft - base.length_ft == pytest.approx(10.0)
    # Against a front yard nobody read, the distance is not computable.
    assert side_court(pod(), Rules(OPEN, parking_street_setback_ft=25)) is None


def test_the_caps_on_parking_along_the_street_are_charged() -> None:
    base = side_court(pod(), Rules(OPEN))
    facing = base.aisle_ft + base.stall_depth_ft
    assert side_court(pod(), Rules(OPEN, parking_area_max_width_ft=facing - 1)) is None
    assert side_court(pod(), Rules(OPEN, parking_area_max_width_ft=facing)) is not None
    # A share of the frontage: none measured is not offered.
    assert side_court(pod(), Rules(OPEN, parking_area_max_frontage_pct=50)) is None
    assert side_court(pod(), Rules(OPEN, parking_area_max_frontage_pct=50), frontage_ft=2 * facing - 1) is None
    assert side_court(pod(), Rules(OPEN, parking_area_max_frontage_pct=50), frontage_ft=2 * facing) is not None


def test_a_corner_lot_needs_the_front_ban_answered_no() -> None:
    # The fit does not say which flank the court stands on; on a corner one
    # of them faces the side street.
    assert side_court(pod(), Rules(OPEN), corner=True) is None
    assert side_court(pod(), Rules(OPEN, parking_front_prohibited=True), corner=True) is None
    assert side_court(pod(), Rules(OPEN, parking_front_prohibited=False), corner=True) is not None
    assert (
        side_court(
            pod(), Rules(OPEN, parking_front_prohibited=False, corner_access_street="side"), corner=True
        )
        is None
    )


def test_under_a_front_ban_the_row_stops_at_the_rear_wall() -> None:
    # Portland and Milwaukie keep parking out from in front of the building;
    # an interior lot's row may stand beside it but not run past its back.
    got = side_court(pod(), Rules(OPEN, parking_front_prohibited=True))
    assert got.within_building
    assert got.overhang_ft(56.0) == 0.0  # 54 ft of stalls beside a 56 ft flank
    assert math.isinf(got.overhang_ft(36.0))
    free = side_court(pod(), Rules(OPEN))
    assert not free.within_building
    assert free.overhang_ft(36.0) == pytest.approx(18.0)


def test_an_alley_the_code_sends_the_driveway_to_is_not_bypassed() -> None:
    rules = Rules(OPEN, parking_alley_access_required=True)
    assert side_court(pod(), rules, Alley(width_ft=16.0)) is None
    assert side_court(pod(), rules) is not None


def test_the_overhang_shares_the_rear_yard_as_the_court_behind_does() -> None:
    got = side_court(pod(), Rules(OPEN))
    rules = Rules(OPEN, setback_rear_ft=10)
    # 18 ft past a 36 ft wall, against a 10 ft rear yard the envelope cut.
    assert _beside_beyond(got, 36.0, rules) == pytest.approx(8.0)
    # No overhang: the rear yard the envelope already lost owes nothing more.
    assert _beside_beyond(got, 56.0, rules) == pytest.approx(0.0)


def test_the_court_beside_is_paved_along_its_length() -> None:
    got = side_court(pod(), Rules(OPEN))
    area = paved(pod(), Rules(OPEN, setback_front_ft=10), beside=got, deep_ft=56.0)
    assert area == pytest.approx(
        6 * got.stall_ft * got.stall_depth_ft + got.aisle_ft * got.length_ft + got.drive_ft * 10
    )
    assert paved(pod(), Rules(OPEN), beside=got, deep_ft=56.0) is None, "front yard unread"


# --- the search -------------------------------------------------------------


def test_the_search_asks_for_the_building_and_the_band_side_by_side() -> None:
    # An 85 x 66 envelope: the pod turned deep (36 across, 56 deep) plus a
    # 47 ft band is 83 across -- it stands; the pod broadside (56 + 47 =
    # 103) does not.
    got = side_court(pod(), Rules(OPEN))
    fitter = Fitter(shapely.box(0, 0, 85, 66), angles=(0.0,))
    fit = fitter.fit_beside(56, 36, band_ft=got.band_ft, beyond=lambda deep: 0.0, angles=(0.0,))
    assert fit.beside and fit.fits
    assert fit.orientation is Orientation.depth_facing
    assert fit.across_ft == pytest.approx(36 + got.band_ft)
    # Where the row may not run past the wall, an orientation it would is
    # never offered.
    banned = side_court(pod(), Rules(OPEN, parking_front_prohibited=True))
    none = fitter.fit_beside(
        56, 36, band_ft=banned.band_ft, beyond=lambda deep: _beside_beyond(banned, deep, Rules(OPEN)),
        angles=(0.0,), allow_flip=False,
    )
    assert none is None or not none.fits
    # No street direction known, no court beside.
    assert fitter.fit_beside(56, 36, band_ft=got.band_ft, beyond=lambda deep: 0.0, angles=()) is None


def test_the_court_beside_is_searched_only_along_the_street() -> None:
    # A 57 ft wide, 89 ft deep envelope, street along the bottom (bearing 0).
    # Turned a quarter, the pod broadside to the side line and the 47 ft
    # band behind it fit (83 of the 89 ft deep, 56 of the 57 wide) -- but
    # that is a building with its court BEHIND it and no lane down its
    # flank to reach it, the arrangement the row search refuses. Along the
    # street the 83 ft does not fit the 57, and the court is not offered.
    # Portland R2.5, 1N2E33DC -06600, read in the bound of 2026-09-29.
    got = side_court(pod(), Rules(OPEN))
    fitter = Fitter(shapely.box(0, 0, 57, 89), angles=(0.0, 90.0))
    turned = fitter.fit_beside(56, 36, band_ft=got.band_ft, beyond=lambda deep: 0.0, angles=(90.0,))
    assert turned.fits, "the quarter turn does hold the rectangle"
    along = fitter.fit_beside(56, 36, band_ft=got.band_ft, beyond=lambda deep: 0.0, angles=(0.0,))
    assert not along.fits
    assert fitter.holds(36 + got.band_ft, 56, angles=(90.0,))
    assert not fitter.holds(36 + got.band_ft, 56, angles=(0.0,))


# --- one lot, at its real coordinates ----------------------------------------

#: 1N2E26AB -01000, 13640 NE Fremont Ct, Portland R7, at real coordinates
#: (EPSG:2913, from quadfit_2026-09-28 s4). 94.8 ft of street on the north,
#: 86 ft deep. quadfit green, drawn townhome_side_court; the screen called
#: it yellow: the row of six behind the pod needs 83 ft behind the street
#: yard and the lot has about 71.
REAL_LOT = shapely.from_wkt(
    "POLYGON ((7684193.43 692118.06, 7684181.28 692023.02, 7684087.65 692056.63, "
    "7684099.65 692131.89, 7684193.43 692118.06))"
)
REAL_EDGES = [
    [7684193.43, 692118.06, 7684181.28, 692023.02, "S"],
    [7684181.28, 692023.02, 7684087.65, 692056.63, "R"],
    [7684087.65, 692056.63, 7684099.65, 692131.89, "S"],
    [7684099.65, 692131.89, 7684193.43, 692118.06, "F"],
]
REAL_ENVELOPE = shapely.from_wkt(
    "POLYGON ((7684093.24 692059.94, 7684102.23 692116.35, 7684186.58 692103.91, "
    "7684177.11 692029.83, 7684093.24 692059.94))"
)


def real_row() -> dict[str, object]:
    return row(
        TLID="1N2E26AB  -01000",
        zone="R7",
        area_sqft=float(REAL_LOT.area),
        frontage_ft=94.8,
        lot_width_ft=96.66,
        lot_depth_ft=86.0,
        edges_json=json.dumps(REAL_EDGES),
        front_bearings_json="[171.61]",
        lot_wkb=shapely.to_wkb(REAL_LOT),
        wkb=shapely.to_wkb(REAL_ENVELOPE),
    )


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_a_real_wide_shallow_lot_seats_the_court_beside_the_pod(corpus) -> None:
    policy, rel = slack.load_policy(), relief.load_policy()
    lot = lot_from_row(real_row(), corpus.layers)
    assert lot.facts.corner is False and lot.facts.alley is None
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policy, relief=rel, step_deg=1.0)
    # Portland's one-lot path leaves the side of the building open, and its
    # front ban keeps the row within the building's flank: the pod turned
    # deep, the six stalls along it.
    assert s.fit.beside is True
    assert s.fit.orientation is Orientation.depth_facing
    court = side_court(pod(), s.rules, corner=False, frontage_ft=94.8)
    assert court.within_building
    assert court.overhang_ft(s.fit.required_ft) == 0.0
    check = next(c for c in s.screening.checks if c.check == "fit_ft")
    assert check.threshold == pytest.approx(56.0)  # the flank, nothing behind it
    assert check.verdict.value == "pass"
    assert s.screening.stalls_seated >= court.stalls
    # The drawing stands the court beside the building, not behind it.
    assert s.drawing is not None
    # And its band is drawn from the wall: the strip the steps are measured
    # against (FOLLOWUPS 333) is what the drawn band holds past its aisle
    # and stalls -- further off the wall by any strip kept for them.
    for keep in (0.0, 1.25):
        plan = s if not keep else dataclasses.replace(s, design=s.design.reserving(StairRoom(flank_ft=keep)))
        drawn = plan.drawing if not keep else _court_beside(plan, corpus)
        off, band = _off_the_wall(drawn["building"], drawn["court"])
        assert off == pytest.approx(keep, abs=0.15)
        assert band - court.aisle_ft - court.stall_depth_ft == pytest.approx(standoff_of(plan), abs=0.2)


def _court_beside(s, corpus):
    from flats.ingest.quadfit import drawing_for

    return drawing_for(s, Fitter(s.envelope.geom, angles=(s.fit.angle_deg,)))


def _off_the_wall(building, court) -> tuple[float, float]:
    """How far the court's band starts from the building's long face, and how
    deep the band is straight out from it."""
    b, c = np.asarray(building[:4], dtype=float), np.asarray(court[:4], dtype=float)
    long = max((b[1] - b[0], b[2] - b[1]), key=lambda v: float(np.hypot(*v)))
    out = np.array([-long[1], long[0]]) / np.hypot(*long)
    bo, co = b @ out, c @ out
    return float(max(co.min() - bo.max(), bo.min() - co.max())), float(co.max() - co.min())


def test_the_outdoor_square_is_measured_beside_the_court_beside(corpus, monkeypatch) -> None:
    """A plan with its court beside the building leaves its outdoor square
    around THAT court (FOLLOWUPS 4(a) x 7(b1)). Drawn as the court behind
    the building it does not have, the same lot showed a 40 ft square where
    the real plan leaves 19 (21 before the rel4 draw tie)."""
    import dataclasses

    from flats.ingest import quadfit

    seen: list[tuple[bool, float | None, tuple, dict]] = []
    measure = quadfit.outdoor_square

    def spy(*a, **k):
        got = measure(*a, **k)
        seen.append((a[3].beside, got, a, k))
        return got

    monkeypatch.setattr(quadfit, "outdoor_square", spy)
    policy, rel = slack.load_policy(), relief.load_policy()
    lot = lot_from_row(real_row(), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policy, relief=rel, step_deg=1.0)
    assert s.fit.beside is True
    # The apartment form's plan is measured first; Portland R5 states its
    # own numbers for unit lots, so the townhouse form is screened after it
    # (Steph 2026-10-15) and measures its own.
    beside, square, a, k = seen[0]
    # 21 -> 19 on 2026-11-08 (rel4 move-read finding 3): the draw now breaks a
    # tie at the street distance by the window nearest every street, which
    # stands the building 2 ft differently; the zone asks 12, still met.
    assert beside is True and square == pytest.approx(19.0, abs=0.5)
    shape = next(c for c in s.screening.checks if c.check == "open_space_shape")
    assert shape.observed == pytest.approx(square)
    behind = measure(*a[:3], dataclasses.replace(a[3], beside=False), *a[4:], **k)
    assert behind is not None and behind > square


#: 1N1E13DC -00600, Portland R5, at real coordinates (quadfit_2026-09-30 s4):
#: 50 ft of street on the east, the lot widening to 98 ft for its back 75 ft.
#: Full run 0930 called it green with the court beside the pod standing in the
#: wide back, 151 ft from the street, no drive reaching it.
L_EDGES = [
    [7657559.55, 699620.92, 7657633.39, 699619.45, "S"],
    [7657633.39, 699619.45, 7657632.5, 699571.19, "R"],
    [7657632.5, 699571.19, 7657778.75, 699567.96, "S"],
    [7657778.75, 699567.96, 7657777.54, 699517.17, "F"],
    [7657777.54, 699517.17, 7657557.18, 699522.63, "S"],
    [7657557.18, 699522.63, 7657559.55, 699620.92, "R"],
]
L_LOT = shapely.Polygon([(e[0], e[1]) for e in L_EDGES])


def test_a_court_beside_the_building_has_to_reach_the_street(corpus, monkeypatch) -> None:
    """The beside search asks for room at the street's directions, anywhere
    on the envelope (FOLLOWUPS 4(a)(iv)); the court's aisle is the drive in
    from the street, so room only in the wide back of an L-shaped lot is no
    court beside at all, and the lot is read on the row behind as before."""
    from flats.ingest import quadfit

    def lot():
        return lot_from_row(
            row(
                TLID="1N1E13DC  -00600",
                zone="R5",
                area_sqft=float(L_LOT.area),
                frontage_ft=50.8,
                lot_width_ft=62.7,
                lot_depth_ft=198.69,
                edges_json=json.dumps(L_EDGES),
                front_bearings_json="[88.63]",
                lot_wkb=shapely.to_wkb(L_LOT),
                wkb=shapely.to_wkb(L_LOT),
            ),
            corpus.layers,
        )

    class WithoutSideYard:
        def __init__(self, base) -> None:
            self._base = base

        def resolve(self, *args, **kwargs):
            resolved = self._base.resolve(*args, **kwargs)
            values = dict(resolved.values)
            values.pop("parking_side_yard_allowed", None)
            values.pop("parking_side_yard_stated", None)
            return dataclasses.replace(resolved, values=values)

        def __getattr__(self, name):
            return getattr(self._base, name)

    kw = dict(
        rules=WithoutSideYard(corpus),
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=1.0,
    )
    (s,) = screen_lot(lot(), [pod()], **kw)
    assert s.fit.beside is False
    assert s.signed.triage.value != "green"
    # Without the reach test the same lot came back green on the court beside.
    # The fire check is held off for that counterfactual: with the pod at the
    # back of the L the hose walks 240 ft, and since FOLLOWUPS 28 that alone
    # is RED -- a second, independent reason this lot is not green.
    monkeypatch.setattr(quadfit, "beside_reaches_street", lambda *a, **k: True)
    monkeypatch.setattr(quadfit, "fire_checked", lambda s, *a, **k: s)
    # 2026-12-06 (rel17 fourth pack, drive-to-side-line): a third independent
    # reason now -- no drive reaches the street from the court at the back of
    # the L (ACCESS-DRIVE-NO-STREET, YELLOW); held off for the counterfactual.
    monkeypatch.setattr(quadfit, "drive_street_checked", lambda s, *a, **k: s)
    # 2026-12-28 (FOLLOWUPS 573): and the drive into the court beside the
    # building is asked; none was found for this fixture's row of six.
    monkeypatch.setattr(quadfit, "court_mouth_checked", lambda s, *a, **k: s)
    (loose,) = screen_lot(lot(), [pod()], **kw)
    assert loose.fit.beside is True and loose.signed.triage.value == "green"


def test_the_row_s_run_into_the_rear_yard_is_what_must_land_on_ground() -> None:
    # FOLLOWUPS 33(a). A 60 ft row beside a 36 ft deep building runs 24 ft
    # past the rear wall. With a 10 ft rear yard the envelope is charged 14
    # and the yard is credited 10: those 10 are the run the fit must find
    # ground for.
    row = Beside(band_ft=40.0, length_ft=60.0, stalls=6)
    rules = Rules(setback_rear_ft=10)
    assert _beside_beyond(row, 36.0, rules) == 14.0
    assert _beside_over(row, 36.0, rules) == 10.0
    # No run past the wall, nothing to land.
    assert _beside_over(row, 60.0, rules) == 0.0
    # A row that may not run past the wall asks no run either (it is refused
    # by its infinite charge, not here).
    banned = Beside(band_ft=40.0, length_ft=60.0, stalls=6, within_building=True)
    assert _beside_over(banned, 36.0, rules) == 0.0
