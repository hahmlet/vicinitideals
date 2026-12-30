"""The reach ledger: which encoded standards can move a verdict.

The load-bearing test here is :func:`test_the_silently_unread_set_is_the_one_
we_signed_up_for`. Everything else checks the reading is honest.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from flats.encode.consumed import Reach, reach, readers_by_field, render
from flats.rules.fields import FIELDS
from flats.score import paper

#: Every field the corpus encodes that no scoring module names, as of
#: 2026-09-08. This is not a wish list -- it is the record of what a reviewer's
#: care currently buys nothing, and it exists so that *adding* to it is a
#: deliberate act rather than a side effect. Two ways to make this test pass
#: when it fails, and they are not equivalent: teach a screen to read the
#: field, or write the field down here having decided it can wait.
#:
#: Four fields left this set on 2026-09-08, two by each route. `paper.court_depth`
#: now reads `parking_stall_depth_ft` and `parking_aisle_two_way_ft` to size the
#: rear court, so the "stalls are laid out by a stage that does not exist yet"
#: excuse no longer covers the two that set the court's *depth*. The other two --
#: `setback_garage_entrance_ft` and `parking_aisle_one_way_ft` -- are now
#: *declared* in `PaperFit.excluded` on a ruling: the pod has no garage and its
#: court is two-way. Declared is not the same as read, and that is the point --
#: a reason on the record can be argued with, and a silence cannot.
#:
#: What is left of the parking-geometry block is the part about a lot's
#: EDGES -- the approach at the curb, the share of the frontage a court may
#: take, the setback from the street -- which the paper lot has none of.
#: `open_space_min_sqft` was the other kind -- it held numbers the 2026-09-07
#: blind reading found misquoted, and nobody noticed because nothing read it.
#: READ since 2026-09-28 (FOLLOWUPS 7(a)), by the first route: `screen.py`
#: measures it against the lot less the building and the parking's pavement
#: (`paper.paved`), the same leftover the two percentage checks beside it now
#: read.
#:
#: Two more left on 2026-09-10, by the first route: `screen.py` now reads
#: `min_lot_depth_ft` and `max_lot_depth_ratio`. Thirty-eight zones in eight
#: jurisdictions state a minimum lot depth and not one had ever been compared
#: against a lot, because nothing in either pipeline measured a depth -- the
#: standards were encoded, cited, signed and then silently skipped, which is
#: the exact failure this set exists to make visible. `lotdims.py` takes the
#: measurement now, under each city's own definition of it; the ratio needs a
#: width as well as a depth and goes unchecked on a lot holding only one.
#:
#: One ARRIVED on 2026-09-13: `parking_alley_access_required`, the bool that
#: replaced four cities' "NOT ENCODED: access shall be taken from the alley"
#: notes the day `abuts_alley` was filled from quadfit's alley edges. It sits
#: here beside `parking_front_prohibited` for the same reason that one does:
#: both are read by the site plan on the quadfit side (`alley_access_required`
#: on the footprints row, pinned to this field by `BOOL_MIRRORED`), and no
#: FLATS screen lays out a driveway yet. Declared unread, not forgotten -- the
#: screen that takes it is the one that takes the whole driveway block.
#: READ since 2026-09-25 (FOLLOWUPS 4(b)): on a lot with an alley at the
#: rear the paper court drops the lane beside the building
#: (`paper.court_across`), and where `parking_alley_backout_ft` lets the alley
#: be the aisle the court is a stall plus the back-out shortfall.
#:
#: Six left on 2026-09-17, when the paper lot started charging the court's
#: WIDTH (`paper.court_across`). Three by the first route: `parking_stall_width_ft`
#: (six stalls side by side), `driveway_min_width_two_way_ft` (the lane down
#: the building's flank that reaches them) and `parking_max_per_unit` (a court
#: the code will not permit is not one the lot must be wide enough for --
#: Milwaukie's one-per-unit cap narrows the pod's court from 54 ft to 36).
#: Three by the second: `driveway_min_width_one_way_ft` (the lane is two-way,
#: as the aisle is), `parking_maneuvering_max_width_ft` (a condition of the
#: front-parking option on townhouse lots -- ruled 2026-09-17 after a day of
#: calling it a lane ceiling; the pod parks behind, on the branch that states
#: no width) and `parking_building_buffer_ft` --
#: which moved to the first route the same evening, when the court's depth
#: grew the 5 ft standoff off the rear wall and the buffer became the figure
#: that can raise it.
#:
#: Five left on 2026-09-28 (FOLLOWUPS 4(a)), when the screen learned the
#: court BESIDE the building (`paper.side_court`): `parking_side_prohibited`
#: (whether a court may stand there at all), `parking_front_prohibited` (on
#: a corner lot the flank may face a street; on an interior lot under the
#: ban the row stops at the rear wall), `parking_street_setback_ft` (the row
#: starts that far back of the street), and `parking_area_max_width_ft` /
#: `parking_area_max_frontage_pct` (the aisle and stall face the street).
#:
#: `setback_front_max_ft` left on 2026-10-21 (FOLLOWUPS 109): it is the band
#: the building's share of the street frontage is measured in
#: (`building_frontage_min_pct`).
#:
#: `min_building_separation_ft` left on 2026-10-22 (FOLLOWUPS 109 chunk 3): it
#: is the gap between pods counted side by side along a street one pod cannot
#: fill (`screen._pods_to_fill`, Steph's wide-lot ruling of 2026-10-21).
#:
#: `building_frontage_band_ft` left on 2026-11-04 (FOLLOWUPS 147): where a
#: zone states no maximum front setback, a stated band is what bounds the
#: building's share of the street frontage (`screen._stated_band`; South
#: Hillsboro's Active Use Streets, Table 12.65.850-1). Canby's band, read
#: where the share is measured (`quadfit.share_band`), came in 2026-10-29.
SILENTLY_UNREAD = frozenset(
    {
        "max_building_width_ft",
        # 2026-10-02: `parking_front_yard_max_pct` is checked
        # (`front_yard_vehicle_share`), and the approach widths are declared
        # in PaperFit.excluded (in the right of way; every maximum admits a
        # car, `test_every_approach_maximum_admits_one_car`).
        # 2026-09-19, FOLLOWUPS 5 slice A: the corner-lot placement fields.
        # `front_lot_line_corner` and `corner_access_street` left this set
        # 2026-09-26 (FOLLOWUPS 4(e)): the screen names a corner lot's front
        # as its code does (`paper.front_lot_line_rule`,
        # `flats.geom.corner`) and takes the driveway off the side street
        # where the code allows (`paper.side_street_fed`).
        # rel13 2026-11-28: two ARRIVED that the bridge reads, not a score
        # module, as `parking_alley_access_required` was: Portland's
        # `parking_behind_building_lines` (FOLLOWUPS 223; the drawing keeps the
        # court behind every street's building line, `quadfit.court_behind_lines`)
        # and Oregon City's `rear_lot_line_corner` (17.04.1000; the corner is
        # screened with each interior line as the rear and the worse kept,
        # `quadfit.corner_rear_plans`). Read where the plan is drawn; listed
        # here because no flats/score module names them.
        "parking_behind_building_lines",
        "rear_lot_line_corner",
        # 2026-12-05 (rel17 second pack, holds-reading): the strip that stands for
        # middle housing where the OAR cannot reach is read by the bridge
        # (`quadfit` strip re-read skips it), not by a flats/score module.
        "parking_lot_line_buffer_binds",
        # 2026-12-06 (rel17 fourth pack, rulings-1205-strip): Hillsboro's
        # 12.50.360.A.2 assigned-stall exemption is read by the bridge
        # (`quadfit.stalls_assigned`), not by a flats/score module.
        "parking_assigned_stalls_exempt",
        # 2026-12-08 (reread-gaps, Steph's rulings that day): both read by the
        # bridge where the plan is drawn, not by a flats/score module --
        # Estacada NCR's one named street for the building line
        # (`quadfit.court_behind_lines`) and Wilsonville's stall-free drive
        # throat (`quadfit.court_in_drive_throat`).
        "parking_behind_building_lines_street",
        "parking_drive_clear_ft",
        # 2026-12-17 (court-setback, rel20 move-read 1S2E17BD08000): read by
        # the bridge where the plan is drawn (`quadfit.court_setback_lines`:
        # Portland 33.266.120.C.2 and Canby 16.41.050 state the parking
        # setback of the front lot line only), not by a flats/score module.
        "parking_street_setback_front_only",
        # 2026-12-22 (front-max-323): read by the bridge
        # (`front_max_place.settled`: where the maximum is not measured to
        # the facade no building is placed for it), not by a flats/score module.
        "setback_front_max_measure",
        # 2026-12-12 (state-cutover-249, OAR 660-046-0220(2)(a)(B) in force
        # 2027-01-01): the zone's detached-house minimum is read by the
        # resolver's state parity rule (`Parity`, named from _state.yaml),
        # which clips `min_lot_sqft` to it; no flats/score module names it.
        "detached_min_lot_sqft",
    }
)


@pytest.fixture(scope="module")
def rows() -> list[Reach]:
    return reach()


def test_the_silently_unread_set_is_the_one_we_signed_up_for(rows):
    got = {r.field for r in rows if r.silent and r.stated}
    assert got == SILENTLY_UNREAD, (
        "the set of encoded-but-unread standards moved. Newly unread: "
        f"{sorted(got - SILENTLY_UNREAD)}; newly read: "
        f"{sorted(SILENTLY_UNREAD - got)}"
    )


def test_every_field_is_read_declared_or_silent_and_only_one(rows):
    for r in rows:
        assert sum((r.reached, bool(r.declared) and not r.reached, r.silent)) == 1


def test_the_registry_and_the_report_hold_the_same_fields(rows):
    assert {r.field for r in rows} == set(FIELDS)


def test_street_side_setback_is_read_on_corners_and_excluded_from_the_paper_width(rows):
    """95 values across 15 jurisdictions, and `paper.py` says why in the fit.

    Two things at once since 2026-09-28, and they agree. The paper lot's
    WIDTH still leaves it out on the record -- it binds corner lots only, and
    the paper lot has no corner. And `paper.paved` now READS it on a corner
    lot whose court is reached off the side street: the drive crosses that
    yard, and its pavement comes off the open space (FOLLOWUPS 7(a)). Both
    are "corner lots only", which is what the exclusion always said.
    """
    row = next(r for r in rows if r.field == "setback_street_side_ft")
    assert row.reached
    assert "flats/score/paper.py" in row.readers
    # The ledger files a module that both reads and declares a field as a
    # reader only, so the exclusion is looked for where it is written.
    source = Path(paper.__file__).read_text(encoding="utf-8")
    assert '"setback_street_side_ft (corner lots only)"' in source


def test_the_parking_minimum_and_the_maximum_are_both_read(rows):
    """The asymmetry the footnote re-read turned up, and its closing.

    Milwaukie caps middle housing at 0.5 spaces per unit on an arterial. That
    is tighter than the 1.0 we hold, and from 2026-09-07 to 2026-09-17 it
    could not produce a wrong answer for the single reason that nothing asked
    for the ceiling. The paper lot asks now: the cap cuts the stalls the
    court is drawn with, so a wrong ceiling is a wrong lot width. The screen
    still reads only the floor, which is the count a lot can fail.
    """
    by = {r.field: r for r in rows}
    assert by["parking_min_per_unit"].reached
    assert by["parking_max_per_unit"].reached
    assert "flats/score/paper.py" in by["parking_max_per_unit"].readers
    assert "flats/score/paper.py" in by["parking_min_per_unit"].readers


def test_the_court_is_read_on_both_axes(rows):
    """Depth (stall + aisle) since 2026-09-08, width (stall x count, and the
    lane beside the building) since 2026-09-17, and the standoff between the
    rear wall and the first stall since the same evening. A court read on one
    axis was the largest overstatement of what a lot could hold; read on one
    axis and a half it would be the second-largest."""
    by = {r.field: r for r in rows}
    for name in (
        "parking_stall_depth_ft",
        "parking_aisle_two_way_ft",
        "parking_stall_width_ft",
        "driveway_min_width_two_way_ft",
        "parking_building_buffer_ft",
    ):
        assert by[name].reached, name
        assert "flats/score/paper.py" in by[name].readers, name
    for name in (
        "driveway_min_width_one_way_ft",
        "parking_maneuvering_max_width_ft",
    ):
        assert not by[name].reached, name
        assert by[name].declared, f"{name} is unread with no reason on the record"


def test_a_field_stated_nowhere_carries_no_weight(rows):
    for r in rows:
        assert r.values == len(r.stated)
        assert r.layers <= r.values


def test_reading_finds_a_literal_wherever_it_is_written(tmp_path):
    root = tmp_path
    (root / "flats" / "score").mkdir(parents=True)
    (root / "flats" / "score" / "fake.py").write_text(
        textwrap.dedent(
            '''
            """A docstring naming max_far counts, on purpose."""
            USED = "max_height_ft"
            EXCLUDED = ("min_lot_depth_ft (not costed)",)
            '''
        ),
        encoding="utf-8",
    )
    read, declared = readers_by_field(root)
    assert "flats/score/fake.py" in read["max_height_ft"]
    assert "flats/score/fake.py" in declared["min_lot_depth_ft"]
    # A bare mention inside prose is a read, not a declaration: crude, and
    # crude towards over-reporting reach, which never invents a gap.
    assert "max_far" not in read


def test_no_consumer_tree_means_nothing_is_reached(tmp_path):
    read, declared = readers_by_field(tmp_path)
    assert read == {}
    assert declared == {}


def test_render_names_both_kinds_of_unread(rows):
    text = render(rows)
    assert "SILENTLY UNREAD" in text
    assert "UNREAD BUT DECLARED" in text
    assert "setback_street_side_ft" in text
    dark_only = render(rows, unreached_only=True)
    assert "REACHED\n" not in dark_only
