"""How far into a required yard each city lets the precast steps stand
(FOLLOWUPS 214; :mod:`flats.rules.step_projections`).

Every row is held to its stored code text: the cited file and lines exist,
every quote is on those lines, every printed length is printed there. Then
the reading: a city with no row keeps every setback whole, the tightest
reading of a unit stands, a street yard stays measured from a sidewalk
easement and never nearer than a utility easement, and a unit off the
ground its yards leave lands in a yard and is kept on the next placement.
"""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace

import pytest
import shapely

from flats.designs.model import StairRoom
from flats.fit.searches import Searches
from flats.foundation import settings as foundation_settings
from flats.geom.envelope import Setbacks
from flats.ingest import foundation_cap as fc
from flats.rules import step_projections as sp

pytestmark = pytest.mark.unit

FS = foundation_settings.load()


def _kept(jurisdiction, zone, risers):
    return sp.kept(jurisdiction, zone, risers, riser_in=FS.riser_in, handrail_risers=FS.handrail_risers)


def _kept_on(jurisdiction, zone, risers, observed):
    return sp.kept(jurisdiction, zone, risers, riser_in=FS.riser_in, handrail_risers=FS.handrail_risers,
                   observed=observed)


# --- the printed figures -----------------------------------------------------------


@pytest.mark.parametrize(("printed", "ft"), [
    ("2-1/2 feet", 2.5), ("30 inches", 2.5), ("three feet", 3.0), ("three-foot", 3.0), ("2½ ft.", 2.5),
    ("36 in", 3.0), ("24 inches", 2.0), ("5 ft.", 5.0), ("4 feet", 4.0), ("thirty-six inches", 3.0),
    ("5'", 5.0), ("2 ½ feet", 2.5),
])
def test_a_printed_length_reads_as_printed(printed, ft) -> None:
    assert sp.length_ft(printed) == pytest.approx(ft)


@pytest.mark.parametrize("printed", ["", "feet", "a few feet", "3 meters"])
def test_what_is_not_a_length_is_refused(printed) -> None:
    with pytest.raises(ValueError):
        sp.length_ft(printed)


ROWS = sp.rows()


def test_the_file_holds_the_cities_read() -> None:
    assert {r.jurisdiction for r in ROWS} == {
        "or/multnomah/portland", "or/multnomah/_unincorporated", "or/multnomah/gresham",
        "or/multnomah/troutdale", "or/multnomah/fairview", "or/multnomah/wood-village", "or/washington/_unincorporated",
        "or/washington/beaverton", "or/washington/hillsboro", "or/washington/cornelius",
        "or/washington/tigard", "or/washington/durham", "or/washington/king-city", "or/washington/sherwood",
        "or/clackamas/milwaukie", "or/clackamas/sandy", "or/clackamas/_unincorporated", "or/clackamas/canby",
        "or/clackamas/oregon-city", "or/clackamas/wilsonville", "or/clackamas/tualatin",
        "or/clackamas/west-linn", "or/washington/forest-grove", "or/clackamas/molalla",
    }
    assert len({r.id for r in ROWS}) == len(ROWS)
    assert {r.raw.get("kind", sp.STEPS) for r in ROWS} <= set(sp.KINDS)


@pytest.mark.parametrize("row", [r for r in ROWS if r.raw.get("kind") == sp.SILENT], ids=lambda r: r.id)
def test_a_silent_code_lets_the_steps_into_every_yard(row) -> None:
    """Steph 2026-11-27 (2026-11-27-steps-allowed-where-silent)."""
    assert set(row.yards) == set(sp.YARDS) and all(a.entire and a.from_line_ft is None for a in row.yards.values())
    assert row.up_to_in is None and row.over_in is None


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r.id)
def test_every_quote_is_on_the_cited_lines(row) -> None:
    text = sp.cited_text(row.cite).lower()
    assert row.quote, f"{row.id}: no quote"
    for q in row.quote:
        assert " ".join(q.split()).lower() in text, f"{row.id}: {q!r} not at {row.cite}"


def _lengths(row):
    for key in ("up_to", "over"):
        if row.raw.get(key) is not None:
            yield str(row.raw[key])
    for a in row.yards.values():
        for key in ("into", "from_line"):
            v = a.printed.get(key)
            if v is not None and v.strip().lower() != sp.ENTIRE and "percent" not in v:
                yield v


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r.id)
def test_every_printed_figure_is_printed_there(row) -> None:
    """The YAML holds the code's printed figure, not a derived one."""
    text = sp.cited_text(row.cite).lower()
    for v in _lengths(row):
        assert v.lower() in text, f"{row.id}: {v!r} not printed at {row.cite}"
    for a in row.yards.values():
        if a.share is not None:
            # As printed up to the word "percent": "20 percent", "twenty (20) percent".
            assert a.printed["into"].lower().split(" percent")[0] + " percent" in text


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r.id)
def test_every_zone_a_row_names_reads(row) -> None:
    zones = ["ANY"] if row.zones is None else sorted(row.zones)
    for z in zones:
        _kept(row.jurisdiction, z, range(1, 13))


# --- the reading ---------------------------------------------------------------------

SB = Setbacks(front_ft=10.0, side_ft=5.0, rear_ft=15.0)


def test_a_city_with_no_row_keeps_every_setback_whole() -> None:
    """Gladstone's only uncovered allowance sits under its accessory uses:
    Steph 2026-11-30, "No, keep blocked", so no row and every setback whole."""
    k = _kept("or/clackamas/gladstone", "R-7.2", range(1, 9))
    assert k.none and k.rows == ()
    assert sp.setbacks_kept(SB, k) == SB


@pytest.mark.parametrize(("jurisdiction", "zone"), [
    ("or/clackamas/gladstone", "R-7.2"), ("or/clackamas/happy-valley", "R5"),
    ("or/clackamas/estacada", "R-1"), ("or/washington/cornelius", "R-7"),
    ("or/washington/cornelius", "R-10"), ("or/washington/cornelius", "CR"),
])
def test_a_shed_section_allowance_does_not_reach_the_steps(jurisdiction, zone) -> None:
    """Steph 2026-11-30 ("No, keep blocked"): a step, porch or deck allowance
    printed only under the accessory-structure section does not cover a
    home's front steps. No row in these places: every setback whole, at every
    height."""
    k = _kept(jurisdiction, zone, range(1, 13))
    assert k.none and k.rows == ()
    assert sp.setbacks_kept(SB, k) == SB


def test_wood_village_precast_steps_count_as_attached() -> None:
    """Steph 2026-11-30 ("Yes, count as attached"): WVDC 210.330(C)(1) and
    220.330(B)(1) let attached uncovered stairways 5 ft into the front and
    2 1/2 ft into a side or rear setback, at any height; the street side
    stays whole. 235.320(B)(1) (TC) lets them 20 percent into every yard,
    never within three feet of a lot line."""
    j = "or/multnomah/wood-village"
    for zone in ("LR 7.5", "LR7.5", "LR 12", "MR 2", "MR4"):
        for risers in ([2], [FS.handrail_risers], [1, 8]):
            got = sp.setbacks_kept(SB, _kept(j, zone, risers))
            assert got.front_ft == pytest.approx(5.0), zone
            assert got.side_ft == pytest.approx(2.5), zone
            assert got.rear_ft == pytest.approx(12.5), zone
            assert got.street_side_ft == pytest.approx(SB.street_side_ft or SB.front_ft), zone
    tc = sp.setbacks_kept(SB, _kept(j, "TC", [2, FS.handrail_risers]))
    assert tc.front_ft == pytest.approx(8.0)
    assert tc.side_ft == pytest.approx(4.0)
    assert tc.rear_ft == pytest.approx(12.0)
    shallow = sp.setbacks_kept(dataclasses.replace(SB, side_ft=3.5), _kept(j, "TC", [2]))
    assert shallow.side_ft == pytest.approx(3.0)  # the three-foot floor
    # The zones that refuse the pod read no row.
    assert _kept(j, "NC", [2]).none and _kept(j, "GM", [2]).none


