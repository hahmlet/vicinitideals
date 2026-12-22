"""The city that requires almost no parking and regulates all of it.

Gladstone is the eighth city this corpus can dimension, and the reason it was
not the first is a ruling that got the question wrong. A crossref note stood in
this layer for weeks saying Chapter 17.48 need not be fetched, because the state
caps middle-housing parking at one space per unit and "this chapter can only
bind at or below the figure already screened against". Every word of that is
about HOW MANY. A parking chapter also says how big a stall is, how wide the
drive between two rows of them has to be, and how far back from the property
line the first one may sit. None of those is capped by anything, and 2,371 lots
sat undrawable behind an argument that never mentioned them.

The chapter states the split itself, in 17.48.010: parking "is not required
within" the Town Center boundary, a quarter mile of it, or half a mile of
McLoughlin Boulevard -- and then, in the next breath, "Any off-street parking
provided within these and other areas within the city must meet the standards of
this chapter." Required and regulated are two different questions and Gladstone
answers them in adjacent sentences.

What it holds is the widest stall in this corpus at nine and a half feet, a 24
foot aisle, a five-foot parking setback measured from any property line, and no
ceiling at all. And it settles "is a quadplex multi-household?" by counting, two
days after Troutdale settled the same word the same way: a multi-household
dwelling here is "designed for occupancy by five or more households".
"""

from __future__ import annotations

import pytest

from flats.encode.refusals import refusals
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import DWELLINGS
from flats.rules.loader import load_rules
from flats.rules.model import Layer

pytestmark = pytest.mark.unit

GLADSTONE = "or/clackamas/gladstone"
PARKING = "or/clackamas/gladstone/17.48.parking.txt"
DEFINITIONS = "or/clackamas/gladstone/17.06.definitions.txt"


@pytest.fixture(scope="module")
def gladstone() -> Layer:
    return load_rules()[GLADSTONE]


@pytest.fixture(scope="module")
def store() -> ProvenanceStore:
    return ProvenanceStore()


def _lines(store: ProvenanceStore, doc: str) -> list[str]:
    return store.load(doc).text.splitlines()


def test_a_waiver_of_the_requirement_is_not_a_waiver_of_the_standards(
    store: ProvenanceStore,
) -> None:
    """17.48.010, and the sentence that makes the old ruling wrong.

    The mandate exception is real and it is large -- three areas, one of them
    half a mile either side of a highway through a city four square miles in
    size. It waives the requirement to build parking. Subsection (3) then says
    what happens to the parking somebody builds anyway, which is everything
    this layer now encodes.
    """
    lines = _lines(store, PARKING)

    # eCode360 print since 2026-11-29 (FOLLOWUPS 218): a list label sits on
    # its own line, so the label and its words are pinned apart.
    assert lines[14].endswith("17.48.010. Applicability.")
    assert lines[18] == (
        "Off-street parking and loading standards shall apply to all development "
        "permits, except:"
    )
    assert lines[20] == "(1)"
    assert lines[22] == "Off-street parking is not required within:"
    assert "Gladstone Town Center boundary" in lines[26]
    assert "One-quarter-mile" in lines[30]
    assert "One-half-mile of McLoughlin Boulevard" in lines[34]

    # The half the ruling never reached.
    assert lines[40] == "(3)"
    assert "must meet the standards of this chapter" in lines[42]
    assert "at the discretion of the property owner" in lines[42]


def test_a_quadplex_is_not_multi_household_here_and_the_code_says_so_with_a_number(
    store: ProvenanceStore,
) -> None:
    """17.06.141, counted rather than argued -- the second city in three days.

    Nothing turns on it for the space count: Table 1 asks one per dwelling unit
    of row (b) and one per dwelling unit of row (c), so the pod pays four either
    way. It turns on it for the bicycle standards, which are written for
    "multi-household residential" and would miss this building entirely if a
    parenthetical did not put it back.
    """
    lines = _lines(store, DEFINITIONS)

    # eCode360 print since 2026-11-29 (FOLLOWUPS 218).
    assert lines[298].endswith("17.06.141. Dwelling, multi-household.")
    assert "designed for occupancy by five or more households" in lines[303]

    assert lines[332].endswith("17.06.145. Dwelling, four-household or quadplex.")
    assert "four attached or detached dwelling units on a single lot" in lines[335]

    assert DWELLINGS == 4


