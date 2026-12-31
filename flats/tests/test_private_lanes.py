"""A lane on private lots is held where its paving is measured too narrow or its
dead end was looked at and has no turnaround (FOLLOWUPS 587,
flats.geom.private_lanes; rulings.yaml 2026-12-28-private-lane-fire)."""

from __future__ import annotations

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.fit import fire, fire_roads, narrow_paving
from flats.geom import private_lanes
from flats.geom.curbs import StreetEdges
from flats.ingest import reader_holds
from flats.score import flags
from flats.tests.test_fire_roads import MAIN, ROW_FT, _index


def _lane(line: LineString, width: float | None = None, turn: str = "") -> private_lanes.Lane:
    return private_lanes.Lane("Test Ln", line, width, turn, "test", "2026-12-28")


#: A private lane 400 ft up the middle of one private lot: no gap to read.
LANE = LineString([(0, 0), (0, 400)])
LOTS = [box(-500, -125, 500, -25), box(-100, 25, 100, 500), box(-500, 25, -100, 500), box(100, 25, 500, 500)]


def _build(*lanes: private_lanes.Lane, ft: float = 150.0, city: list | None = None) -> list[fire_roads.Piece]:
    thin = narrow_paving.thin(StreetEdges.build(widths=private_lanes.widths(lanes)), 20.0, more=())
    return fire_roads.build(
        [*MAIN, LANE], [1400, 1400, 1700], [], LOTS, [True] * len(LOTS), dead_end_ft=ft, row_ft=ROW_FT,
        thin=thin, ends=private_lanes.Ends(lanes),
        measured=private_lanes.measured(StreetEdges.build(widths=city or []), lanes),
    )


def test_a_lane_nobody_measured_carries_no_green() -> None:
    """1S101DC04000 went GREEN on a lane no list held, 10 ft wide (FOLLOWUPS 601)."""
    held = [p for p in _build() if not p.stand]
    # Nor has anybody looked at its end, past the 150 ft a truck may back out of.
    assert {p.why for p in held} == {fire_roads.LANE_UNREAD, fire_roads.DEAD_END_UNSURE}
    # Only the ground on the private lot: the public street it leaves still stands.
    assert sum(p.geom.length for p in held) == pytest.approx(LANE.length - 25.0, abs=10.0)
    # YELLOW, never RED for this: FIRE-NARROW-STREET's reading drives it.
    assert all(p.row for p in held) and not any(p.free for p in held)


def test_a_lane_seen_wide_enough_with_room_at_its_end_is_driven() -> None:
    assert all(p.stand for p in _build(_lane(LANE, 20.0, "room")))
    # Or recorded so by the city; its end is still looked at.
    assert {p.why for p in _build(_lane(LANE, None, "room"), city=[(LANE, 24.0)])} == {""}


def test_a_dead_end_nobody_looked_at_is_not_taken_for_a_turnaround() -> None:
    held = [p for p in _build(_lane(LANE, 24.0)) if not p.stand]
    assert {p.why for p in held} == {fire_roads.DEAD_END_UNSURE}
    assert sum(p.geom.length for p in held) == pytest.approx(250.0)
    # FIRE-DEAD-END's reading drives it: YELLOW, never RED.
    assert all(p.free for p in held)


def test_part_of_a_lane_measured_leaves_the_rest_held() -> None:
    near = LineString([(0, 0), (0, 200)])
    held = [p for p in _build(_lane(near, 24.0), _lane(LineString([(0, 380), (0, 400)]), None, "room")) if not p.stand]
    assert {p.why for p in held} == {fire_roads.LANE_UNREAD}
    assert 150.0 < sum(p.geom.length for p in held) < 210.0


def test_a_public_street_between_lots_is_not_asked() -> None:
    lots = [box(-500, -125, 500, -25), box(-500, 25, -25, 600), box(25, 25, 500, 600)]
    pieces = fire_roads.build(
        [*MAIN, LANE], [1400, 1400, 1700], [], lots, [True] * 3, row_ft=ROW_FT, dead_end_ft=500.0,
        ends=private_lanes.Ends([]), measured=private_lanes.measured(None, []),
    )
    assert all(p.stand for p in pieces)


def test_a_lane_measured_under_20_ft_is_held_yellow_never_red() -> None:
    held = [p for p in _build(_lane(LANE, 18.0, "room")) if not p.stand]
    assert {p.why for p in held} <= {fire_roads.NARROW_PAVED, fire_roads.CUT_OFF_ROW} and held
    # The narrow-street reading (FIRE-NARROW-STREET) drives it as before.
    assert all(p.row for p in held) and not any(p.free for p in held)


def test_a_lane_narrower_than_any_street_is_held_too() -> None:
    """A city's figure under 10 ft is thrown out as no street's; a lane's is not."""
    assert any(p.why == fire_roads.NARROW_PAVED for p in _build(_lane(LANE, 8.0)))
    # Mapped, with no made way on the ground.
    assert any(p.why == fire_roads.NARROW_PAVED for p in _build(_lane(LANE, 0.0)))


def test_a_lane_that_dead_ends_past_the_length_with_no_turnaround_is_held() -> None:
    held = [p for p in _build(_lane(LANE, 24.0, "none")) if not p.stand]
    assert {p.why for p in held} == {fire_roads.DEAD_END}
    assert sum(p.geom.length for p in held) == pytest.approx(250.0)
    # FIRE-DEAD-END's reading drives it.
    assert all(p.free for p in held)
    # At Portland's 300 ft the truck goes 150 ft farther; at 400 all the way.
    assert sum(p.geom.length for p in _build(_lane(LANE, 24.0, "none"), ft=300.0) if not p.stand) == pytest.approx(100.0)
    assert all(p.stand for p in _build(_lane(LANE, 24.0, "none"), ft=400.0))