def test_a_zone_the_row_does_not_name_keeps_every_setback_whole() -> None:
    k = _kept("or/washington/cornelius", "R-7", range(1, 9))
    assert k.none


def test_portland_low_steps_take_the_whole_yard_and_a_railing_the_twenty_percent() -> None:
    """33.110: up to 2-1/2 ft anywhere in the setback; above it 20 percent
    of the depth, never nearer than three feet. A unit with a railing is
    read above any printed figure (the tightest reading stands)."""
    low = sp.setbacks_kept(SB, _kept("or/multnomah/portland", "R5", [2]))
    assert (low.front_ft, low.side_ft, low.rear_ft) == (0.0, 0.0, 0.0)
    high = sp.setbacks_kept(SB, _kept("or/multnomah/portland", "R5", [FS.handrail_risers]))
    assert high.front_ft == pytest.approx(8.0)
    assert high.side_ft == pytest.approx(4.0)  # 20 % of 5 ft; three feet from the line does not bind
    assert high.rear_ft == pytest.approx(12.0)


def test_the_tightest_reading_of_every_unit_stands() -> None:
    both = _kept("or/multnomah/portland", "R5", [1, FS.handrail_risers])
    assert sp.setbacks_kept(SB, both).front_ft == pytest.approx(8.0)


def test_a_street_yard_stays_off_the_sidewalk_and_the_utility_easement() -> None:
    k = _kept("or/multnomah/portland", "R5", [1])
    eased = dataclasses.replace(SB, front_ft=12.0)  # 10 ft from a 2 ft sidewalk easement
    assert sp.setbacks_kept(eased, k, sidewalk_ft=2.0).front_ft == pytest.approx(2.0)
    assert sp.setbacks_kept(eased, k, sidewalk_ft=2.0, easement_ft=5.0).front_ft == pytest.approx(5.0)
    # The side yard is no street yard: the easement does not floor it.
    assert sp.setbacks_kept(eased, k, easement_ft=5.0).side_ft == 0.0


def test_a_street_side_the_code_does_not_name_stays_whole() -> None:
    """Milwaukie 19.501.2.B names front, side and rear yards; a street side
    yard is its own yard and keeps its whole setback (the front's, where
    the code does not tell it apart)."""
    k = _kept("or/clackamas/milwaukie", "R-7", [2])
    got = sp.setbacks_kept(SB, k)
    assert got.front_ft == pytest.approx(7.0)
    assert got.street_side_ft == pytest.approx(10.0)
    assert got.side_ft == pytest.approx(3.0)


def test_washington_county_low_steps_take_the_whole_yard() -> None:
    """418-1.3 lets an uncovered ground level deck at or under 30 inches into
    any yard (a porch row, 2026-11-27-steps-count-as-porch): a unit under it
    takes every yard. A railed unit reads over 30 inches: 418-1.2 alone,
    30 inches into the front and 4 feet into the rear, the side whole."""
    j = "or/washington/_unincorporated"
    assert 3 * FS.riser_in <= 30.0 and FS.handrail_risers == 4
    low = sp.setbacks_kept(SB, _kept(j, "R-5", [3]))
    assert (low.front_ft, low.side_ft, low.rear_ft) == (0.0, 0.0, 0.0)
    tall = sp.setbacks_kept(SB, _kept(j, "R-5", [5]))
    assert (tall.front_ft, tall.side_ft, tall.rear_ft) == pytest.approx((7.5, 5.0, 11.0))


def test_portland_commercial_keeps_five_feet_only_off_a_residential_neighbour() -> None:
    """33.130.215.B.3: the 5 ft is owed only to a lot line abutting an RF -
    RM4 or RMP lot. A street line abuts no lot; a side or rear line keeps the
    5 ft unless every non-street line is measured against a non-residential
    zone (`abuts_nonresidential_zone` True). The code measures the surface:
    five risers is the first unit over 2-1/2 feet."""
    j, z = "or/multnomah/portland", "CM2"
    sb = Setbacks(front_ft=5.0, side_ft=10.0, rear_ft=10.0, street_side_ft=5.0)
    for observed in ({}, {"abuts_nonresidential_zone": False}):
        low = sp.setbacks_kept(sb, _kept_on(j, z, [2], observed))
        assert (low.front_ft, low.street_side_ft, low.side_ft, low.rear_ft) == pytest.approx((0.0, 0.0, 5.0, 5.0))
        tall = sp.setbacks_kept(sb, _kept_on(j, z, [5], observed))
        assert (tall.front_ft, tall.side_ft) == pytest.approx((4.0, 8.0))
    clear = {"abuts_nonresidential_zone": True}
    low = sp.setbacks_kept(sb, _kept_on(j, z, [2], clear))
    assert (low.side_ft, low.rear_ft) == (0.0, 0.0)
    tall = sp.setbacks_kept(sb, _kept_on(j, z, [5], clear))
    assert (tall.side_ft, tall.rear_ft) == pytest.approx((8.0, 8.0))


def test_every_row_that_holds_is_a_permission_and_the_most_generous_stands() -> None:
    """Clackamas VR-5/7: 903.06 keeps a deck 10 feet off the front line;
    note [14] lets a porch 4 feet into the front yard. On a 20 ft front
    the steps take 903.06's 10 ft; on a 12 ft front note [14]'s 8 ft."""
    k = _kept("or/clackamas/_unincorporated", "VR57", [2])
    assert sp.setbacks_kept(dataclasses.replace(SB, front_ft=20.0), k).front_ft == pytest.approx(10.0)
    assert sp.setbacks_kept(dataclasses.replace(SB, front_ft=12.0), k).front_ft == pytest.approx(8.0)
    # A railed unit is taller than 903.06's 30 inches: note [14] alone.
    tall = _kept("or/clackamas/_unincorporated", "VR57", [FS.handrail_risers])
    assert sp.setbacks_kept(dataclasses.replace(SB, front_ft=20.0), tall).front_ft == pytest.approx(16.0)


def test_the_specific_stairs_sentence_governs_the_side_yard() -> None:
    """Troutdale 5.020.B.2 names the stairs for the front and rear only: the
    side yard stays whole."""
    got = sp.setbacks_kept(SB, _kept("or/multnomah/troutdale", "LDR-1", [2, FS.handrail_risers]))
    assert got.front_ft == pytest.approx(5.0) and got.side_ft == pytest.approx(5.0)