def test_the_pod_takes_the_named_row_and_the_row_has_no_ceiling(
    gladstone: Layer, store: ProvenanceStore
) -> None:
    """Table 1(1)(b), which names a quadplex and then declines to cap it.

    `exempt` and not absence: the chapter builds the whole maximum apparatus --
    a Zone A and a Zone B defined for the purpose, five kinds of space exempt
    from the maxima, a rule for developments that already exceed one and a
    variance path out of one -- and points none of it at this row.
    """
    lines = _lines(store, PARKING)

    # eCode360 print since 2026-11-29 (FOLLOWUPS 218).
    assert lines[271] == "Duplex, Triplex, Quadplex, Townhouse, Cottage"
    assert lines[272] == "1 space per dwelling unit"
    # The Zone A cell is two paragraphs; Zone B is the third line.
    assert lines[273] == "Min: None"
    assert lines[274] == "Max: None"
    assert lines[275] == "Not Applicable"

    assert gladstone.defaults["parking_min_per_unit"].value == 1
    assert gladstone.defaults["parking_max_per_unit"].exempt is True

    # The apparatus that makes the empty column a reading.
    assert "Zone A shall include those areas identified in GMC Section" in lines[198]
    assert "exempt from the maximum parking ratios" in lines[202]


ORD1545 = "or/clackamas/gladstone/amended/ord1545.txt"


def test_ordinance_1545_splits_the_row_and_one_per_unit_is_still_printed(
    gladstone: Layer, store: ProvenanceStore
) -> None:
    """FOLLOWUPS 156 (2026-11-10): the counts cite the table Ord. 1545 reprints.

    The codified row lumped duplex to cottage at one per unit. The reprint
    gives the townhouse its own row at "1 space per unit" and bands the
    quadplex by lot size, four spaces total over 6,999 sq ft. One per unit is
    the printed figure on both, and the smaller bands are the state cap's.
    """
    lines = _lines(store, ORD1545)

    assert lines[1617] == "17.48.030 Table 1"
    assert lines[1631] == "Townhouse"
    assert lines[1632] == "1 space per unit Not Applicable Not Applicable"
    assert lines[1633] == "(b) Triplex or Quadplex Lots 3,000-4,999 sf: 2"
    assert lines[1638] == "6,999 sf: 4 spaces total"
    assert lines[1639:1642] == ["Min: None", "Max: None", "Not Applicable"]

    floor = gladstone.defaults["parking_min_per_unit"]
    ceiling = gladstone.defaults["parking_max_per_unit"]
    assert floor.value == 1
    assert floor.prov.quote.startswith(ORD1545 + "#")
    assert ceiling.exempt is True
    assert ceiling.prov.quote.startswith(ORD1545 + "#")


def test_nine_and_a_half_feet_is_the_widest_stall_in_the_corpus(
    gladstone: Layer, store: ProvenanceStore
) -> None:
    """Table 2, 90 degrees. Half a foot wider than anyone else asks.

    Four stalls across a rear court is two feet of lot width Gladstone charges
    and no other city here does. Pinned as a corpus-wide superlative rather
    than as a number, because the thing worth knowing is that a lot which
    passes here would pass anywhere -- which is what makes encoding the
    dimensions the safe half of the design-review doubt.
    """
    lines = _lines(store, PARKING)
    # eCode360 print since 2026-11-29 (FOLLOWUPS 218).
    assert lines[620].split() == ["Parking", "Angle", "Stall", "Width", "Stall", "Depth", "Aisle", "Width"]
    assert lines[623].split() == ["90°", "9.5'", "18.0'", "24.0'"]

    assert gladstone.defaults["parking_stall_width_ft"].value == 9.5
    assert gladstone.defaults["parking_stall_depth_ft"].value == 18

    widest = {
        layer_id: layer.defaults["parking_stall_width_ft"].value
        for layer_id, layer in load_rules().items()
        if "parking_stall_width_ft" in layer.defaults
    }
    assert [k for k, v in widest.items() if v == max(widest.values())] == [GLADSTONE]


def test_the_aisle_is_one_figure_and_a_court_needs_sixty_feet(
    gladstone: Layer,
) -> None:
    """24 feet, stated once and not split by direction.

    So a one-way rear court is dimensioned off the two-way number the way
    Fairview's, West Linn's and Troutdale's are. A stall row, its aisle and a
    second stall row come to sixty feet of depth before any driveway reaches
    them -- one foot less than Troutdale, three more than Gresham.
    """
    assert gladstone.defaults["parking_aisle_one_way_ft"].value == 24
    assert gladstone.defaults["parking_aisle_two_way_ft"].value == 24

    depth = gladstone.defaults["parking_stall_depth_ft"].value
    aisle = gladstone.defaults["parking_aisle_two_way_ft"].value
    assert depth + aisle + depth == 60


