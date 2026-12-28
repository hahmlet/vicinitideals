"""A car park beside the building is asked whether a car can use it, given the
room it needs, and never GREEN on silence (FOLLOWUPS 573)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.designs.model import ParkingConfig, load_catalog  # noqa: E402
from flats.fit.rectangle import Fit, Fitter  # noqa: E402
from flats.ingest import court_mouth  # noqa: E402
from flats.score import drive_mouth as dm  # noqa: E402
from flats.score import paper, relief, slack, turns  # noqa: E402
from flats.score.drive_mouth import Drive  # noqa: E402
from flats.score.paper import side_court, side_courts  # noqa: E402
from flats.score.screen import Triage, fit_for, screen  # noqa: E402
from flats.score.turns import AS_DRAWN, Fix, Shape  # noqa: E402
from flats.tests.test_side_court import OPEN, Rules  # noqa: E402

pytestmark = pytest.mark.unit

WIDER, DEAD_END = Fix(aisle_ft=7.0), Fix(dead_end_ft=14.0)
#: Portland's court beside the building: four 9 ft stalls on a 20 ft aisle.
PORTLAND = dict(parking_aisle_two_way_ft=20.0, setback_front_ft=10.0)


def pod4():
    return next(d for d in load_catalog().active() if d.parking.config is ParkingConfig.rear_court)


def rules(**values):
    return Rules(OPEN, **{**PORTLAND, **values})


@pytest.fixture(autouse=True)
def no_known_drives(monkeypatch):
    """What the searches found is theirs to test: here, what is done with it."""
    monkeypatch.setattr(dm, "passing", lambda key: ())


# --- the court is given the room ------------------------------------------


def test_portlands_court_beside_the_building_is_not_its_row_and_no_more(monkeypatch) -> None:
    """Four 9 ft stalls on a 20 ft aisle, 36 ft long: the plan 2,268 Portland
    GREENs stood on, and one the car cannot use (the ledger's own answers)."""
    shape = Shape(4, 9.0, 18.0, 20.0, 0.0, 0.0)
    found = turns.fixes(shape)
    assert AS_DRAWN not in found and found
    monkeypatch.setattr(paper, "fixes", turns.fixes)  # conftest asks nothing
    courts = side_courts(pod4(), rules())
    assert {c.fix for c in courts} == set(found)
    for court in courts:
        assert court.turn_shape == shape and court.turns is True
        assert court.length_ft == 4 * (9.0 + court.fix.stall_ft) + court.fix.dead_end_ft
        assert court.band_ft == 5 + 18 + 20 + court.fix.aisle_ft
        assert court.aisle_ft == 20 + court.fix.aisle_ft


def test_the_least_paving_first_but_a_drive_known_to_turn_in_before_one_not(monkeypatch) -> None:
    monkeypatch.setattr(paper, "fixes", lambda shape: (WIDER, DEAD_END))
    assert [c.fix for c in side_courts(pod4(), rules())] == [WIDER, DEAD_END]
    known = {(4.0, 9.0, 18.0, 20.0, 14.0): (Drive(12.0, 4.0, 15.0),)}
    monkeypatch.setattr(dm, "passing", lambda key: known.get(key, ()))
    courts = side_courts(pod4(), rules())
    assert [c.fix for c in courts] == [DEAD_END, WIDER]
    # The drive widens over 15 ft and the front yard is 10: the rest is court.
    assert courts[0].mouth_ft == 5.0 and courts[0].length_ft == 36 + 14 + 5
    assert side_courts(pod4(), rules(setback_front_ft=20.0))[0].mouth_ft == 0.0
    # The court a fit took is the one read back.
    assert side_court(pod4(), rules(), fix=WIDER).fix == WIDER
    assert side_court(pod4(), rules()).fix == DEAD_END


def test_the_caps_are_asked_of_the_aisle_the_car_needs(monkeypatch) -> None:
    """A wider aisle the code's cap on parking along the street refuses is not
    offered: the court is run on instead."""
    monkeypatch.setattr(paper, "fixes", lambda shape: (WIDER, DEAD_END))
    assert [c.fix for c in side_courts(pod4(), rules(parking_area_max_width_ft=40.0))] == [DEAD_END]
    assert [c.fix for c in side_courts(pod4(), rules(parking_area_max_frontage_pct=50.0), frontage_ft=80.0)] == [DEAD_END]


def test_a_court_run_on_for_the_drive_is_not_the_wider_court_run_on() -> None:
    """8 ft past the row and its dead end (1N2E28CC -08600) is 22 ft past the
    row alone, which would do for a court 7 ft deeper: this one is not."""
    needs = court_mouth.Needs(
        shape=Shape(4, 9.0, 18.0, 20.0, 0.0, 0.0), pitch_ft=9.0, ends_ft=0.0, fixes=(WIDER, DEAD_END), gap_ft=5.0,
        caps_pct=(None, None, None), side_lines=frozenset(), spare_sqft=9999.0,
    )
    assert not needs.runs_on(58.0, 43.0)
    assert needs.runs_on(58.0, 50.0) and needs.runs_on(70.0, 43.0)


@pytest.mark.parametrize("off_ft", [0.0, 4.0])
@pytest.mark.parametrize("along_ft", [0.0, 12.0])
@pytest.mark.parametrize("tilt_deg", [0.0, 31.0])
def test_a_court_standing_off_the_wall_or_further_along_is_asked_the_same(monkeypatch, off_ft, along_ft, tilt_deg) -> None:
    """The plan draws the court a few feet off the wall, or starts it further
    along, where the steps or the lot want it so (1N1E24DA -15300, 1S1E01BB
    -03100). What is asked turns on the plan, never on where the court is
    drawn: 65 GREENs stand so."""
    from flats.ingest import side_drive

    monkeypatch.setattr(dm, "passing", lambda key: (Drive(12.0, 4.0, 10.0),) if key == (4.0, 9.0, 18.0, 20.0, 14.0) else ())
    needs = court_mouth.Needs(
        shape=Shape(4, 9.0, 18.0, 20.0, 0.0, 0.0), pitch_ft=9.0, ends_ft=0.0, fixes=(WIDER, DEAD_END), gap_ft=5.0,
        caps_pct=(None, None, None), side_lines=frozenset(), spare_sqft=9999.0,
    )
    clear = court_mouth.KeptOff(streets=(), lines=(), yard_ft=0.0)
    monkeypatch.setattr(side_drive, "Site", lambda s: SimpleNamespace(mouth=needs, width=12.0, kept_off=clear))
    monkeypatch.setattr(side_drive, "side_fed", lambda s: False)
    plan = SimpleNamespace(fit=SimpleNamespace(beside=True))

    def ring(points):
        return [list(p) for p in shapely.affinity.rotate(shapely.Polygon(points), tilt_deg, origin=(0, 0)).exterior.coords[:-1]]

    def open_(length, drive=None):
        y, x = 25.0 + off_ft, along_ft
        drawn = {
            "fits": True, "building": ring([(0, 0), (80, 0), (80, 25), (0, 25)]),
            "court": ring([(x, y), (x + length, y), (x + length, y + 43), (x, y + 43)]),
        }
        if drive:
            # 5 ft and the stalls against the building, the aisle past them.
            drawn[side_drive.KEY] = ring([(x + dx, y + dy) for dx, dy in drive])
        return side_drive.mouth_open(plan, drawn)

    straight = [(0, 27), (0, 39), (-10, 39), (-10, 27)]
    widened = [(0, 23), (0, 43), (-10, 39), (-10, 27)]
    assert open_(50.0, widened)
    assert not open_(50.0, straight) and not open_(50.0)
    # The court as it was, no longer than its row: no drive makes it work.
    assert not open_(36.0) and not open_(36.0, widened)


# --- the search ------------------------------------------------------------


def _searched(lot_ft: tuple[float, float]) -> Fit:
    box = shapely.box(0, 0, *lot_ft)
    return fit_for(Fitter(box, angles=(0.0,)), pod4(), rules(), carved_rear_ft=0.0, street_deg=(0.0,))


def test_the_first_court_the_ground_holds_is_taken(monkeypatch) -> None:
    monkeypatch.setattr(paper, "fixes", lambda shape: (WIDER, DEAD_END))
    # Turned end-on the pod is 25 across and 80 deep; the court is 43 beside
    # it as drawn, 50 with the wider aisle.
    wide, narrow = _searched((78.0, 85.0)), _searched((70.0, 85.0))
    assert wide.beside and wide.court_fix == WIDER
    assert narrow.beside and narrow.court_fix == DEAD_END


def test_a_court_no_room_serves_is_not_taken(monkeypatch) -> None:
    monkeypatch.setattr(paper, "fixes", lambda shape: ())
    assert not _searched((78.0, 85.0)).beside
    monkeypatch.setattr(paper, "fixes", lambda shape: turns.UNSEARCHED)
    asked = _searched((78.0, 85.0))
    assert asked.beside and asked.court_fix is None  # looked at, and never GREEN (below)


# --- no court is drawn that nobody asked about -----------------------------

#: Every arrangement a fit can stand its parking in, and where the car's turn
#: is asked of it. A column's cars back straight into the alley beside them.
LAYOUTS = {
    "row behind the building": {},
    "beside the building": {"beside": True},
    "the L": {"court_across_ft": 80.0},
}
NOT_ASKED = {"column along a side alley": {"column": True}}


@pytest.mark.parametrize("layout", sorted(LAYOUTS))
@pytest.mark.parametrize(
    "lot,values",
    [
        ({}, {}),
        ({"corner": True}, {"corner_access_street": "any", "parking_front_prohibited": False}),
    ],
)
def test_every_court_is_asked_whether_a_car_can_use_it(monkeypatch, layout, lot, values) -> None:
    """The car is asked of whichever court the plan stands: unusable is a
    miss, never asked is never GREEN."""
    from flats.tests.test_fire import facts, rules as resolved

    at = dataclasses.replace(
        facts(fire_route_ft=140.0, fire_route_tried=True, **lot), lot_sqft=40000, frontage_ft=200, lot_width_ft=200
    )
    got = resolved(parking_side_prohibited=False, **values)
    fit = Fit(
        fits=True, width_ft=80.0, depth_ft=25.0, best_depth_ft=200.0, slack_ft=100.0, across_ft=200.0,
        orientation=next(iter(paper.Orientation)), stalls=4, **LAYOUTS[layout],
    )
    for found, asked in ((turns.UNSEARCHED, "unchecked"), ((), "fails"), ((AS_DRAWN,), None)):
        monkeypatch.setattr(paper, "fixes", lambda shape, found=found: found)
        monkeypatch.setattr(paper._two_rows, "fixes", lambda shape, found=found: found)
        result = screen(got, at, pod4(), fit, policy=slack.load_policy(), relief=relief.load_policy())
        assert ("court_turns" in result.unchecked) is (asked == "unchecked"), layout
        assert any(c.check == "court_turns" for c in result.binds) is (asked == "fails"), layout
        assert asked is None or result.triage is not Triage.green


def test_a_new_arrangement_of_the_parking_says_where_its_turning_is_asked() -> None:
    """Fails when a fit learns to stand its parking some new way, or a new
    kind of court is priced, until it is listed above with the rest."""
    known = {
        "fits", "width_ft", "depth_ft", "best_depth_ft", "slack_ft", "angle_deg", "orientation",
        "width_short_ft", "depth_at_short_width_ft", "across_ft", "placement", "stalls", "court_fix",
        "side_yard_stated_fit",
    }
    named = {k for kw in (*LAYOUTS.values(), *NOT_ASKED.values()) for k in kw}
    assert {f.name for f in dataclasses.fields(Fit)} - known == named
    courts = {
        name
        for name, kind in vars(paper).items()
        if isinstance(kind, type) and dataclasses.is_dataclass(kind) and kind.__module__ == paper.__name__
        and {"stalls", "stall_ft"} <= {f.name for f in dataclasses.fields(kind)}
    }
    assert courts == {"Across", "Beside"}
    for name in courts:
        assert {"turns", "turn_shape", "fixes"} <= {f.name for f in dataclasses.fields(getattr(paper, name))}, name
    assert paper._COURT_CONFIGS == {ParkingConfig.rear_court}