def test_gresham_stairs_go_into_the_side_yards_too() -> None:
    """Steph 2026-11-30 (2026-11-30-gresham-stairs-side-yards): 9.0901.A.1
    ("front, side or rear yards") governs, not A.2 ("front and rear yards
    only"). Every yard is open to the steps, the street side as a side yard
    (Gresham's Side Lot Line is any line not a front or rear), low or railed;
    the street yards still stop at the assumed 8 ft utility easement."""
    sb = dataclasses.replace(SB, street_side_ft=10.0, side_larger_ft=10.0)
    assert {r.id for r in ROWS if r.jurisdiction == "or/multnomah/gresham"} == {"gre-9.0901.A.1"}
    for risers in ([1], [2, FS.handrail_risers], [FS.handrail_risers + 2]):
        k = _kept("or/multnomah/gresham", "LDR-7", risers)
        assert k.rows == ("gre-9.0901.A.1",)
        got = sp.setbacks_kept(sb, k)
        assert (got.front_ft, got.street_side_ft, got.side_ft, got.side_larger_ft, got.rear_ft) == pytest.approx(
            (0.0, 0.0, 0.0, 0.0, 0.0))
        held = sp.setbacks_kept(sb, k, easement_ft=8.0)
        assert (held.front_ft, held.street_side_ft, held.side_ft) == pytest.approx((8.0, 8.0, 0.0))


def test_a_fact_the_row_turns_on_must_be_measured() -> None:
    """West Linn 38.060 E and F stop at the Willamette Historic District; the
    row holds only where the traced district is measured False. Inside it,
    or where it is not measured, every setback stays whole."""
    j, z = "or/clackamas/west-linn", "R-7"
    sb = Setbacks(front_ft=20.0, side_ft=5.0, rear_ft=20.0)
    for observed in (None, {}, {"willamette_historic_district": True}):
        assert _kept_on(j, z, [2], observed).none
    out = {"willamette_historic_district": False}
    low = sp.setbacks_kept(sb, _kept_on(j, z, [2], out))
    assert (low.front_ft, low.side_ft, low.rear_ft) == pytest.approx((5.0, 3.0, 5.0))
    # A railed unit reads over 30 inches: F alone, five feet into the front
    # and rear; the side stays whole.
    tall = sp.setbacks_kept(sb, _kept_on(j, z, [FS.handrail_risers], out))
    assert (tall.front_ft, tall.side_ft, tall.rear_ft) == pytest.approx((15.0, 5.0, 15.0))


def test_a_when_fact_opens_the_row_only_where_measured_true() -> None:
    """South Hillsboro 12.65.130.B: 4 feet into the front and rear inside the
    traced plan district; off it, or unmeasured, the railed unit keeps the
    yard (12.50.130's 24 inches is its only other row)."""
    j, z = "or/washington/hillsboro", "R-7"
    tall = [FS.handrail_risers]
    assert sp.setbacks_kept(SB, _kept_on(j, z, tall, {})).front_ft == pytest.approx(10.0)
    assert sp.setbacks_kept(SB, _kept_on(j, z, tall, {"south_hillsboro_plan_district": False})) == SB
    got = sp.setbacks_kept(SB, _kept_on(j, z, tall, {"south_hillsboro_plan_district": True}))
    assert (got.front_ft, got.side_ft, got.rear_ft) == pytest.approx((6.0, 5.0, 11.0))
    mu = sp.setbacks_kept(SB, _kept_on(j, "MU-N", tall, {}))
    assert (mu.front_ft, mu.side_ft, mu.rear_ft) == pytest.approx((6.0, 5.0, 11.0))


def test_portland_ex_keeps_the_landscape_buffer() -> None:
    """33.140.215.B.4: low steps fully into the setback, a railed unit 20
    percent, and neither nearer than Table 140-3's 5 ft buffer on a side or
    rear line; a 0 setback stays 0."""
    sb = Setbacks(front_ft=0.0, side_ft=10.0, rear_ft=10.0)
    low = sp.setbacks_kept(sb, _kept("or/multnomah/portland", "EX", [2]))
    assert (low.front_ft, low.side_ft, low.rear_ft) == pytest.approx((0.0, 5.0, 5.0))
    tall = sp.setbacks_kept(sb, _kept("or/multnomah/portland", "EX", [FS.handrail_risers]))
    assert (tall.side_ft, tall.rear_ft) == pytest.approx((8.0, 8.0))
    zero = Setbacks(front_ft=0.0, side_ft=0.0, rear_ft=0.0)
    assert sp.setbacks_kept(zero, _kept("or/multnomah/portland", "EX", [2])) == zero


def test_a_row_naming_an_unregistered_fact_is_refused() -> None:
    with pytest.raises(KeyError):
        sp._row("or/x", {"id": "x", "zones": "all", "when": ["no_such_fact"], "yards": {"front": {"into": "entire"}},
                         "cite": "x#L1"})


def test_a_figure_the_page_wrapped_reads_as_printed() -> None:
    """33.140's "2-" / "1/2 feet" joins without a space."""
    assert "no more than 2-1/2 feet above the ground" in sp.cited_text("or/multnomah/portland/33.140.txt#L706-L707")


def test_the_stair_ground_reads_the_lot_s_facts(plain_lines) -> None:
    """stair_yards_of passes the lot's measured facts to the rows."""
    sb = Setbacks(front_ft=20.0, side_ft=5.0, rear_ft=20.0)
    inside = plain_lines.stair_yards_of(_screened("or/clackamas/west-linn", "R-7", setbacks=sb,
                                                  observed={"willamette_historic_district": True}))
    outside = plain_lines.stair_yards_of(_screened("or/clackamas/west-linn", "R-7", setbacks=sb,
                                                   observed={"willamette_historic_district": False}))
    assert inside.rule == "none" and "wl-38.060.E" in outside.rule
    assert outside.ground[2].area > inside.ground[2].area


def test_a_silent_zone_takes_the_whole_setback() -> None:
    got = sp.setbacks_kept(SB, _kept("or/washington/tigard", "TMU", [1, 6]))
    assert (got.front_ft, got.side_ft, got.rear_ft) == (0.0, 0.0, 0.0)


@pytest.mark.parametrize(("printed", "ft"), [
    ("ten (10) feet", 10.0), ("five (5) feet", 5.0), ("two and one-half feet", 2.5), ("eighteen inches", 1.5),
])
def test_a_code_s_doubled_numeral_reads_once(printed, ft) -> None:
    assert sp.length_ft(printed) == pytest.approx(ft)


def test_a_share_never_comes_nearer_than_its_floor() -> None:
    a = sp.Allowance(share=0.2, from_line_ft=3.0)
    assert a.kept_ft(10.0) == pytest.approx(8.0)
    assert a.kept_ft(3.5) == pytest.approx(3.0)
    assert a.kept_ft(2.0) == pytest.approx(2.0)  # never more than the setback itself
    assert sp.Allowance(from_line_ft=3.0).kept_ft(10.0) == pytest.approx(3.0)
    assert sp.Allowance(into_ft=2.5).kept_ft(2.0) == 0.0


def test_a_railing_reads_above_every_figure() -> None:
    assert sp.readings_in(3, riser_in=7.25, handrail_risers=4) == (21.75,)
    got = sp.readings_in(4, riser_in=7.25, handrail_risers=4)
    assert got[0] == pytest.approx(29.0) and math.isinf(got[1])


# --- where a unit lands ---------------------------------------------------------------

from flats.tests.test_stair_room import _door  # noqa: E402
from flats.tests.test_stair_room import green  # noqa: E402, F401  (the fixture)

from flats.foundation import model  # noqa: E402
from flats.foundation.frame import frame  # noqa: E402

RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
STREET = ((-50.0, -20.0, 150.0, -20.0),)
LOT = shapely.box(-10, -15, 100, 90)