def test_the_parking_setback_is_swallowed_by_every_setback_the_zones_state(
    gladstone: Layer, store: ProvenanceStore
) -> None:
    """17.48.040(2)(e), five feet off the property line, spelled not typed.

    The corpus holds the street half because that is the only half it has a
    field for. This pins why the missing half is inert rather than convenient:
    every side and rear setback in both zones is already larger than five. The
    day a Gladstone zone states a side yard under five, the refusal in the
    layer starts costing something and this test is where it will be noticed.
    """
    lines = _lines(store, PARKING)
    # eCode360 print since 2026-11-29 (FOLLOWUPS 218).
    assert "set back a minimum of five feet from the property line" in lines[585]
    assert "curb at least four inches high" in lines[585]

    assert gladstone.defaults["parking_street_setback_ft"].value == 5

    for name, zone in gladstone.zones.items():
        for field in ("setback_side_ft", "setback_rear_ft", "setback_front_ft"):
            value = zone.values.get(field)
            if value is None or value.value is None:
                continue
            if float(value.value) < 5 and gladstone.defaults["parking_lot_line_buffer_ft"].value >= 5:
                # C-2 (2026-10-08) states a zero side yard; the curb's five feet
                # off the line is then carried by `parking_lot_line_buffer_ft`.
                continue
            assert float(value.value) >= 5, (
                f"{name}.{field} is {value.value}, under the five feet a curb "
                "owes the property line -- the side/rear half of 17.48.040(2)(e) "
                "is refused in this layer and would now be binding"
            )


def test_the_forward_access_rule_stops_one_stall_short_of_this_building(
    gladstone: Layer, store: ProvenanceStore
) -> None:
    """17.48.040(2)(d): "groups of MORE THAN four parking spaces".

    Gresham asks every development for forward egress. Gladstone asks it of
    five stalls and up, and the pod owes exactly four -- one space per dwelling
    unit, four dwelling units. The arithmetic is pinned rather than the prose
    because it is one stall from binding, and the marketability tiers seat a
    fifth at 1.5 per unit.
    """
    lines = _lines(store, PARKING)
    # eCode360 print since 2026-11-29 (FOLLOWUPS 218): "(d)" on its own line.
    assert lines[579] == "(d)"
    assert lines[581].startswith("Groups of more than four parking spaces")
    assert "no backing movements" in lines[581]

    owed = gladstone.defaults["parking_min_per_unit"].value * DWELLINGS
    assert owed == 4
    assert not owed > 4


def test_gladstone_states_no_driveway_width_and_no_curb_cut_ceiling(
    gladstone: Layer,
) -> None:
    """Read and absent, which is a different claim from unread.

    Chapter 17.48 uses the word "driveway" five times and never to give one a
    width; neither dimensional chapter states one either. So a pod here is
    drawn with the design lane and nothing narrows it at the street -- unlike
    Gresham, where a 10 ft approach ceiling is the binding constraint on
    reaching a rear court at all.
    """
    for absent in (
        "driveway_min_width_one_way_ft",
        "driveway_min_width_two_way_ft",
        "driveway_approach_min_width_ft",
        "driveway_approach_max_width_ft",
        "parking_area_max_frontage_pct",
        "parking_front_prohibited",
        "open_space_min_pct",
        "open_space_min_sqft",
    ):
        assert absent not in gladstone.defaults