def test_the_hose_still_reaches_from_where_the_truck_can_stand() -> None:
    tree, geoms, walks = _index(_build(_lane(LANE, 18.0, "room")))
    near, far = fire.hose_offsets(np.array([[10.0, 60.0], [10.0, 390.0]]), tree, geoms, None, walks)[0]
    assert near < 155.0 < far


def test_two_looks_at_one_end_that_disagree_are_no_turnaround() -> None:
    ends = private_lanes.Ends([_lane(LANE, None, "room"), _lane(LANE, None, "none")])
    assert ends.at((0.0, 405.0)) == private_lanes.NONE
    assert ends.at((0.0, 380.0)) is None


def test_the_taxlots_say_first_what_they_can() -> None:
    """An end the fabric reads keeps its reading: a look only fills silence."""
    lots = [box(-500, -125, 500, -25), box(-500, 25, -60, 600), box(60, 25, 500, 600), box(-60, 500, 60, 600)]
    pieces = fire_roads.build(
        [*MAIN, LANE], [1400, 1400, 1700], [], lots, [True] * 4, ends=private_lanes.Ends([_lane(LANE, None, "none")]),
    )
    assert all(p.stand for p in pieces)


def test_the_table_reads_and_every_row_names_its_picture() -> None:
    lanes = private_lanes.load()
    assert lanes
    assert all(ln.source and ln.seen for ln in lanes)
    assert all(shapely.is_valid(ln.line) and ln.line.length > 5 for ln in lanes)


@pytest.mark.parametrize("row", [
    {"path": "1 2", "width_ft": "18"}, {"path": "1 2; 30 4", "turn": "maybe"}, {"path": "1 2; 30 4"},
    {"path": "1 2; 30 4", "width_ft": "180"}, {"path": "1 2; 30 4", "width_ft": "18", "source": ""},
])
def test_a_row_that_does_not_read_is_refused(row: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        private_lanes._lane({"name": "x", "width_ft": "", "turn": "", "source": "photo", "seen": "2026", **row}, "t")


def test_se_carlton_st_is_held_by_its_paving_not_by_name() -> None:
    """The two false GREENs of 2026-12-28 stood on 18 ft of paving, 395 ft to a dead end."""
    thin = narrow_paving.thin(None, 20.0)
    line = LineString([(7679590.0, 666734.5), (7679190.0, 666745.8)])
    at = fire_roads._stations(line)
    assert narrow_paving.beside(line, at, thin)[2:15].all()
    assert not {"1S2E15DD  -01700", "1S2E15DD  -02000"} & set(reader_holds.load())


def test_sw_75th_by_1s101dc04000_is_held_by_its_paving_and_its_end() -> None:
    """The lane past the lot was on no list and 1S101DC04000 went GREEN on it (FOLLOWUPS 601)."""
    mapped = LineString([(7624190.3, 678345.3), (7624184.6, 678236.4), (7624178.0, 677942.6)])
    (lane,) = [ln for ln in private_lanes.load() if ln.line.hausdorff_distance(mapped) < 1.0]
    assert lane.width_ft == 10 and private_lanes.Ends().at(mapped.coords[0]) == private_lanes.NONE
    held = [p for p in _build(_lane(LANE, lane.width_ft, lane.turn)) if not p.stand]
    assert sum(p.geom.length for p in held) == pytest.approx(LANE.length, abs=60.0)


def test_se_141st_is_no_way_for_a_truck() -> None:
    """Mapped as a street and not there: five lots went RED to YELLOW on it (FOLLOWUPS 611)."""
    mapped = LineString([(7684516.5, 666494.3), (7684486.4, 665625.1)])
    assert narrow_paving.beside(mapped, fire_roads._stations(mapped), narrow_paving.thin(None, 20.0))[1:-1].all()
    assert private_lanes.Ends().at(mapped.coords[-1]) == private_lanes.NONE


def test_the_lot_page_calls_no_street_private() -> None:
    """Some rows are public streets whose mapped line runs onto a private lot
    (SE Stephens, NE 155th, SE Briarfield): their lots' words may not say
    private, and say what was looked for."""
    kinds = flags.load_registry().types
    words = {c: kinds[c].description for c in ("FIRE-DEAD-END", "FIRE-NARROW-STREET")}
    assert not [c for c, w in words.items() if "private" in w.lower()]
    assert words["FIRE-DEAD-END"].startswith("Long dead-end street with nowhere seen for a fire truck to turn")


def test_a_yard_is_no_turnaround_and_a_street_s_own_end_is() -> None:
    """A second reader's corrections, 2026-12-28: the open ground at the end of
    SW Takena Ct is a home's yard; SE Briarfield ends in its own paved T."""
    lanes = private_lanes.load()
    takena = [ln for ln in lanes if "Takena" in ln.name]
    assert private_lanes.ROOM not in {ln.turn for ln in takena} and private_lanes.NONE in {ln.turn for ln in takena}
    assert min(ln.width_ft for ln in takena if ln.width_ft is not None) == 15.0
    assert {ln.turn for ln in lanes if "Briarfield" in ln.name} == {private_lanes.ROOM}