def _room(doors, yards):
    fr = frame(RING, STREET)
    return fc.stair_room_of(fr, SimpleNamespace(doors=doors), FS, lot=LOT, court=None, lane=None,
                            standoff_ft=5.0, beside=False, yards=yards)


def test_a_unit_off_its_ground_lands_in_a_yard() -> None:
    """The building stands at the front setback; the steps may not project:
    the unit is on the lot but in the front yard."""
    ground = shapely.box(-5, 0, 95, 85)  # the front setback line on the wall
    got = _room([_door("front", 20.0, 2)], {0: ground})
    assert [h["hits"] for h in got["hits"]] == [fc.YARD]
    run = model.unit_run_in(2, FS) / 12
    assert got["need"]["lot_ft"] == pytest.approx(run, abs=0.01)
    assert got["need"][fc.YARD_RISERS] == 2


def test_a_unit_on_the_ground_its_yards_leave_has_room() -> None:
    near = shapely.box(-5, 0, 95, 85)
    open_ = shapely.box(-5, -10, 95, 85)  # the steps may use 10 ft of the yard
    got = _room([_door("front", 20.0, 2), _door("front", 60.0, 1)], {0: near, 1: open_, 2: open_})
    assert got["hits"] == [] and fc.YARD_RISERS not in got["need"]


def test_a_count_the_map_does_not_hold_reads_the_whole_setback() -> None:
    near = shapely.box(-5, 0, 95, 85)
    got = _room([_door("front", 20.0, 3)], {0: near, 1: shapely.box(-5, -10, 95, 85)})
    assert [h["hits"] for h in got["hits"]] == [fc.YARD]


def test_no_yards_reads_no_yard() -> None:
    got = _room([_door("front", 20.0, 2)], None)
    assert got["hits"] == []


def test_past_the_lot_line_is_not_also_a_yard() -> None:
    fr = frame(RING, STREET)
    got = fc.stair_room_of(fr, SimpleNamespace(doors=[_door("front", 20.0, 2)]), FS, lot=shapely.box(-10, -1, 100, 90),
                           court=None, lane=None, standoff_ft=5.0, beside=False, yards={0: shapely.box(-5, 0, 95, 85)})
    assert [h["hits"] for h in got["hits"]] == [fc.LOT_LINE]


def test_next_room_keeps_the_yards_a_unit_that_tall_needs(monkeypatch) -> None:
    room = StairRoom(lot_ft=4.5, passes=1)
    s = SimpleNamespace(design=SimpleNamespace(stairs=room), foundation={"stair_room": {
        "hits": [{"door": "front door 1", "risers": 2, "run_ft": 4.42, "hits": fc.YARD, "by_ft": 4.4}],
        "need": {"court_ft": 0.0, "flank_ft": 0.0, "lot_ft": 4.42, fc.YARD_RISERS: 2}}})
    got = fc.next_room(s)
    assert got == StairRoom(lot_ft=4.5, yard_risers=2, passes=2)
    again = SimpleNamespace(design=SimpleNamespace(stairs=got), foundation=s.foundation)
    assert fc.next_room(again) is None



# --- the ground the yards leave ----------------------------------------------------


def _square_edges(size=100.0):
    from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg

    ring = [(0.0, 0.0), (size, 0.0), (size, size), (0.0, size)]
    classes = [EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.side]
    out = tuple(Edge(x1=a[0], y1=a[1], x2=b[0], y2=b[1], length_ft=math.hypot(b[0] - a[0], b[1] - a[1]),
                     bearing_deg=bearing_deg(a[0], a[1], b[0], b[1]), cls=c)
                for a, b, c in zip(ring, ring[1:] + ring[:1], classes, strict=True))
    return LotEdges(tier=Tier.clean, edges=out, front_bearings=(out[0].bearing_deg,), frontage_ft=size,
                    convexity=1.0)


def _screened(jurisdiction, zone, *, setbacks=SB, stairs=None, observed=None):
    lot = shapely.box(0, 0, 100, 100)
    here = SimpleNamespace(lot_geom=lot, edges=_square_edges(), zone=zone, sidewalk_easement_ft=None,
                           facts=SimpleNamespace(easement_street_ft=None), observed=observed or {}, searches=Searches(),
                           others_way=SimpleNamespace(off=None))
    env = SimpleNamespace(geom=shapely.box(5, 10, 95, 85), setbacks=setbacks)
    return SimpleNamespace(envelope=env, rules=SimpleNamespace(jurisdiction=jurisdiction, zone=zone),
                           screened_on=None, lot=here, design=SimpleNamespace(stairs=stairs))


@pytest.fixture
def plain_lines(monkeypatch):
    from flats.ingest import quadfit

    monkeypatch.setattr(quadfit, "dedicated", lambda edges, rules, zone=None: edges)
    monkeypatch.setattr(quadfit, "lot_line_buffer_ft", lambda rules: 0.0)
    return quadfit


def test_the_ground_each_count_may_stand_on(plain_lines) -> None:
    """Portland R5 on a 100 ft square, 10/5/15 ft yards: low steps anywhere
    on the lot, a unit with a railing 20 percent into each yard, a count
    the map does not reach (key 0) kept out of every yard."""
    got = plain_lines.stair_yards_of(_screened("or/multnomah/portland", "R5"))
    # The street-entrance row (Steph 2026-12-14) is read for the street-facing ground.
    assert got.rule == "pdx-33.110-low, pdx-33.110-high, pdx-33.110-street-entrance"
    assert got.ground[0].area == pytest.approx(90 * 75, rel=0.01)
    assert got.ground[1].area == pytest.approx(100 * 100, rel=0.01)
    assert got.ground[FS.handrail_risers].area == pytest.approx(92 * 80, rel=0.01)
    assert got.ground[1] is got.ground[2]  # one cut per distinct reading


def test_a_silent_city_keeps_every_count_out_of_the_yards(plain_lines) -> None:
    got = plain_lines.stair_yards_of(_screened("or/clackamas/gladstone", "R-7.2"))
    assert got.rule == "none" and len({id(g) for g in got.ground.values()}) == 1
    assert got.ground[0].area == pytest.approx(90 * 75, rel=0.01)


def test_quadfit_envelope_is_the_ground_for_every_count(plain_lines) -> None:
    s = _screened("or/multnomah/portland", "R5", setbacks=None)
    got = plain_lines.stair_yards_of(s)
    assert list(got.ground) == [0] and got.ground[0] is s.envelope.geom


def test_the_kept_strip_stands_on_the_yards_of_every_count_up_to_the_tallest(plain_lines) -> None:
    room = StairRoom(lot_ft=6.0, yard_risers=FS.handrail_risers, passes=1)
    got = plain_lines.stair_lot_of(_screened("or/multnomah/portland", "R5", stairs=room))
    assert got.depth_ft == 6.0 and got.lot.area == pytest.approx(92 * 80, rel=0.01)
    # No yard hit: the lot line, as before FOLLOWUPS 214.
    lot_only = plain_lines.stair_lot_of(_screened("or/multnomah/portland", "R5", stairs=StairRoom(lot_ft=6.0)))
    assert lot_only.lot.area == pytest.approx(100 * 100)
    silent = plain_lines.stair_lot_of(_screened("or/clackamas/gladstone", "R-7.2", stairs=room))
    assert silent.lot.area == pytest.approx(90 * 75, rel=0.01)


# --- a row that turns on a judgement (FOLLOWUPS 271) ----------------------------------

