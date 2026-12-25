"""Paper fit — the lot a design needs before any lot is looked at.

Two things are being pinned. That the answer is the *less demanding* of the
orientations, because a requirement stated for the worse one is a requirement
nobody has to meet. And that the plat path changes the answer: the same
building on the same zone needs a different lot depending on whether it is
permitted as one quadplex or as four townhouse lots, which is why that choice
belongs to the design rather than to whoever wrote the rule file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.designs.model import Design, Plat, StallBands
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score.paper import (
    ACROSS_BUILDING,
    ACROSS_COURT,
    ACROSS_MIN_WIDTH,
    BY_COVERAGE,
    BY_ENVELOPE,
    BY_LEFTOVER,
    BY_MIN_LOT,
    _pair,
    court_across,
    paper_fit,
    paved,
)
from flats.tests.signing import sign_encoded

pytestmark = pytest.mark.unit

GRESHAM = "or/41051-multnomah/4131250-gresham"

CITE = (
    "cite_default:\n"
    '  cite: "GRC 9.0100, Table 9.0100"\n'
    '  url: "https://example.gov/9.0100"\n'
    "  retrieved: 2026-08-14\n"
    "  quote: \"or/multnomah/gresham/9.0100.txt#L2\"\n"
)

#: Front 20, rear 20, side 5. The pod's six stalls at 9 ft are a 54 ft court,
#: and its lane is 12 ft; behind the building the court is 47 ft deep (5 ft
#: off the wall, an 18 ft stall, a 24 ft aisle). Broadside the envelope is
#: the building plus the lane (68) and the lot is 78 x 103; end-on the court
#: is wider than the building plus the lane (48), so the lot is 64 x 123 --
#: the smaller lot, and the one the answer should be about.
BASE: dict[str, object] = {
    "setback_front_ft": 20,
    "setback_rear_ft": 20,
    "setback_side_ft": 5,
}

POD = Design(
    id="pod56x36",
    version=1,
    label="56 x 36 quad",
    typology="townhome_rear_court",
    footprint={"width_ft": 56, "depth_ft": 36},
    units=4,
    stories=2,
    height_ft=26,
    parking={"stalls_per_unit": 1.5, "config": "rear_court"},
    delivery={"method": "panelized"},
)
SPLIT = POD.model_copy(update={"plat": Plat.unit_lots})


def rules(root: Path, draft: str, fields: dict[str, object]) -> RuleSet:
    """Resolve R5 with these standards. ``draft`` names one left unsigned.

    A value written as ``(base, per_unit)`` states the whole-building number
    and, as a variant keyed on ``unit_lots``, the number the code states for a
    townhouse lot — which is how a real encoding carries both.
    """
    body = ["  R5:\n"]
    for name, value in {**BASE, **fields}.items():
        if value is None:
            continue
        status = "" if name == draft else "      status: encoded\n"
        if isinstance(value, tuple):
            base, split = value
            body.append(
                f"    {name}:\n      value: {base}\n{status}"
                "      variants:\n"
                f"        - value: {split}\n"
                "          when: [unit_lots]\n"
                f"{'' if name == draft else '          status: encoded'}\n"
            )
            continue
        body.append(f"    {name}:\n      value: {value}\n{status}")
    path = root / f"{GRESHAM}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("label: Gresham\n" + CITE + "zones:\n" + "".join(body), encoding="utf-8")
    return RuleSet(sign_encoded(load_rules(root)))


def fit(root: Path, design: Design = POD, draft: str = "", **fields: object):
    zone = rules(root, draft, fields).resolve(GRESHAM, "R5", design.conditions)
    return paper_fit(design, zone)


# --- the shape of the lot --------------------------------------------


def test_the_cheaper_orientation_is_the_one_reported(tmp_path: Path) -> None:
    # Both depths carry the 47 ft rear court, which is deeper than the 20 ft
    # rear setback and so replaces it; both widths carry the court across or
    # the lane beside the building, whichever is wider: broadside 78 x 103 =
    # 8,034, end-on 64 x 123 = 7,872. Reporting the first would tell somebody
    # a lot they can build on is too small.
    got = fit(tmp_path)

    assert (got.min_width_ft, got.min_depth_ft) == (64, 123)
    assert got.orientation == "depth_facing"
    assert got.min_area_sqft == 7872
    assert got.binding == BY_ENVELOPE
    assert got.complete


def test_a_minimum_lot_area_above_the_envelope_is_what_binds(tmp_path: Path) -> None:
    # The envelope says 7,872 and the code says 9,000. The lot has to clear
    # both, and the page should say which one is the thing to argue with.
    got = fit(tmp_path, min_lot_sqft=9000)

    assert got.min_area_sqft == 9000
    assert got.binding == BY_MIN_LOT


def test_a_coverage_cap_states_a_lot_size_without_naming_one(tmp_path: Path) -> None:
    # 2,016 sq ft of building at 20% of the lot needs 10,080 sq ft of lot, and
    # no line in the code says 10,080.
    got = fit(tmp_path, min_lot_sqft=7000, max_coverage_pct=20)

    assert got.min_area_sqft == pytest.approx(10080)
    assert got.binding == BY_COVERAGE


def test_a_lot_width_minimum_widens_a_narrower_envelope(tmp_path: Path) -> None:
    # End-on, the court plus its side yards is 64 ft. Where the code sets a
    # 100 ft minimum lot width, 100 is the requirement and 64 is not.
    assert fit(tmp_path, min_lot_width_ft=100).min_width_ft == 100


def test_a_width_minimum_can_flip_which_orientation_is_cheaper(tmp_path: Path) -> None:
    # A 70 ft minimum costs nothing broadside — that lot is 78 wide already —
    # but end-on it lifts 64 to 70, and 70 x 123 loses to 78 x 103, so the
    # building turns to face the street.
    assert fit(tmp_path).orientation == "depth_facing"
    assert fit(tmp_path, min_lot_width_ft=70).orientation == "width_facing"


# --- what may be used ------------------------------------------------


def test_a_number_nobody_has_read_yet_is_used_and_named(tmp_path: Path) -> None:
    # A draft side setback is a number somebody typed and nobody has checked.
    # Refusing to use it would blank the page; using it silently would dress a
    # draft as a requirement. It is used, and the answer says it rests on it.
    got = fit(tmp_path, draft="setback_side_ft")

    assert got.min_width_ft == 64
    assert got.unsigned == ("setback_side_ft",)
    assert got.complete, "stated but unread is not missing"
    assert not got.signed
    assert not got.certain


def test_only_a_signed_and_complete_answer_is_certain(tmp_path: Path) -> None:
    got = fit(tmp_path)

    assert got.certain
    assert got.signed


def test_a_standard_the_zone_never_states_is_missing_not_unsigned(tmp_path: Path) -> None:
    # The whole point of the split: "the code has no such rule" and "nobody has
    # verified this rule" are different problems with different fixes.
    got = fit(tmp_path, setback_side_ft=None)

    assert got.unknown == ("setback_side_ft",)
    assert got.unsigned == ()
    assert got.min_width_ft is None
    assert not got.complete
    # Depth is unaffected — one missing standard does not void the others.
    assert got.min_depth_ft == 103


def test_an_orientation_that_could_not_be_costed_never_wins(tmp_path: Path) -> None:
    # With no envelope, both orientations tie on the area floor the code
    # states, and the answer is that floor rather than nothing.
    got = fit(tmp_path, setback_side_ft=None, min_lot_sqft=7000)

    assert got.min_area_sqft == 7000
    assert got.binding == BY_MIN_LOT


def test_the_standards_left_out_are_named_and_why(tmp_path: Path) -> None:
    # A street-side setback binds corner lots. Folding it into every answer
    # would overstate the frontage this design needs everywhere.
    got = fit(tmp_path)

    assert any("street_side" in x for x in got.excluded)
    assert any("frontage" in x for x in got.excluded)
    # A rear court is entered and left forward, so the two-way aisle is the
    # one that governs and the narrower one-way figure is never substituted.
    # Declared for the same reason as the garage below: an unread field with
    # no reason written against it reads exactly like one nobody noticed.
    assert any(x.startswith("parking_aisle_one_way_ft ") for x in got.excluded)
    # The lane beside the building is two-way for the same reason, and the
    # townhouse "maneuvering area" cap is a condition of a front-parking
    # option this design never takes. Both named, neither silent.
    assert any(x.startswith("driveway_min_width_one_way_ft ") for x in got.excluded)
    assert any(x.startswith("parking_maneuvering_max_width_ft ") for x in got.excluded)
    # The wall-to-stall standoff WAS on this list until 2026-09-17; it is
    # charged now (`court_depth`), and a field that is read may not also be
    # declared unread.
    assert not any("parking_building_buffer_ft" in x for x in got.excluded)


# --- height ----------------------------------------------------------


def test_height_is_checked_only_where_the_zone_states_a_limit(tmp_path: Path) -> None:
    assert fit(tmp_path).height_ok is None
    assert fit(tmp_path).fits_height, "no stated limit is not a failed one"


def test_a_two_storey_pod_fails_a_limit_it_exceeds(tmp_path: Path) -> None:
    got = fit(tmp_path, max_height_ft=25)

    assert got.height_ok is False
    assert not got.fits_height
    assert fit(tmp_path, max_height_ft=35).height_ok is True


# --- the plat path ---------------------------------------------------


def test_four_lots_need_four_of_the_codes_townhouse_minimum(tmp_path: Path) -> None:
    # The zone says 9,000 for a fourplex and 2,000 for a townhouse lot. Split,
    # the project needs four of the 2,000s; whole, it needs the 9,000.
    # The townhouse row makes the four lots townhouse lots, each fronting the
    # street, so the row of homes keeps its long side to the street and the
    # cheaper end-on envelope is not on offer: 78 x 103 = 8,034 binds above
    # the four 2,000s (Steph 2026-10-15; the bound of b1bd20ff).
    banded = {"min_lot_sqft": (9000, 2000)}

    split = fit(tmp_path, design=SPLIT, **banded)
    assert split.min_area_sqft == 8034
    assert split.orientation == "width_facing"
    assert fit(tmp_path, **banded).min_area_sqft == 9000


def test_the_fourplex_minimum_is_not_multiplied_into_a_townhouse_one(tmp_path: Path) -> None:
    # 7,000 sq ft is the lot a fourplex needs. On four lots it is not the
    # standard at all, and x4 would invent a 28,000 sq ft requirement out of
    # it. Where the code's townhouse row is not encoded, the honest answer is
    # that we do not have that standard — which is an encoding job, not a
    # number to guess.
    got = fit(tmp_path, design=SPLIT, min_lot_sqft=7000)

    assert "min_lot_sqft" in got.unknown
    assert got.min_area_sqft == 7872, "the envelope still answers"
    assert not got.complete


def test_shared_walls_do_not_multiply_the_side_yards(tmp_path: Path) -> None:
    # Only the two ends of the row see a side yard, whichever way it is
    # platted. Scaling setbacks with the lots would invent six yards.
    assert fit(tmp_path, design=SPLIT).min_depth_ft == fit(tmp_path).min_depth_ft
    assert fit(tmp_path, design=SPLIT).min_width_ft == 64


def test_the_coverage_cap_does_not_care_how_the_ground_is_divided(tmp_path: Path) -> None:
    # The same building over the same ground is the same share of it whether
    # that ground is one lot or four.
    whole = fit(tmp_path, max_coverage_pct=20)
    split = fit(tmp_path, design=SPLIT, max_coverage_pct=20)

    assert whole.min_area_sqft == split.min_area_sqft == pytest.approx(10080)


def test_the_plat_path_is_carried_on_the_answer(tmp_path: Path) -> None:
    # Two plat paths are two answers, and a page showing both must be able to
    # say which is which without asking the catalog again.
    assert fit(tmp_path).plat == "one_lot"
    assert fit(tmp_path, design=SPLIT).plat == "unit_lots"


def test_the_split_is_a_condition_the_rule_layer_can_read(tmp_path: Path) -> None:
    # A code that states a townhouse lot width separately needs to be told
    # which product this is. The design says so; nothing on the parcel can.
    assert "unit_lots" in SPLIT.conditions
    assert "unit_lots" not in POD.conditions


# --- the statute behind the plat path ---------------------------------
#
# Left to itself, the split path reported a hole in 76 of the 86 zones that
# allow a fourplex: no townhouse lot standard encoded, so no answer. The hole
# was never in the codes. Oregon answers it once, for all of them.


def test_the_parent_lots_minimum_governs_a_middle_housing_land_division(
    tmp_path: Path,
) -> None:
    # ORS 92.031(2)(b): the plan must comply with the regulations "applicable
    # to the original lot or parcel". One 9,000 sq ft lot meets the zone and
    # the four lots inside it inherit nothing further to meet.
    got = fit(
        tmp_path,
        design=SPLIT,
        min_lot_sqft=9000,
        land_division_parent_standards=True,
    )

    assert got.min_area_sqft == 9000
    assert got.complete, "the standard is stated; the statute says which one applies"


def test_the_parent_lot_rule_is_not_four_parent_lots(tmp_path: Path) -> None:
    # The failure this exists to prevent: reading "the original lot's standard
    # applies" as "and once per resulting lot". A city may not charge four
    # minimum lot sizes for splitting one building.
    whole = fit(tmp_path, min_lot_sqft=9000)
    split = fit(
        tmp_path, design=SPLIT, min_lot_sqft=9000, land_division_parent_standards=True
    )

    assert split.min_area_sqft == whole.min_area_sqft == 9000


def test_a_citys_own_townhouse_row_still_wins(tmp_path: Path) -> None:
    # The statute says which lot the zone's standards attach to. It does not
    # erase a townhouse lot standard a city states for a conventional
    # subdivision — a different path to the same building. Where the encoding
    # carries one, it is the one asked, four times.
    got = fit(
        tmp_path,
        design=SPLIT,
        min_lot_sqft=(9000, 2000),
        land_division_parent_standards=True,
    )

    # Four of the 2,000s, under the street-facing envelope (8,034): see
    # test_four_lots_need_four_of_the_codes_townhouse_minimum.
    assert got.min_area_sqft == 8034
    assert got.orientation == "width_facing"


def test_without_the_statute_the_split_path_still_admits_it_does_not_know(
    tmp_path: Path,
) -> None:
    # Not every jurisdiction is inside the middle-housing regime — outside a
    # UGB, under 1,000 people, unincorporated without urban services. Where no
    # layer states the rule, the answer stays "we do not have that standard".
    assert "min_lot_sqft" in fit(tmp_path, design=SPLIT, min_lot_sqft=7000).unknown


def test_the_one_lot_path_is_untouched_by_the_statute(tmp_path: Path) -> None:
    # It is a rule about land division. A quadplex on one lot divides nothing,
    # and its answer must not move because the flag is present.
    assert fit(tmp_path, min_lot_sqft=9000).min_area_sqft == fit(
        tmp_path, min_lot_sqft=9000, land_division_parent_standards=True
    ).min_area_sqft == 9000


# --- a code that regulates the pair, not either yard ---------------------


def test_a_combined_side_yard_is_spent_once_not_twice() -> None:
    """Lake Oswego's R-7.5 cell reads "Total 15, 5 min." Doubling the 5 would
    ask 10 feet of a lot the code asks 15 of; halving the 15 -- which is what
    the encoding used to do -- puts a number in the file that the document
    does not print."""
    assert _pair(5.0, 15.0) == 15.0
    # A floor that would push the pair wider than the stated total governs.
    assert _pair(8.0, 15.0) == 16.0
    # Either alone is what there is.
    assert _pair(5.0, None) == 10.0
    assert _pair(None, 15.0) == 15.0
    # Neither is an unknown requirement, not a free one.
    assert _pair(None, None) is None


# --- the parking court, and the ground it asks for -----------------------
#
# Until 2026-09-08 min_depth_ft was the footprint plus its two setbacks, as
# though the pod's six cars parked nowhere. These pin the two halves of the
# fix: that the court is charged at all, and that it is charged against the
# rear yard rather than on top of it.


def test_the_rear_court_is_charged_to_the_lot(tmp_path: Path) -> None:
    # 5 ft off the wall, 18 ft of stall and a 24 ft aisle is 47 ft behind the
    # building -- deeper than the 36 ft building itself, and more than the 20
    # ft rear setback it replaces. End-on: 56 deep + 20 front + 47 court.
    got = fit(tmp_path)

    assert got.parking_depth_ft == 47
    assert got.min_depth_ft == 123


def test_the_rear_yard_absorbs_the_court_rather_than_stacking_with_it(
    tmp_path: Path,
) -> None:
    # A required rear yard is land you may drive and park on. Summing them
    # would ask 62 ft of every lot in this zone and lose real land for a
    # prohibition no Oregon code read for this actually states.
    shallow = fit(tmp_path, setback_rear_ft=10)
    deep = fit(tmp_path, setback_rear_ft=60)

    assert shallow.min_depth_ft == 56 + 20 + 47, "the court governs, not the 10"
    assert deep.min_depth_ft == 56 + 20 + 60, "the setback governs, not the 47"


def test_a_city_that_asks_for_more_raises_the_court(tmp_path: Path) -> None:
    # Troutdale prints a 25 ft aisle and Oregon City a 19 ft stall. Where the
    # code asks more than the design assumes, the code is the answer.
    got = fit(tmp_path, parking_stall_depth_ft=19, parking_aisle_two_way_ft=25)

    assert got.parking_depth_ft == 5 + 19 + 25
    assert "parking_aisle_two_way_ft" in got.unsigned or got.complete


def test_a_city_that_states_a_narrower_aisle_is_followed(tmp_path: Path) -> None:
    # Portland's Table 266-4 prints a 20 ft aisle and a 16 ft stall at 90
    # degrees. A stated aisle governs, narrower than the design's 24 or wider
    # (Steph 2026-09-29/30: "Use 20 for Portland"); the stall keeps the
    # design's 18 as its floor, which nobody has ruled to give up.
    got = fit(tmp_path, parking_stall_depth_ft=16, parking_aisle_two_way_ft=20)

    assert got.parking_depth_ft == 5 + 18 + 20


def test_the_court_stands_off_the_rear_wall(tmp_path: Path) -> None:
    # A car does not park against a wall. The county drawing has always put
    # 5 ft between the building and the first stall, and until 2026-09-17 the
    # paper lot seated the stall on the wall and came out 5 ft shallower than
    # any site plan we would draw. The strip is the design's own; a zone
    # stating nothing about it still pays it.
    got = fit(tmp_path)

    assert POD.parking.building_gap_ft == 5
    assert got.parking_depth_ft == 5 + 18 + 24
    assert got.complete, "the standoff is the design's, not a missing standard"


def test_a_city_that_asks_for_a_wider_buffer_deepens_the_court(tmp_path: Path) -> None:
    # No city in the corpus asks more than the 5 ft drawn -- Fairview's 4 ft
    # is the only figure stated -- but the day one prints 8, the court is 8
    # off the wall and the answer says the zone supplied it.
    got = fit(tmp_path, parking_building_buffer_ft=8)

    assert got.parking_depth_ft == 8 + 18 + 24
    assert got.min_depth_ft == 56 + 20 + 50
    assert got.complete


def test_fairviews_four_foot_buffer_does_not_narrow_the_standoff(tmp_path: Path) -> None:
    # FMC 19.163.030(E)(3)(b): four feet between a parking area and the
    # building it serves. A legal minimum under the design's own 5 ft is not
    # a statement that the car may park a foot closer -- the same rule as the
    # 8.5 ft stall and the 20 ft aisle.
    got = fit(tmp_path, parking_building_buffer_ft=4)

    assert got.parking_depth_ft == 47


def test_a_city_that_states_no_aisle_is_not_an_unanswered_lot(tmp_path: Path) -> None:
    """Milwaukie and Wilsonville each dimension a parking space for this
    building and state no aisle at all, each on the record with the exclusion
    sentence quoted (Portland was a third until Steph adopted its 20 ft,
    2026-09-30). Refusing to answer for them would be the wrong
    caution: the pod still has to turn round, and ORS 197A.400 means a width
    nobody published is not a standard a court can fail against."""
    got = fit(tmp_path)

    assert "parking_aisle_two_way_ft" not in got.unknown
    assert got.complete
    assert got.parking_depth_ft == 47


def test_a_design_that_parks_on_the_street_is_charged_no_court(
    tmp_path: Path,
) -> None:
    # Gresham LDR-5 requires zero stalls. A design that takes that deal asks
    # the lot for nothing behind the building, and the old arithmetic returns.
    street = POD.model_copy(
        update={"parking": POD.parking.model_copy(update={"stalls_per_unit": StallBands.one(0)})}
    )
    got = fit(tmp_path, design=street)

    assert got.parking_depth_ft == 0.0
    assert got.min_depth_ft == 56 + 20 + 20
    # Nor for anything beside it: no court, no lane to reach one.
    assert (got.parking_width_ft, got.lane_ft, got.stalls) == (0.0, 0.0, 0)
    assert got.min_width_ft == 36 + 10
    assert got.width_binding == ACROSS_BUILDING


# --- the parking court, across the lot -----------------------------------
#
# Until 2026-09-17 the court was charged for its depth and not its width, and
# court_depth's own docstring said so: six stalls at 9 ft are 54 ft across,
# wider than the 36 ft end of the pod in front of them, and the lane down the
# building's flank that reaches them is 12 ft more beside the building. The
# county pipeline (quadfit s6s) has always drawn both inside the envelope, so
# no verdict rested on the gap; these pin the paper answer catching up.


def test_the_court_is_charged_across_the_lot(tmp_path: Path) -> None:
    # End-on the building is 36 ft and its lane makes 48; the six stalls
    # behind it are 54. The court is the wider, so the lot is 54 plus two
    # 5 ft side yards, and the answer says the court is what set it.
    got = fit(tmp_path)

    assert got.stalls == 6
    assert got.parking_width_ft == 54
    assert got.lane_ft == 12
    assert got.min_width_ft == 54 + 10
    assert got.width_binding == ACROSS_COURT


def test_the_lane_is_charged_beside_the_building_not_the_court(tmp_path: Path) -> None:
    # Turned to face the street by a 70 ft minimum, the building is 56 and its
    # lane makes 68 -- wider than the court, which sits behind both. The lot
    # is 68 plus the side yards, and the lane is never added to the 54.
    got = fit(tmp_path, min_lot_width_ft=70)

    assert got.orientation == "width_facing"
    assert got.min_width_ft == 56 + 12 + 10
    assert got.width_binding == ACROSS_BUILDING


def test_a_lot_width_minimum_above_both_is_named_as_the_binding_width(
    tmp_path: Path,
) -> None:
    got = fit(tmp_path, min_lot_width_ft=100)

    assert got.min_width_ft == 100
    assert got.width_binding == ACROSS_MIN_WIDTH


def test_a_city_that_asks_for_a_wider_stall_widens_the_court(tmp_path: Path) -> None:
    # Gladstone prints 9.5 ft. Six of them are 57, so the end-on lot is 67 x
    # 123 = 8,241 -- now more than 78 x 103 broadside -- and the building turns
    # to face the street. Six inches of stall moved the whole answer.
    got = fit(tmp_path, parking_stall_width_ft=9.5)

    assert got.parking_width_ft == 57
    assert got.orientation == "width_facing"
    assert got.min_width_ft == 78
    assert got.min_area_sqft == 8034 > 7872, "wider than the lot at 9 ft, either way round"


def test_a_citys_stated_narrower_stall_draws_a_narrower_court(
    tmp_path: Path,
) -> None:
    zone = rules(tmp_path, "", {"parking_stall_width_ft": 8.5}).resolve(
        GRESHAM, "R5", POD.conditions
    )
    across = court_across(POD, zone)
    got = fit(tmp_path, parking_stall_width_ft=8.5)

    # 2026-11-03: the stated 8.5 ft width now sets the court before turn fixes.
    assert across.turn_shape.stall_w_ft == 8.5
    assert across.width_ft == 6 * (8.5 + across.fix.stall_ft) + across.dead_end_ft
    assert got.parking_width_ft == across.width_ft


def test_a_citys_driveway_minimum_widens_the_lane_and_can_take_over(
    tmp_path: Path,
) -> None:
    # Happy Valley's two-way driveway is 20 ft. Beside the 36 ft end of the
    # pod that is 56 -- now wider than the 54 ft court -- so the lane, not
    # the court, sets the lot, and the answer says so.
    got = fit(tmp_path, driveway_min_width_two_way_ft=20)

    assert got.lane_ft == 20
    assert got.min_width_ft == 36 + 20 + 10
    assert got.width_binding == ACROSS_BUILDING
    # A narrower minimum (Portland prints 9) does not narrow the lane.
    assert fit(tmp_path, driveway_min_width_two_way_ft=9).lane_ft == 12


def test_a_parking_cap_narrows_the_court(tmp_path: Path) -> None:
    # Milwaukie caps this building at one stall per unit. A court the code
    # will not permit is not one the lot has to be wide enough for: four
    # stalls are 36 ft, narrower than the building and its lane, so the
    # building sets the width.
    got = fit(tmp_path, parking_max_per_unit=1)

    assert got.stalls == 4
    assert got.parking_width_ft == 36
    assert got.min_width_ft == 36 + 12 + 10
    assert got.width_binding == ACROSS_BUILDING
    # A cap above the design's six changes nothing (West Linn prints 2).
    assert fit(tmp_path, parking_max_per_unit=2).stalls == 6


def test_a_legal_minimum_above_the_design_widens_the_court(tmp_path: Path) -> None:
    # The design's 1.5 per unit is a marketability target. A code asking two
    # per unit is asking eight stalls, and the court is 72 ft.
    got = fit(tmp_path, parking_min_per_unit=2)

    assert got.stalls == 8
    assert got.parking_width_ft == 72
    assert got.min_width_ft == 72 + 10
    # A minimum below the design's target does not lower it.
    assert fit(tmp_path, parking_min_per_unit=1).stalls == 6


def test_a_fraction_of_a_stall_is_a_whole_cell(tmp_path: Path) -> None:
    # Portland's 1.35 per unit cap is 5.4 stalls on four units, which is five
    # cars, never five and two-fifths; and a design targeting 1.1 per unit
    # draws five cells, not 4.4.
    capped = fit(tmp_path, parking_max_per_unit=1.35)
    assert capped.stalls == 5
    assert capped.parking_width_ft == 45

    tight = POD.model_copy(
        update={"parking": POD.parking.model_copy(update={"stalls_per_unit": StallBands.one(1.1)})}
    )
    assert fit(tmp_path, design=tight).stalls == 5


def test_a_banded_design_is_charged_its_floor_and_the_rest_is_a_ceiling(
    tmp_path: Path,
) -> None:
    # The shipped pods since 2026-09-18: one stall per home is the least the
    # product is built with, so four is the row the lot is charged for -- 36
    # ft, the width of the pod's end, so the building and its lane set the
    # width. Six is what sells and eight the most drawn; neither is asked of
    # any lot. `most` is where the screen's seat count stops.
    banded = POD.model_copy(
        update={
            "parking": POD.parking.model_copy(
                update={"stalls_per_unit": StallBands(floor=1, target=1.5, preferred=2)}
            )
        }
    )
    got = fit(tmp_path, design=banded)

    assert got.stalls == 4
    assert got.parking_width_ft == 36
    assert got.min_width_ft == 36 + 12 + 10
    assert got.width_binding == ACROSS_BUILDING
    zone = rules(tmp_path, "", {}).resolve(GRESHAM, "R5", banded.conditions)
    across = court_across(banded, zone)
    assert (across.stalls, across.most, across.stall_ft) == (4, 8, 9.0)
    # The law raises the charge and the cap cuts both the charge and the
    # ceiling: Milwaukie's one per home leaves nothing to count past four.
    capped = rules(tmp_path, "", {"parking_max_per_unit": 1}).resolve(GRESHAM, "R5", banded.conditions)
    assert (court_across(banded, capped).stalls, court_across(banded, capped).most) == (4, 4)
    raised = rules(tmp_path, "", {"parking_min_per_unit": 1.5}).resolve(GRESHAM, "R5", banded.conditions)
    assert (court_across(banded, raised).stalls, court_across(banded, raised).most) == (6, 8)
    # Portland's 1.35 cap: five cells, and the ceiling is the same five.
    portland = rules(tmp_path, "", {"parking_max_per_unit": 1.35}).resolve(GRESHAM, "R5", banded.conditions)
    assert (court_across(banded, portland).stalls, court_across(banded, portland).most) == (4, 5)


def test_the_width_standards_are_named_where_the_answer_rests_on_them(
    tmp_path: Path,
) -> None:
    # Every figure read for the width is in `used`, so a draft one surfaces
    # as unsigned exactly as a draft setback does.
    for name, value in (
        ("parking_stall_width_ft", 9.5),
        ("driveway_min_width_two_way_ft", 20),
        ("parking_min_per_unit", 1),
        ("parking_max_per_unit", 2),
    ):
        got = fit(tmp_path, draft=name, **{name: value})
        assert got.unsigned == (name,), name
        assert got.complete, "stated but unread is not missing"


def test_the_court_width_is_the_designs_own_where_the_code_states_nothing(
    tmp_path: Path,
) -> None:
    # Eleven of fourteen layers print a 9 ft stall; none has to for the
    # answer to exist. The design carries its geometry, and a zone stating no
    # stall width, lane, floor or cap gets the drawing's figures and is not
    # reported as an unanswered lot.
    got = fit(tmp_path)

    assert got.complete
    assert got.certain
    assert (got.stalls, got.parking_width_ft, got.lane_ft) == (6, 54, 12)


def test_the_garage_setback_is_declared_left_out_not_silently_dropped(
    tmp_path: Path,
) -> None:
    """Ruled 2026-09-08. Sixty-six garage-entrance setbacks in ten cities were
    encoded and read by nothing, which is indistinguishable from an oversight
    until somebody writes down why. Naming it in the result is what makes
    `flats.encode.consumed` call it declared rather than silently unread."""
    got = fit(tmp_path)

    assert any(s.startswith("setback_garage_entrance_ft ") for s in got.excluded)


def test_the_townhouse_lane_ceiling_is_a_condition_of_a_branch_the_pod_does_not_take(
    tmp_path: Path,
) -> None:
    """Milwaukie's 10 ft (19.505.5.F.1.b) is not a ceiling on this lane.

    In all six codes that state it, "outdoor on-site parking and maneuvering
    areas do not exceed N ft wide on any lot" is one of the conditions a
    townhouse project must meet to be ALLOWED a front-facade garage, front-yard
    parking or a driveway in front of a townhouse. A project that does not
    meet them takes the other branch -- parking accessed on the back facade or
    in the rear yard, one consolidated driveway not in front of any townhouse
    -- which is this design exactly, and which states no width. Reading the
    10 as a cap on the side lane would refuse Milwaukie's townhouse plat for
    the very plan its code describes. So: stated or not, on four lots or one,
    the number moves nothing, and the answer says why it was left out."""
    from flats.designs.model import ParkingConfig, load_catalog

    without = fit(tmp_path, design=SPLIT)
    capped = fit(tmp_path, design=SPLIT, parking_maneuvering_max_width_ft=10)

    assert capped.lane_ft == without.lane_ft == 12
    assert (capped.min_width_ft, capped.min_depth_ft, capped.min_area_sqft) == (
        without.min_width_ft, without.min_depth_ft, without.min_area_sqft
    )
    assert capped.complete and capped.certain
    assert any(
        x.startswith("parking_maneuvering_max_width_ft ") and "front-parking" in x
        for x in capped.excluded
    )
    # The guard. A tuck_under design puts a garage on the front facade and a
    # side_drive design parks in the side yard, which the rear branch forbids
    # -- either is on the front-parking branch, where the cap is real.
    behind = {ParkingConfig.rear_court, ParkingConfig.street_only}
    for design in load_catalog():
        assert design.parking.config in behind, (
            f"{design.key} parks in front or beside -- parking_maneuvering_max_width_ft "
            "is no longer excludable, see PaperFit.excluded and court_across"
        )


def test_no_catalog_design_has_a_garage() -> None:
    """The guard on that ruling, and the reason it is safe to declare.

    "The pod has no garage" is a statement about our product, not about
    Oregon. It holds only while every design parks in a rear court or on the
    street -- add a tuck_under design and sixty-six real standards come back
    to life, so this fails on the day that happens rather than quietly
    screening a garage against nothing."""
    from flats.designs.model import ParkingConfig, load_catalog

    garaged = {ParkingConfig.tuck_under}
    for design in load_catalog():
        assert design.parking.config not in garaged, (
            f"{design.key} parks in a garage -- setback_garage_entrance_ft is no "
            "longer excludable, see PaperFit.excluded and HUMAN_TODO item 14"
        )


def test_every_approach_maximum_admits_one_car() -> None:
    """The guard on declaring the approach widths unread (PaperFit.excluded):
    a maximum curb cut narrower than one car's lane would refuse the pod's
    one drive, and would have to be screened. Walks every number filed under
    the field, variants included."""
    from pathlib import Path

    import yaml as _yaml

    root = Path(__file__).resolve().parents[1] / "config" / "jurisdictions"
    found: list[tuple[str, float]] = []

    def walk(node, where: str, inside: bool) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                here = inside or key == "driveway_approach_max_width_ft"
                if here and key in ("value", "driveway_approach_max_width_ft") and isinstance(
                    value, (int, float)
                ) and not isinstance(value, bool):
                    found.append((where, float(value)))
                walk(value, where, here)
        elif isinstance(node, list):
            for item in node:
                walk(item, where, inside)

    for path in root.rglob("*.yaml"):
        walk(_yaml.safe_load(path.read_text(encoding="utf-8")), path.stem, False)
    assert found, "no approach maximum found -- the walk is reading nothing"
    narrow = [(where, value) for where, value in found if value < 9.0]
    assert narrow == []


# --- what has to be left over (FOLLOWUPS 7, 2026-11-08) ---------------


def test_a_landscaping_share_sets_the_lot_the_leftover_needs(tmp_path: Path) -> None:
    # The screen asks the lot less the building and less the pavement to hold
    # the share; the paper lot is that sum read backwards. At 50 percent the
    # lot is twice what the building and the least pavement take.
    zone = rules(tmp_path, "", {"min_landscaped_pct": 50}).resolve(GRESHAM, "R5", POD.conditions)
    got = paper_fit(POD, zone)
    depth = next(d for o, _, d in POD.oriented() if o.value == got.orientation)
    pavement = paved(POD, zone, deep_ft=depth)
    assert pavement is not None and pavement > 0
    assert got.binding == BY_LEFTOVER
    assert got.min_area_sqft == pytest.approx((POD.ground_sqft + pavement) * 2.0)


def test_an_open_space_area_is_added_to_what_the_plan_takes(tmp_path: Path) -> None:
    plain = fit(tmp_path / "a")
    big = fit(tmp_path / "b", open_space_min_sqft=20000)
    assert big.binding == BY_LEFTOVER
    assert big.min_area_sqft > plain.min_area_sqft
    assert big.min_area_sqft > POD.ground_sqft + 20000


def test_no_leftover_standard_leaves_the_floor_as_it_was(tmp_path: Path) -> None:
    assert fit(tmp_path).binding != BY_LEFTOVER


def test_fairview_va_costs_its_waived_yards_and_its_landscaping() -> None:
    # FOLLOWUPS 7: Fairview VA waives the side and rear yards (19.125.040(F),
    # ``exempt: true``) and asks 25 percent landscaped (19.145.070). The paper
    # fit read the waived yards as unstated, never costed the envelope and
    # reported 3,102 sq ft -- the coverage floor alone, 2,016 / 0.65, a lot
    # with no room for the drive or the court. A waived yard is zero feet,
    # and what is left over must hold the quarter.
    from flats.designs.model import load_catalog

    ruleset = RuleSet(load_rules())
    design = next(d for d in load_catalog() if d.key.startswith("pod56x36"))
    zone = ruleset.resolve("or/multnomah/fairview", "VA", design.conditions)
    assert "setback_side_ft" in zone.exempted and "setback_rear_ft" in zone.exempted
    got = paper_fit(design, zone)
    assert "setback_side_ft" not in got.unknown
    assert "setback_rear_ft" not in got.unknown
    assert got.min_width_ft is not None and got.min_depth_ft is not None
    assert got.min_area_sqft > design.ground_sqft * 100.0 / 65.0 + 1000
    assert got.binding == BY_LEFTOVER


def test_a_lots_screen_works_each_court_out_once_and_says_the_same(tmp_path: Path, monkeypatch) -> None:
    """FOLLOWUPS 528: one lot's screen asks for the same courts some hundred
    thousand times. Another design, zone, alley, corner or fix is asked afresh,
    and nothing is held once the lot is done."""
    from flats.score import paper
    from flats.score.turns import Fix

    asked, real = [], paper._court_across
    monkeypatch.setattr(paper, "_court_across", lambda *a, **k: asked.append(1) or real(*a, **k))
    zone, other = (
        rules(tmp_path, "", {"parking_min_per_unit": n}).resolve(GRESHAM, "R5", POD.conditions) for n in (1, 1.5)
    )
    ways = [
        ((POD, zone), {}), ((POD, other), {}), ((POD.model_copy(), zone), {}), ((POD, zone), {"corner": True}),
        ((POD, zone), {"turning": False}), ((POD, zone), {"fix": Fix(aisle_ft=4.0)}),
        ((POD, zone, paper.Alley(at_rear=True)), {}),
    ]
    plain = [paper.court_across(*a, **k) for a, k in ways]
    assert len(asked) == len(ways)
    with paper.asked_once():
        assert [paper.court_across(*a, **k) for a, k in ways * 3] == plain * 3
        assert len(asked) == 2 * len(ways)
    paper.court_across(POD, zone)
    assert len(asked) == 2 * len(ways) + 1