def test_the_chapter_refused_one_standard_for_every_number_it_gave_up() -> None:
    """Seven values encoded and seven refused, out of one chapter.

    Gladstone had no comment refusals at all before 17.48 was read, and for a
    fortnight every one of them was from it. Counted here as well as in the
    corpus-wide census so that a refusal quietly deleted from this layer fails
    a test named after this city rather than one named after arithmetic.

    The eighth arrived on 2026-09-03 from a different chapter -- 17.25.110,
    which hands a parcel containing a Habitat Conservation Area zero front,
    rear and side setbacks, refused because the only HCA boundary this screen
    has is a regional proxy and a proxy may take ground away but not hand it
    back. It is excluded from the seven rather than folded into them, because
    the sentence this test is making is about ONE chapter's exchange rate --
    seven numbers out, seven readings declined -- and a total that drifts with
    every unrelated reading stops making it. The total is pinned on the line
    below so deleting the eighth still fails here and not only in the census.

    Three more arrived on 2026-09-07 and they are the same kind of outsider as
    the eighth: the blind second reading found that this city's garage entrance
    setback -- R-7.2, R-5 and the R-10 placeholder -- had been quoted from
    17.10.065(6)(d) and 17.12.065(6)(d), which are cottage cluster garage door
    WIDTH maxima. Gladstone states no garage entrance setback anywhere in Title
    17, so the value came out and the reading went in. Excluded from the seven
    for the same reason 17.25 is: they are not 17.48's exchange rate.
    """
    mine = [r for r in refusals() if r.kind == "comments" and r.where == GLADSTONE]
    #: The chapters that are not 17.48. Named rather than counted, so a new
    #: refusal from a new chapter has to be admitted here on purpose.
    # 17.21 on 2026-10-29: the Downtown Core Overlay's upper-floor rule along
    # Portland Avenue (FOLLOWUPS 109 chunk 5), refused under the 2026-10-09
    # ruling that holds those lots open.
    # 17.76 on 2026-11-08: the Exceptions chapter, fetched and read (FOLLOWUPS
    # 105); every subsection relaxes, so it is a reading, not a refusal of 17.48.
    # 17.58 on 2026-11-18: Grading and Fill and Circulation (17.50), read whole
    # from Steph's saved code (FOLLOWUPS 204/205); a building-permit study and
    # unprinted spacing figures, so a reading, not a refusal of 17.48.
    # 17.50.020 on 2026-11-30 (dedicate-sandy-glad; rel16 pack round 2): its crossref
    # ruling moved into a READ AND NOT ENCODED comment beside Chapter 17.50's code
    # entry (with 17.50.020(6)'s walkway), a reading of 17.50, not a refusal of 17.48.
    # 17.42.030 on 2026-12-07 (crossref-6; rel18 pack round 1): Chapter 17.42
    # fetched and read beside its code entry (procedure, no dimension), a
    # reading of 17.42, not a refusal of 17.48.
    elsewhere = (
        "17.25", "17.10.065", "17.12.065", "R7.2", "17.21.040", "17.76", "17.58", "17.50.020",
        "17.42.030",
    )
    parking = [r for r in mine if not any(x in r.text for x in elsewhere)]
    # 7 -> 6 on 2026-10-02: the side and rear halves of 17.48.040(2)(e)
    # encoded as `parking_lot_line_buffer_ft`.
    assert len(parking) == 6
    # 10 -> 11 on 2026-10-29: 17.21.040(2), above.
    # 11 -> 12 on 2026-11-08: 17.76, above.
    # 12 -> 13 on 2026-11-18: 17.58 and 17.50, above.
    # 13 -> 14 on 2026-11-30: 17.50.020, above (dedicate-sandy-glad).
    # 14 -> 15 on 2026-12-07: 17.42.030, above (crossref-6).
    assert len(mine) == 15
    # 7 -> 10 on 2026-09-19: the three corner-lot placement fields (FOLLOWUPS 5).
    # 10 -> 11 on 2026-09-29: front_lot_line_through (FOLLOWUPS 6(i)).
    # 11 -> 12 on 2026-10-02: parking_lot_line_buffer_ft.
    # 12 -> 14 on 2026-11-05: parking_side_yard_allowed and _stated (FOLLOWUPS 146).
    # 14 -> 15 on 2026-11-08: entrance_faces_street (FOLLOWUPS 153).
    # 15 -> 18 on 2026-11-30 (dedicate-sandy-glad; rel16 pack round 2): the street dedication's
    # row_to_centerline_every_street_width_ft, _by_class and row_to_centerline_class_by.
    # 18 -> 20 on 2026-12-05 (flats/rulings-1205-strip): parking_lot_line_buffer_binds (the
    # strip designed in, Steph) and parking_lot_line_buffer_lane (17.48.040(2)(e) names spaces).
    # 20 -> 22 on 2026-12-22 (court-ahead-322): parking_behind_building_lines and its
    # _street, front (17.06.060, the front building line runs side line to side line).
    assert len(load_rules()[GLADSTONE].defaults) == 22