JUDGED = [r for r in ROWS if r.judgement is not None]


def test_only_sherwood_s_open_stairways_turn_on_a_judgement() -> None:
    """Coordinator call 2026-12-13-steps-judgement-clear-objective."""
    assert [r.id for r in JUDGED] == ["sher-16.60.030.A"]


@pytest.mark.parametrize("row", JUDGED, ids=lambda r: r.id)
def test_a_judgement_is_the_code_s_own_words(row) -> None:
    assert " ".join(row.judgement.split()).lower() in sp.cited_text(row.cite).lower()


def test_a_judgement_row_is_read_only_where_asked() -> None:
    """Sherwood 16.60.030.A: open stairways into every part of a yard, read
    only where ORS 197A.400 reaches the lot (the caller's ``judged``)."""
    plain = _kept("or/washington/sherwood", "MDRL", range(1, 9))
    assert "sher-16.60.030.A" not in plain.rows
    assert plain.yard_ft("front", 20.0) == 20.0 and plain.yard_ft("side", 5.0) == 5.0
    judged = sp.kept("or/washington/sherwood", "MDRL", range(1, 9), riser_in=FS.riser_in,
                     handrail_risers=FS.handrail_risers, judged=True)
    assert "sher-16.60.030.A" in judged.rows
    for yard in sp.YARDS:
        assert judged.yard_ft(yard, 20.0) == 0.0, yard
    assert [r.id for r in sp.judged_rows("or/washington/sherwood", "MDRL")] == ["sher-16.60.030.A"]
    assert sp.judged_rows("or/multnomah/portland", "R5") == ()


def test_a_judgement_must_be_words() -> None:
    with pytest.raises(ValueError):
        sp._row("or/x", {"id": "x", "zones": "all", "judgement": " ", "yards": {"front": {"into": "entire"}},
                         "cite": "x#L1"})


def test_forest_grove_stairs_take_the_front_and_rear() -> None:
    """FDC 17.7.050.C.2, no distance printed: the whole front and rear; the
    side yards stay whole."""
    k = _kept("or/washington/forest-grove", "R-7", range(1, 9))
    assert k.rows == ("fg-17.7.050.C.2",)
    assert k.yard_ft("front", 20.0) == 0.0 and k.yard_ft("rear", 15.0) == 0.0
    assert k.yard_ft("side", 5.0) == 5.0


def test_molalla_low_steps_keep_thirty_six_inches() -> None:
    """MDC 17-2.2.050.A.2: steps up to 30 inches anywhere in a setback that
    keeps 36 inches; a taller or railed unit keeps the whole setback."""
    low = _kept("or/clackamas/molalla", "R-2", [2])
    for yard in sp.YARDS:
        assert low.yard_ft(yard, 20.0) == pytest.approx(3.0), yard
    tall = _kept("or/clackamas/molalla", "R-2", [6])
    assert tall.yard_ft("front", 20.0) == 20.0


def _judged_room(doors, yards, strict):
    fr = frame(RING, STREET)
    return fc.stair_room_of(fr, SimpleNamespace(doors=doors), FS, lot=LOT, court=None, lane=None,
                            standoff_ft=5.0, beside=False, yards=yards, strict_yards=strict)


def test_a_unit_with_room_only_by_the_judgement_is_listed() -> None:
    near = shapely.box(-5, 0, 95, 85)
    open_ = shapely.box(-5, -10, 95, 85)
    got = _judged_room([_door("front", 20.0, 2)], {0: near, 2: open_}, {0: near, 2: near})
    assert got["hits"] == [] and [h["door"] for h in got[fc.JUDGED]] == ["front door 1"]
    # The same ground both ways: nothing rests on the judgement.
    same = _judged_room([_door("front", 20.0, 2)], {0: near, 2: open_}, {0: near, 2: open_})
    assert fc.JUDGED not in same
    # Off the wide ground too: a yard hit, never a judgement.
    off = _judged_room([_door("front", 20.0, 2)], {0: near}, {0: near})
    assert [h["hits"] for h in off["hits"]] == [fc.YARD] and fc.JUDGED not in off


def _judged_screened(*, reach: bool, jurisdiction="or/washington/sherwood", zone="MDRL"):
    s = _screened(jurisdiction, zone, setbacks=Setbacks(front_ft=20.0, side_ft=5.0, rear_ft=20.0))
    s.rules = SimpleNamespace(jurisdiction=jurisdiction, zone=zone,
                              get=lambda k: True if k == "clear_objective_housing" else None)
    s.facts = SimpleNamespace(inside_ugb=reach, easement_street_ft=None)
    return s


def test_the_judgement_row_opens_the_yards_only_where_ors_197a_400_reaches(plain_lines) -> None:
    inside = plain_lines.stair_yards_of(_judged_screened(reach=True))
    assert "sher-16.60.030.A" in inside.rule and inside.strict is not None
    assert inside.ground[2].area == pytest.approx(100 * 100, rel=0.01)
    # Strict: the front whole, the rear to the deck sentence's five feet.
    assert inside.strict[2].area == pytest.approx(90 * 75, rel=0.01)
    outside = plain_lines.stair_yards_of(_judged_screened(reach=False))
    assert "sher-16.60.030.A" not in outside.rule and outside.strict is None
    assert outside.ground[2].area == pytest.approx(90 * 75, rel=0.01)
    # A place with no judgement row never asks the statute (Portland's rules
    # carry no clear_objective_housing; the stub has no `get` at all).
    assert plain_lines.stair_yards_of(_screened("or/multnomah/portland", "R5")).strict is None


def test_steps_on_the_judgement_are_green_with_clear_objective(green) -> None:  # noqa: F811
    """Coordinator call 2026-12-13-steps-judgement-clear-objective: the flag
    is CLEAR-OBJECTIVE, severity 2, so the lot stays GREEN beside it."""
    from flats.score import flags as flag_plan
    from flats.score.screen import CLEAR_OBJECTIVE

    facts = {"state": "fits", "stair_room": {"hits": [], "need": {}, "yard_rule": "sher-16.60.030.A",
                                             fc.JUDGED: [{"door": "front door 1", "risers": 2, "run_ft": 4.4}]}}
    flag = fc._judged_flag(green, facts)
    assert flag.code == "CLEAR-OBJECTIVE" and flag.by == CLEAR_OBJECTIVE
    assert flag.key.endswith("steps_judgement") and "sher-16.60.030.A" in flag.source
    assert flag_plan.severity_of(flag) < flag_plan.colour_rules().yellow_at_severity
    got = fc._apply(green.signed, facts, flag)
    assert [f.code for f in got.flags] == ["CLEAR-OBJECTIVE"]
    assert got.colour is flag_plan.Colour.green and got.triage is green.signed.triage
    assert fc._apply(got, facts, flag).flags == got.flags  # raised once
    assert fc._judged_flag(green, {"stair_room": {"hits": []}}) is None


def _placed_by_rows(monkeypatch, green, clears):  # noqa: F811
    """``foundation_checked`` with the cap faked: the first placement's steps
    land; a placement keeping room clears them where ``clears(rows)`` for the
    step rows read (quadfit._STEP_ROWS), else they land again. Returns the
    answer and the rows each cap was worked on."""
    import dataclasses

    from flats.ingest import quadfit
    from flats.tests.test_stair_room import HITS, NEED

    seen: list[str] = []

    def plain(lot, designs, **kw):
        return [dataclasses.replace(green, design=designs[0])]

    def cap(s, **kw):
        rows = quadfit._STEP_ROWS.get()
        seen.append(rows)
        hits = [] if s.design.stairs is not None and clears(rows) else HITS
        return dataclasses.replace(s, foundation={"state": "fits", "stair_room": {"hits": hits, "need": NEED}})

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    monkeypatch.setattr(quadfit, "stair_judged", lambda s, here=None: quadfit._STEP_ROWS.get() == "judged")
    monkeypatch.setattr(quadfit.step_projections, "rows_for", lambda *a, **k: ("a row",))
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (out,) = quadfit.foundation_checked(green.lot, [green.design], [green], **kw)
    return out, seen


def test_the_objective_rows_place_the_steps_first(green, monkeypatch) -> None:  # noqa: F811
    """steps-allowance-271 scan, 2S131BB05500: read first, the judgement row
    kept the building nearer the street, at doors near the cap (YELLOW), where
    the objective rows had placed it GREEN. Where the objective rows place the
    steps nothing else is worked."""
    out, seen = _placed_by_rows(monkeypatch, green, lambda rows: True)
    assert set(seen) == {"objective"}
    assert fc.STAIR_ROOM not in out.signed.reasons


def test_a_row_added_never_loses_a_placement_the_whole_yards_find(green, monkeypatch) -> None:  # noqa: F811
    """steps-allowance-271 scan, 1N436DB02300 (Forest Grove R-7): with no row
    every setback stood whole and the room search found the steps room
    (YELLOW); once 17.7.050.C.2 opened the rear the first placement's hits
    differed, the three-pass search widened in another order and ran out
    (RED). The search on the whole yards -- the old reading -- is worked where
    the rows' answer is worse, and the better colour kept."""
    from flats.score import flags as flag_plan

    out, seen = _placed_by_rows(monkeypatch, green, lambda rows: rows == "none")
    assert "objective" in seen and "none" in seen and "judged" not in seen
    assert fc.STAIR_ROOM not in out.signed.reasons
    assert out.signed.colour is flag_plan.Colour.green


def test_the_judgement_row_is_read_where_the_objective_rows_find_no_room(green, monkeypatch) -> None:  # noqa: F811
    from flats.score import flags as flag_plan

    out, seen = _placed_by_rows(monkeypatch, green, lambda rows: rows == "judged")
    assert seen.index("objective") < seen.index("none") < seen.index("judged")
    assert fc.STAIR_ROOM not in out.signed.reasons
    assert out.signed.colour is not flag_plan.Colour.red


def test_no_rows_keeps_every_setback_whole() -> None:
    """The ``none`` reading is a place with no row: Forest Grove's rear stands
    whole under it, opened under its rows."""
    from flats.rules.step_projections import Kept

    assert Kept({}, ()).yard_ft("rear", 15.0) == 15.0
    opened = sp.kept("or/washington/forest-grove", "R-7", range(1, 4), riser_in=FS.riser_in,
                     handrail_risers=FS.handrail_risers)
    assert opened.yard_ft("rear", 15.0) == 0.0


# --- Portland: each entrance's own stair in the street setback (Steph 2026-12-14) ---------------


def test_a_street_facing_entrance_s_stair_takes_the_whole_street_yard_at_any_height() -> None:
    """33.110.220.C.3.e: "stairways ... that lead to one entrance on the
    street-facing façade ... regardless of height above ground". Only the
    street yards open, and only for a unit at a street-facing door."""
    tall = FS.handrail_risers + 2  # over 2-1/2 ft, with a railing
    plain = _kept("or/multnomah/portland", "R5", [tall])
    facing = sp.kept("or/multnomah/portland", "R5", [tall], riser_in=FS.riser_in,
                     handrail_risers=FS.handrail_risers, street_facing=True)
    assert plain.yard_ft("front", 10.0) == pytest.approx(8.0)
    assert facing.yard_ft("front", 10.0) == 0.0 and facing.yard_ft("street_side", 10.0) == 0.0
    # The side and rear yards keep what they kept.
    for yard, depth in (("side", 5.0), ("rear", 15.0)):
        assert facing.yard_ft(yard, depth) == plain.yard_ft(yard, depth)
    assert "pdx-33.110-street-entrance" in facing.rows and "pdx-33.110-street-entrance" not in plain.rows
    for zone in ("RM2", "EX"):
        got = sp.kept("or/multnomah/portland", zone, [tall], riser_in=FS.riser_in,
                      handrail_risers=FS.handrail_risers, street_facing=True)
        assert got.yard_ft("front", 10.0) == 0.0
    # The commercial zones print no such sentence.
    cm = sp.kept("or/multnomah/portland", "CM2", [tall], riser_in=FS.riser_in,
                 handrail_risers=FS.handrail_risers, street_facing=True)
    assert cm.yard_ft("front", 10.0) == _kept("or/multnomah/portland", "CM2", [tall]).yard_ft("front", 10.0) > 0


def test_the_county_pockets_read_portland_s_sentence_the_same_way() -> None:
    """Coordinator call 2026-12-14 (rulings.yaml
    2026-12-14-multco-pockets-stairs-each-entrance): the pockets' 33.110 is
    Portland's word for word, so a street-facing entrance's unit takes the
    street yards there too; the county's own zones are not reached."""
    tall = FS.handrail_risers + 2
    j = "or/multnomah/_unincorporated"
    for zone in ("RF", "R20", "R10", "R7", "R5"):
        plain = _kept(j, zone, [tall])
        facing = sp.kept(j, zone, [tall], riser_in=FS.riser_in, handrail_risers=FS.handrail_risers,
                         street_facing=True)
        assert plain.yard_ft("front", 10.0) == pytest.approx(8.0)
        assert facing.yard_ft("front", 10.0) == 0.0 and facing.yard_ft("street_side", 10.0) == 0.0
        assert facing.yard_ft("rear", 15.0) == plain.yard_ft("rear", 15.0)
        assert "mult-33.110-street-entrance" in facing.rows
    for zone in ("LR7", "MR4", "UF20"):
        assert not sp.street_facing_rows(j, zone)


def test_a_street_entrance_row_names_only_the_street_yards() -> None:
    with pytest.raises(ValueError):
        sp._row("or/x", {"id": "x", "zones": "all", "leads_to": "street_facing_entrance",
                         "yards": {"rear": {"into": "entire"}}, "cite": "x#L1"})
    with pytest.raises(ValueError):
        sp._row("or/x", {"id": "x", "zones": "all", "leads_to": "any_entrance",
                         "yards": {"front": {"into": "entire"}}, "cite": "x#L1"})


@pytest.mark.parametrize(("street", "faces"), [
    ((-50.0, -20.0, 150.0, -20.0), True),     # in front of the wall, parallel
    ((-50.0, -60.0, 150.0, -10.0), True),     # in front, about 14 degrees off
    ((-50.0, -50.0, 50.0, 50.0), False),      # 45 degrees and more off: the line crosses the wall's front
    ((-20.0, -50.0, -20.0, 100.0), False),    # square to the wall
    ((-50.0, 120.0, 150.0, 120.0), False),    # behind the wall: it looks away
])
def test_a_wall_faces_a_street_it_looks_toward_within_45_degrees(street, faces) -> None:
    wall, out = (0.0, 0.0, 80.0, 0.0), (0.0, -1.0)
    assert sp.faces_a_street(wall, out, [street]) is faces


def test_the_45_degree_line_is_street_facing() -> None:
    assert sp.faces_a_street((0.0, 0.0, 10.0, 0.0), (0.0, -1.0), [(0.0, -10.0, 100.0, -110.0)])
    assert not sp.faces_a_street((0.0, 0.0, 10.0, 0.0), (0.0, -1.0), [(0.0, -10.0, 100.0, -111.0)])


#: The building stands on both setback lines: the front yard (y < 0) and the
#: rear yard (y > 25) are whole for an ordinary unit; a unit at a street-facing
#: door may use the whole front yard.
TIGHT = shapely.box(-5, 0, 95, 25)
WIDE = shapely.box(-5, -15, 95, 25)
FRONT_DOORS = [7.0, 33.0, 47.0, 73.0]


def _street_room(doors, street_lines):
    fr = frame(RING, STREET)
    return fc.stair_room_of(fr, SimpleNamespace(doors=doors), FS, lot=LOT, court=None, lane=None, standoff_ft=5.0,
                            beside=False, yards={0: TIGHT}, street_yards={0: WIDE}, street_lines=street_lines)


def test_four_entrance_stairs_stand_in_the_front_setback() -> None:
    """Each home's own steps (rulings.yaml 2026-12-14-pdx-stairs-each-entrance):
    the four front doors' units, each taller than 2-1/2 ft, all in the street
    setback, have room."""
    tall = FS.handrail_risers + 1
    got = _street_room([_door("front", x, tall) for x in FRONT_DOORS], STREET)
    assert got["hits"] == [] and fc.YARD_RISERS not in got["need"]
    assert [h["door"] for h in got[fc.STREET_ENTRANCE]] == [
        model.door_name(d, [_door("front", x, tall) for x in FRONT_DOORS])
        for d in [_door("front", x, tall) for x in FRONT_DOORS]
    ]


def test_a_stair_not_leading_to_a_street_facing_entrance_cannot_project() -> None:
    """The back doors' units run into the rear yard: no street-facing facade,
    so they keep the yard whole, while the front doors' units still stand."""
    doors = [_door("front", 20.0, 3), _door("back", 40.0, 3)]
    got = _street_room(doors, STREET)
    assert [(h["door"], h["hits"]) for h in got["hits"]] == [(model.door_name(doors[1], doors), fc.YARD)]
    assert [h["door"] for h in got[fc.STREET_ENTRANCE]] == [model.door_name(doors[0], doors)]


@pytest.mark.parametrize("lines", [
    (),                                           # no street lot line read
    ((-20.0, -50.0, -20.0, 100.0),),              # the street runs square to the door's wall
    ((-50.0, 120.0, 150.0, 120.0),),              # the street is behind the building
])
def test_a_front_door_on_a_wall_that_is_not_street_facing_keeps_the_yard(lines) -> None:
    got = _street_room([_door("front", 20.0, 3)], lines)
    assert [h["hits"] for h in got["hits"]] == [fc.YARD] and fc.STREET_ENTRANCE not in got


def test_a_street_entrance_stair_still_stays_on_the_lot() -> None:
    fr = frame(RING, STREET)
    got = fc.stair_room_of(fr, SimpleNamespace(doors=[_door("front", 20.0, 3)]), FS, lot=shapely.box(-10, -1, 100, 90),
                           court=None, lane=None, standoff_ft=5.0, beside=False, yards={0: TIGHT},
                           street_yards={0: WIDE}, street_lines=STREET)
    assert [h["hits"] for h in got["hits"]] == [fc.LOT_LINE]


def test_the_ground_a_street_facing_entrance_s_unit_may_stand_on(plain_lines) -> None:
    """Portland R5, 10/5/15 ft yards: a unit with a railing at a street-facing
    door takes the whole front yard and keeps the side and rear as before."""
    got = plain_lines.stair_yards_of(_screened("or/multnomah/portland", "R5"))
    assert got.street is not None and "pdx-33.110-street-entrance" in got.rule
    assert got.street[FS.handrail_risers].area == pytest.approx(92 * 88, rel=0.01)
    assert got.ground[FS.handrail_risers].area == pytest.approx(92 * 80, rel=0.01)
    # A city with no such row carries no street ground.
    assert plain_lines.stair_yards_of(_screened("or/clackamas/gladstone", "R-7.2")).street is None


def test_a_street_entrance_stair_never_costs_a_lot_its_colour(monkeypatch) -> None:
    """A first placement the street-entrance row clears is kept; where the
    room search without it found a better colour (the building moved back to
    lower doors), that answer stands (pdx-stairs-1214 scan: 1N1E22AB -04800
    went GREEN to YELLOW before this)."""
    from flats.ingest import quadfit
    from flats.score import flags as flag_plan

    def answer(colour, tag):
        view = SimpleNamespace(colour=colour, reasons=())
        return SimpleNamespace(signed=view, screening=view, tag=tag, spare=None, drawing=None,
                               lot=SimpleNamespace(plan_parking=None))

    first = SimpleNamespace(cap_untried=False)  # no parking cap waited (FOLLOWUPS 577)

    def one(lot, design, s, **kw):
        if quadfit._STREET_ENTRANCE_ON.get():
            quadfit._STREET_ENTRANCE_USED.get().append(True)
            return answer(flag_plan.Colour.yellow, "with")
        return answer(flag_plan.Colour.green, "without")

    # The spot search reads the rows the kept answer was read by.
    spots: list[bool] = []

    def spot(x, **kw):
        spots.append(quadfit._STREET_ENTRANCE_ON.get())
        return x

    monkeypatch.setattr(quadfit.passing_plan, "passing_spot", spot)
    monkeypatch.setattr(quadfit, "_foundation_one", one)
    kw = dict(rules=None, policy=None, relief=None, terrain=object())
    lot = SimpleNamespace(searches=SimpleNamespace(spent=False))
    got = quadfit.foundation_checked(lot, [None], [first], **kw)
    assert [g.tag for g in got] == ["without"] and spots == [False]

    def unused(lot, design, s, **kw):
        return answer(flag_plan.Colour.yellow, "on" if quadfit._STREET_ENTRANCE_ON.get() else "off")

    monkeypatch.setattr(quadfit, "_foundation_one", unused)
    got = quadfit.foundation_checked(lot, [None], [first], **kw)
    assert [g.tag for g in got] == ["on"] and spots == [False, True]  # not used: one search only

    # A lot that has had its share of looking keeps the answer it has (FOLLOWUPS 526).
    lot.searches.spent = True
    got = quadfit.foundation_checked(lot, [None], [first], **kw)
    assert [g.tag for g in got] == ["on"] and spots == [False, True]


# --- the half foot, the street entrance and the judgement together (rel20) ----------------------


def _run_ft(risers: int) -> float:
    return model.unit_run_in(risers, FS) / 12


def test_a_street_entrance_stair_a_hair_past_its_ground_is_tight_not_a_miss() -> None:
    """Both of Steph's rulings of 2026-12-14 at once: a street-facing door's
    unit 0.3 ft past the ground its own row opens (a utility easement keeps
    the last of the yard) is within the half foot of it; measured off the
    ordinary yard it would read as a miss of feet."""
    fr, run = frame(RING, STREET), _run_ft(3)
    front = RING[0][1]
    ordinary = shapely.box(-5, front, 95, 90)
    opened = shapely.box(-5, front - run + 0.3, 95, 90)
    kw = dict(lot=LOT, court=None, lane=None, standoff_ft=5.0, beside=False, yards={0: ordinary},
              street_lines=STREET)
    doors = SimpleNamespace(doors=[_door("front", 20.0, 3)])
    got = fc.stair_room_of(fr, doors, FS, street_yards={0: opened}, **kw)
    assert got["hits"] == [] and [h["hits"] for h in got["tight"]] == [fc.YARD]
    assert got["tight"][0]["by_ft"] <= fc.STAIR_TIGHT_FT
    assert [h["door"] for h in got[fc.STREET_ENTRANCE]] == ["front door 1"]
    # Past the half foot there, the ordinary yard's miss stands unchanged.
    short = fc.stair_room_of(fr, doors, FS, street_yards={0: shapely.box(-5, front - run + 1.5, 95, 90)}, **kw)
    plain = fc.stair_room_of(fr, doors, FS, **{**kw, "street_lines": ()})
    assert short == plain and [h["hits"] for h in short["hits"]] == [fc.YARD]


def test_room_within_the_half_foot_by_the_judgement_still_carries_it() -> None:
    """A landing 0.3 ft off the ground the judgement opens passes as tight,
    and still rests on the judgement: CLEAR-OBJECTIVE rides with it."""
    run, front = _run_ft(2), RING[0][1]
    strict = shapely.box(-5, front, 95, 90)
    opened = shapely.box(-5, front - run + 0.3, 95, 90)
    got = _judged_room([_door("front", 20.0, 2)], {0: opened}, {0: strict})
    assert got["hits"] == [] and [h["hits"] for h in got["tight"]] == [fc.YARD]
    assert [h["door"] for h in got[fc.JUDGED]] == ["front door 1"]
    # Tight on the strict ground itself: no judgement needed.
    same = _judged_room([_door("front", 20.0, 2)], {0: opened}, {0: shapely.box(-5, front - run + 0.4, 95, 90)})
    assert same["hits"] == [] and fc.JUDGED not in same


def test_a_hair_past_the_lot_line_does_not_excuse_a_whole_yard() -> None:
    """The half foot is past the lot line (Steph 2026-12-14), not through a
    yard the code keeps: steps 0.3 ft past the line where the setback stands
    whole land in the yard by feet."""
    fr, run, front = frame(RING, STREET), _run_ft(3), RING[0][1]
    lot = shapely.box(-10, front - run + 0.3, 100, 90)
    kw = dict(lot=lot, court=None, lane=None, standoff_ft=5.0, beside=False)
    doors = SimpleNamespace(doors=[_door("front", 20.0, 3)])
    whole = fc.stair_room_of(fr, doors, FS, yards={0: shapely.box(-5, front, 95, 80)}, **kw)
    assert {h["hits"] for h in whole["hits"]} == {fc.LOT_LINE, fc.YARD} and "tight" not in whole
    # The code lets steps into all of the yard: the hair past the line passes, listed once.
    open_ = fc.stair_room_of(fr, doors, FS, yards={0: lot}, **kw)
    assert open_["hits"] == [] and [h["hits"] for h in open_["tight"]] == [fc.LOT_LINE]


def test_a_wider_yard_row_never_lends_the_court_a_second_half_foot() -> None:
    """The half foot a tight fit and steps on the court share (coordinator
    2026-12-15) holds whatever the yards open: a judgement row and a street
    entrance's whole yard change where steps may stand in a yard, never what
    the fit already used up behind the wall."""
    fr, run, front = frame(RING, STREET), _run_ft(2), RING[0][1]
    back = max(p[1] for p in RING)
    near = back + run - 0.3  # the back unit runs 0.3 ft onto the stalls
    court = [[0.0, near], [92.0, near], [92.0, 85.0], [0.0, 85.0], [0.0, near]]
    strict, opened = shapely.box(-5, front, 95, 90), shapely.box(-5, front - 20, 95, 90)
    doors = SimpleNamespace(doors=[_door("front", 20.0, 2), _door("back", 20.0, 2)])
    lot = shapely.box(-10, front - 20, 100, 90)
    kw = dict(lot=lot, court=court, lane=None, standoff_ft=0.0, beside=False)
    for reading in (
        dict(yards={0: opened}, strict_yards={0: strict}),
        dict(yards={0: strict}, street_yards={0: opened}, street_lines=STREET),
        dict(yards={0: opened}),
        dict(yards={0: strict}, street_yards={0: opened}, strict_yards={0: strict}, street_lines=STREET),
    ):
        alone = fc.stair_room_of(fr, doors, FS, fit_miss_ft=0.1, **reading, **kw)
        assert alone["hits"] == [] and [h["hits"] for h in alone["tight"]] == [fc.COURT], reading
        both = fc.stair_room_of(fr, doors, FS, fit_miss_ft=0.4, **reading, **kw)
        assert [h["hits"] for h in both["hits"]] == [fc.COURT] and "tight" not in both, reading
        # Held YELLOW on the two together (foundation_cap.shared_only), and
        # what else the room rests on still rides with it.
        assert both["shared_ft"] == 0.4, reading
        assert {k: both.get(k) for k in (fc.JUDGED, fc.STREET_ENTRANCE)} == {
            k: alone.get(k) for k in (fc.JUDGED, fc.STREET_ENTRANCE)}, reading


def test_a_shared_half_foot_is_not_traded_for_a_judgement(green, monkeypatch) -> None:  # noqa: F811
    """An answer held YELLOW on the half foot the fit and the steps share is
    kept over the judgement row's YELLOW; a GREEN there is taken."""
    import dataclasses

    from flats.ingest import quadfit
    from flats.score import flags as flag_plan

    for found, wins in ((flag_plan.Colour.yellow, False), (flag_plan.Colour.green, True)):
        def answer(colour, reasons=()):
            view = SimpleNamespace(colour=colour, reasons=reasons)
            return SimpleNamespace(signed=view, screening=view, foundation=None, rules=green.rules, spare=None, drawing=None,
                                   lot=SimpleNamespace(plan_parking=None))

        held = answer(flag_plan.Colour.yellow, (fc.STAIR_SHARED,))
        judged = answer(found)
        monkeypatch.setattr(quadfit, "stair_judged", lambda s, here=None: True)
        monkeypatch.setattr(quadfit, "_foundation_one",
                            lambda *a, **k: judged if quadfit._STEP_ROWS.get() == "judged" else held)
        monkeypatch.setattr(quadfit.passing_plan, "passing_spot", lambda x, **kw: x)
        (out,) = quadfit.foundation_checked(
            green.lot, [green.design], [dataclasses.replace(green)], rules=None, policy=None, relief=None,
            terrain=object())
        assert out is (judged if wins else held)


def test_two_readings_of_one_lot_never_share_a_key(plain_lines) -> None:
    """The key names which setbacks each riser count keeps in each reading:
    the street entrance on, off and no row at all are three keys."""
    from flats.ingest import quadfit

    s = _screened("or/multnomah/portland", "R5")
    on = plain_lines.stair_yards_of(s)
    token = quadfit._STREET_ENTRANCE_ON.set(False)
    try:
        off = plain_lines.stair_yards_of(s)
    finally:
        quadfit._STREET_ENTRANCE_ON.reset(token)
    token = quadfit._STEP_ROWS.set("none")
    try:
        none = plain_lines.stair_yards_of(s)
    finally:
        quadfit._STEP_ROWS.reset(token)
    assert on.street is not None and off.street is None and none.street is None
    assert len({on.key, off.key, none.key}) == 3
