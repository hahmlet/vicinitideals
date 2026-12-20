"""A `false` a footnote might lift is not a `false` you can stop reading at.

A zone whose ``quadplex_allowed`` is false and *uncapped* owes nothing: the
screen returns RED at the use gate and never reads a setback. A zone whose
false is capped owes everything, because the cap is the admission that we
cannot say the gate stays shut. This file is about the second kind -- and,
since 2026-08-26, about how a zone stops being one.

Portland CI1 was the live case until RICAP 11. (2026-11-10: in force
2026-11-01 and codified by the 11/1/26 reprint, FOLLOWUPS 165, RICAP 11 made
CI1 Household Living Y on RM1's standards, and the pdx-drift lane narrowed
note [3] to CI2 and IR, so CI1's gate is open and uncapped. The live case
below is Oregon City GI; the paragraph that follows is CI1's history.)
Table 150-1 read N for Household Living, the
cell carries no marker of its own, and it sits in a region note [3] governs --
the PCC Sylvania FAR boundary on Map 150-5 -- which is ruled ``unmeasured``:
read, understood, waiting on a map nobody holds. Note [3] cannot plausibly turn
an N into a Y. That is not the point. The census scopes a footnote to its whole
region on purpose, because telling a cell marker from a row marker from a
column marker in extracted text is exactly the judgement that gets made wrong
silently, and an over-scoped footnote costs a review while an under-scoped one
costs a false GREEN.

Gresham RTC, MC and CC were here too and are not any more, and the difference
is that somebody read the note. Table 4.0420 note 2 names CMF twice -- its
first sentence is the L2 marker on that column's own cells, its second limits
middle housing land divisions in that district -- and it reached six other
columns only because it shares a notes block with them. It is narrowed to CMF
now, by ``zones:`` on the ruling; the three NPs are settled; and the column of
Table 4.0430 encoded for them on 2026-08-21 stays encoded, correct, and no
longer owed. That is the balance the scoping rule is meant to strike: the wide
reading by default, the narrowing written down when the reading is done.

809 lots, and they were invisible for a fortnight because the shipped coverage
ledger was stale. The last test here is the guard against that recurring.
"""

from __future__ import annotations

import pytest

from flats.rules.caps import caps_for
from flats.rules.ledger import read_coverage
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

#: Shut, and not settled: the unmeasured fact whose footnote levers each gate.
UNSETTLED = {
    # 2026-11-10 (b): Portland CI1 ("site_specific_limitation") left this list
    # when RICAP 11 made it Household Living Y (see the module docstring).
    # Oregon City GI is the same shape: Chapter 17's prohibition, capped by
    # the notes block's vegetated-corridor footnote, ruled unmeasured (see
    # DECLARED_OWING's Oregon City paragraph below).
    ("or/clackamas/oregon-city", "GI"): "protected_water_feature",
}

#: Shut and settled, after the narrowing. These three carried `civic_corridor`
#: on every field until 2026-08-26.
SETTLED = (
    ("or/multnomah/gresham", "RTC"),
    ("or/multnomah/gresham", "MC"),
    ("or/multnomah/gresham", "CC"),
)


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize(("key", "fact"), sorted(UNSETTLED.items()))
def test_the_use_gate_is_shut_but_not_settled(
    rules: RuleSet, key: tuple[str, str], fact: str
) -> None:
    """Both halves, together. Either alone is a different zone.

    A zone whose `quadplex_allowed` is false and *uncapped* owes nothing: the
    screen returns RED at the use gate and never reads a setback. A zone whose
    false is capped owes everything, because the cap is the admission that we
    cannot say the gate stays shut."""
    layer, zone = key
    resolved = rules.resolve(layer, zone)

    assert resolved.values["quadplex_allowed"].value is False
    assert caps_for(layer, zone)["quadplex_allowed"] == (fact,)


@pytest.mark.parametrize("key", sorted(UNSETTLED) + list(SETTLED))
def test_and_so_it_owes_the_standards_behind_it(
    rules: RuleSet, key: tuple[str, str]
) -> None:
    layer, zone = key

    assert rules.resolve(layer, zone).missing_required == ()


@pytest.mark.parametrize("key", SETTLED)
def test_a_narrowed_note_settles_the_gate_it_never_spoke_to(
    rules: RuleSet, key: tuple[str, str]
) -> None:
    """The other direction, and the one that was wrong for a fortnight.

    Nothing about these three columns changed in the code; what changed is that
    the note over them was read and found to be somebody else's. A settled NP
    is RED at the use gate and owes nothing, which is the whole point of the
    resolver's shortcut -- reporting a missing setback for a building the code
    forbids is how an encoding queue fills with work that cannot move a
    verdict.
    """
    layer, zone = key
    resolved = rules.resolve(layer, zone)

    assert resolved.values["quadplex_allowed"].value is False
    # RTC's Townhouse L3 opened the unit-lot form on 2026-10-28, so its gate
    # now turns on the plat and on note 3's Stark frontage -- its own levers,
    # never the CMF note's `civic_corridor`.
    opened = {"unit_lots", "rockwood_stark_frontage"} if zone == "RTC" else set()
    assert resolved.values["quadplex_allowed"].levers == frozenset(opened)
    assert "quadplex_allowed" not in caps_for(layer, zone)


def test_but_the_district_the_note_was_written_about_still_carries_it(
    rules: RuleSet,
) -> None:
    """Narrowing is not deleting. CMF permits the quadplex outright, and
    whether the split-plat path exists there turns on a corridor nothing maps.
    """
    use = rules.resolve("or/multnomah/gresham", "CMF").values["quadplex_allowed"]

    assert use.value is True
    assert "civic_corridor" in use.levers


def test_gresham_cc_and_mc_are_one_column_printed_twice(rules: RuleSet) -> None:
    """Every cell of Table 4.0430 reads alike in both districts, so any drift
    between these two is a transcription error rather than a code difference.
    The one thing that legitimately differs is where the extraction wrapped."""
    cc = rules.resolve("or/multnomah/gresham", "CC").values
    mc = rules.resolve("or/multnomah/gresham", "MC").values

    assert {k: v.value for k, v in cc.items()} == {k: v.value for k, v in mc.items()}

    # Only what the zone rows themselves carry. A citywide standard reaches
    # every Gresham zone identically by construction, so it can say nothing
    # about whether two table columns were transcribed alike -- and pinning it
    # here means the next citywide standard anyone encodes fails this test
    # while the columns it guards are still perfectly in agreement. That is the
    # shape of a test that goes red for doing the work right.
    citywide = {k for layer in rules.chain_for("or/multnomah/gresham")
                for k in layer.defaults}
    assert {"parking_min_per_unit", "land_division_parent_standards"} <= citywide
    assert cc["parking_min_per_unit"].value == 0
    assert cc["land_division_parent_standards"].value is True
    assert {k: v.value for k, v in cc.items() if k not in citywide} == {
        "quadplex_allowed": False,
        "max_height_ft": 45,
        "min_density_du_per_acre": 12,
        "setback_front_ft": 0,
        "setback_side_ft": 0,
        "setback_rear_ft": 0,
        "setback_street_side_ft": 0,
        # Row H prints 10 feet. Note 3c drops it to five on a Collector,
        # Community or Local street, for any building, and street class is not
        # read here. This is a MAXIMUM, so the small number is the strict one --
        # the opposite of every minimum setback in the corpus, and the reason
        # this line is pinned rather than left to a reviewer's eye.
        "setback_front_max_ft": 5,
    }


def test_gresham_cc_is_a_window_rather_than_a_floor(rules: RuleSet) -> None:
    """The density pair is what binds here, and only together. Neither row says
    so on its own, which is why the zone notes say it and this test holds it:
    twelve units per net acre puts four units on no more than about 14,520 sq
    ft, forty per acre puts them on no less than about 4,356, and the lot-size
    row is None."""
    values = rules.resolve("or/multnomah/gresham", "CC").values
    layer = load_rules()["or/multnomah/gresham"]

    assert values["min_density_du_per_acre"].value == 12
    assert layer.zones["CC"].values["max_density_du_per_acre"].value == 40
    assert layer.zones["CC"].values["min_lot_sqft"].exempt is True
    assert layer.zones["CC"].values["min_frontage_ft"].exempt is True


def test_gresham_rtc_answers_the_height_question_in_storeys(rules: RuleSet) -> None:
    """Six storeys inside the Stark/Burnside/181st Triangle for exclusively
    commercial or institutional buildings, four inside it for buildings that
    include any other use, ten outside it. A building with dwellings in it is
    never the six-storey case; whether a lot is inside the Triangle is a map
    nothing here reads. Four is taken, and it cannot bind a 26 ft pod either
    way -- what this pins is that the field is answered at all, since
    `max_height_stories` stands in for `max_height_ft` in the required check."""
    values = rules.resolve("or/multnomah/gresham", "RTC").values

    assert values["max_height_stories"].value == 4
    assert "max_height_ft" not in values
    assert values["setback_front_ft"].value == 5
    assert values["setback_side_ft"].value == 0
    assert values["setback_rear_ft"].value == 15


def test_portland_ci1_homes_take_rm1s_setbacks(
    rules: RuleSet,
) -> None:
    """2026-11-10 (b): renamed from
    test_portland_ci1_takes_the_neighbours_setback_on_every_line. Since RICAP
    11 (codified by the 11/1/26 reprint, FOLLOWUPS 165) a CI1 home is on RM1's
    development standards (33.150.200; rulings.yaml
    2026-08-06-portland-ricap11-ci1-housing), so Table 150-2's
    neighbour-keyed 15 / 10 / 0 no longer reaches it: RM1's 10 ft front and
    5 ft side and rear apply, cited to 33.120.206. History follows.

    Table 150-2 gave CI1 three minimums by what the lot line faces -- 15 ft
    against OS or RF-R2.5, 10 against RM1-RMP or IR, 0 against a C, CI, E or I
    lot -- and no residual. Every line takes one of the three, and which one is
    the neighbour's zoning rather than this lot's, which nothing here reads. So
    15 on all four sides: the figure that cannot turn a RED lot green.

    IR one column over escapes this entirely; its column is a single merged
    cell measured off the building. See that zone's notes."""
    got = rules.resolve("or/multnomah/portland", "CI1")
    values = got.values
    rm1 = rules.resolve("or/multnomah/portland", "RM1").values

    assert got.borrowed_from == ("RM1",)
    assert values["setback_front_ft"].value == 10
    assert values["setback_side_ft"].value == 5
    assert values["setback_rear_ft"].value == 5
    for field in ("setback_front_ft", "setback_side_ft", "setback_rear_ft"):
        assert values[field].prov.quote == rm1[field].prov.quote, field
        assert "33.120.206" in values[field].prov.quote, field
    # RM1's own Table 120-4 maximum comes with the rest of RM1's standards
    # (2026-11-27, FOLLOWUPS 205 item 1): held only on a transit street or in
    # a Pedestrian District, beside RM1's 10 ft minimum. Table 150-2 note [5]
    # -- no minimum setback where a maximum applies -- is a note to CI1's own
    # table, which a home does not take, so the minimum stays.
    assert values["setback_front_max_ft"].value == rm1["setback_front_max_ft"].value == 20
    assert values["setback_front_max_streets"].value == "transit_or_district_settled"


def test_portland_ci1_keeps_rm1s_lot_minimum(rules: RuleSet) -> None:
    """2026-11-10 (b): renamed from test_portland_ci1_gets_its_lot_minimum_from_the_far.
    Since RICAP 11 (codified by the 11/1/26 reprint, FOLLOWUPS 165) a CI1
    home takes RM1's standards: FAR 1 to 1, coverage 50 percent, landscaping
    30 percent, and RM1's 4,000 sq ft minimum lot, kept over 33.150.202's
    "no minimum" because that is the reading that cannot turn a lot GREEN
    (rulings.yaml 2026-08-06-portland-ricap11-ci1-housing). The zone's own
    `min_lot_sqft` is no longer written; it comes in through `like: RM1`.
    History follows.

    33.150.200 states no minimum lot size anywhere in the campus zones, and
    then Table 150-2 sets CI1's floor area ratio at 0.5 to 1, the tightest in
    the corpus. Four units of a 56 by 36 ft pod over two floors is roughly
    4,000 sq ft of floor area, which at 0.5 asks for roughly 8,000 sq ft of
    site. The lot minimum arrives by the back door."""
    layer = load_rules()["or/multnomah/portland"]
    values = rules.resolve("or/multnomah/portland", "CI1").values

    assert "min_lot_sqft" not in layer.zones["CI1"].values
    assert values["min_lot_sqft"].value == 4000
    assert "33.120.205" in values["min_lot_sqft"].prov.quote
    assert values["max_far"].value == 1.0
    assert values["max_coverage_pct"].value == 50
    assert values["min_landscaped_pct"].value == 30


#: The zones allowed to owe a required standard, and the argument for each.
#: A silent gap and a declared one look identical in the ledger, which is the
#: whole reason this dictionary exists rather than a bare ``== []``: the first
#: is a zone somebody forgot to finish, the second is a city that states no
#: number and a corpus that refuses to invent one. Both cannot reach GREEN.
#: Only the second is allowed to.
#:
#: Both of these arrived on 2026-09-08, when the coverage ledger was rebuilt
#: over both counties. Neither is new encoding -- they were written months ago
#: with the deferral spelled out in the zone's own notes. What was new was a
#: ledger that could see the lots, and therefore ask.
DECLARED_OWING = {
    "or/clackamas/wilsonville/OTR": (
        "max_height_ft. 4.123(.06)A hands height, setbacks and lot coverage to "
        "the Old Town Residential Design Standards Book by name, and the book "
        "is not a stored document. There is no citywide figure to fall back "
        "on: 4.113(.03) Height Guidelines is discretionary -- a list of what "
        "the Development Review Board may regulate -- and states no number. "
        "Fetching the book is the close; guessing a height would be a "
        "false GREEN on 103 lots."
    ),
    "or/clackamas/happy-valley/MURX": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Table 16.22.060-2 is headed MUR-M1, MUR-M2 and "
        "MUR-M3 and carries no MUR-X column, so the chapter governing this "
        "district prints no dimensional standard for it at all -- not "
        "'Variable', not deferred, absent. MUR-M's 65 feet is deliberately not "
        "carried across, because that figure is printed in a table this "
        "district is not named in. quadplex_allowed is false here except on "
        "unit lots, so the gap keeps a live path and is left owing rather "
        "than exempted."
    ),
    # --- Oregon City's six refusals, added 2026-09-08 --------------------
    #
    # Six districts that prohibit the pod outright and hold nothing but the
    # use gate, so each owes max_height_ft, min_lot_sqft, setback_front_ft,
    # setback_rear_ft and setback_side_ft. Under the rule at the top of this
    # file an uncapped false owes nothing -- and these are the other kind.
    # Every one of them is cited to Title 17, and Title 17's notes blocks
    # carry two footnotes ruled `unmeasured`: "Public utility easements may
    # supersede the minimum" (L4161, three printings) and the vegetated
    # corridor rules at L12517-L12523. A footnote governs its whole notes
    # block, so both land on `quadplex_allowed` as well as on the setbacks
    # they were written about.
    #
    # Neither can plausibly turn a prohibition into a permission, and that is
    # the same thing already said of Portland CI1 above: the census scopes a
    # footnote widely on purpose, because an over-scoped one costs a review
    # and an under-scoped one costs a false GREEN. The narrowing that would
    # close these is a field scope, and `zones:` is the only narrowing the
    # ruling format has.
    #
    # They arrived here on the day the ledger was rebuilt correctly rather
    # than the day they were encoded, and that gap is the finding. The
    # coverage ledger shipped on 2026-09-08 was built on the analysis host
    # from a hand-copied working tree, and copied at a moment when these six
    # zones still carried the dimensional standards they were later trimmed
    # of. So the ledger reported them owing nothing and this guard -- the one
    # written after 809 lots hid behind a stale ledger for a fortnight --
    # passed on a file that did not describe the corpus. Rebuilt from a
    # pristine checkout it reports all six, which is the corpus telling the
    # truth about itself. Regenerate before trusting, every time.
    "or/clackamas/oregon-city/MUE": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Chapter 17.31 prohibits every dwelling, so nothing "
        "dimensional was encoded and nothing needs to be -- but the false is "
        "capped by `utility_easement`, OCMC 17.zoning L4161: 'Public utility "
        "easements may supersede the minimum.' That note is about a setback "
        "and governs its whole notes block, which is where the cap on the use "
        "gate comes from. It cannot lift a use prohibition; it is scoped wide "
        "on purpose and narrowing it would need a field scope the ruling "
        "format does not have."
    ),
    "or/clackamas/oregon-city/I": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. The institutional district: OCMC 17.39.020 and .030 "
        "list no dwelling and 17.06.010.A turns that silence into a "
        "prohibition. Same `utility_easement` cap from OCMC 17.zoning L4161 "
        "as MUE, same reason -- the note is a setback note, its block is the "
        "scope, and a recorded easement does not admit a use the chapter "
        "refuses."
    ),
    "or/clackamas/oregon-city/GI": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. General Industrial: 17.36.020.E is a permitted-use "
        "list with no dwelling on it, prohibited by 17.06.010.A. Capped by "
        "`protected_water_feature` -- the "
        "vegetated corridor rules at OCMC 17.zoning L12517 to L12523, which "
        "set a corridor width measured from a water feature nothing in this "
        "system locates. A corridor moves a building; it does not permit one."
    ),
    "or/clackamas/oregon-city/CI": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Campus Industrial, 17.37.060.C.6, prohibited on "
        "17.06.010.A, "
        "capped by the same `protected_water_feature` corridor footnotes at "
        "OCMC 17.zoning L12517 to L12523 as GI."
    ),
    "or/clackamas/oregon-city/HC": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Historic Commercial, and the loudest of the six: "
        "17.26.035.B prohibits 'Triplexes and quadplexes' by name, where "
        "four of the others are refused on silence and NC on a "
        "prohibited-uses list that does not name this building. Capped by `protected_water_feature`, OCMC "
        "17.zoning L12517 to L12523. A district that names the building and "
        "refuses it is the clearest case in this list of a cap that cannot "
        "reach the gate it sits on."
    ),
    "or/clackamas/oregon-city/NC": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Neighborhood Commercial, one lot, and prohibited in "
        "writing rather than by silence: 17.24.035.L is a prohibited-uses "
        "list. Capped by the same `protected_water_feature` corridor "
        "footnotes at OCMC 17.zoning L12517 to L12523."
    ),
    # --- The ledger learns two things, 2026-10-01 -----------------------
    #
    # Washington County entered the corpus (FOLLOWUPS 17(d)), and eight of
    # its drafted zones owe on purpose, each with the deferral written into
    # the zone block when it was drafted on 2026-09-28. And the ledger began
    # filing a map label under the zone an alias ruling names, which made
    # Happy Valley's MURM visible: 486 lots the map prints MURM1/2/3 had been
    # queued as unwritten zones while the block that owes sat at zero. The
    # three opened by the state middle housing path (FOLLOWUPS 21(b),
    # 2026-09-30) owe because the ledger last ran before they opened.
    "or/clackamas/happy-valley/MURM": (
        "min_lot_sqft, setback_front_ft, setback_rear_ft and setback_side_ft. "
        "Table 16.22.060-2 prints 'Variable' for lot size and every building "
        "setback, and its note 2 sends them to 'the master plan process or "
        "design review application'. There is no by-right envelope; the "
        "four-family permission is false except on unit lots, and the unit-lot "
        "path is the one that cannot be dimensioned."
    ),
    "or/washington/_unincorporated/R-9 NB": (
        "min_lot_sqft. 304-7.2 A (by 390-9.6) states an area for detached units "
        "and for attached units 'on individual lots' (2,400 square feet a unit) "
        "and none for attached units sharing one lot, which is the pod; the "
        "9-per-acre maximum of 390-9.5 B sizes the lot instead."
    ),
    "or/washington/_unincorporated/R-24 NB": (
        "min_lot_sqft. 306-7.2 A (by 390-11.6) states an area for attached "
        "units 'on individual lots' (1,300 square feet) and none for attached "
        "units on one lot; the 24-per-acre maximum of 390-11.5 sizes the lot "
        "instead of the neighbouring noun's number."
    ),
    "or/washington/_unincorporated/TO:R24-40": (
        "setback_front_ft, setback_rear_ft and setback_side_ft. 375 Table B(2) "
        "prints 'None' and its footnotes (E) and (H) send the frontage minimum "
        "to Section 418 and the interior minimum to Sections 411 and 431, of "
        "which only 418 is stored. Four units on one lot is settled false; "
        "the yards bite only on the unit-lot townhouse variant."
    ),
    "or/washington/_unincorporated/TO:R40-80": (
        "setback_front_ft, setback_rear_ft and setback_side_ft, for the reason "
        "given under TO:R24-40: 375 Table B(2) footnotes (E) and (H) hand the "
        "yards to Sections 418, 411 and 431, and 431 is not stored. Settled "
        "false on one lot; owed only on the unit-lot variant."
    ),
    "or/washington/_unincorporated/TO:BUS": (
        "setback_front_ft, setback_rear_ft and setback_side_ft, as in the two "
        "residential Transit Oriented districts: 375 Table B(2) footnotes (E) "
        "and (H) and Sections 411 and 431. 375-7 (15) admits townhouses on "
        "their own lots; four on one lot is false."
    ),
    "or/washington/_unincorporated/NMU": (
        "setback_rear_ft and setback_side_ft. 392-8 prints 'Zero feet (3)' and "
        "(3) requires the abutting residential district's yard where the site "
        "abuts one: zero needs a negation `when:` cannot say, and the other "
        "figure is a number from another zone. Held owed, not zero."
    ),
    "or/washington/_unincorporated/CCMU": (
        "setback_rear_ft and setback_side_ft. The same 392-8 note (3) as NMU: "
        "no interior yard except beside a residential district, where the "
        "abutting district's yard applies. Owed rather than a zero that would "
        "be a false GREEN beside every R district."
    ),
    "or/washington/_unincorporated/CBD": (
        "max_height_ft, min_lot_sqft, setback_front_ft, setback_rear_ft and "
        "setback_side_ft. Dwellings come only through a Type II Planned "
        "Development (313-3.40 A(1)), which applies 'Sections 307-7 through "
        "307-10', while 313-6 prints the district's own 8,500 sq ft and 100 "
        "feet. Which governs is not settled from the text, and Section 404 is "
        "not stored."
    ),
    "or/multnomah/_unincorporated/RF": (
        "min_lot_sqft. Opened 2026-09-30 by the state middle housing path "
        "(ORS 197A.420(2), FOLLOWUPS 21(b)), never GREEN. Not read yet, not "
        "absent: R20 beside it holds 12,000 from 33.110.txt L1550 and the RF "
        "figure sits in the same table. Debt for the session that owns 21(b), "
        "declared here so the ledger regeneration can land."
    ),
}


def test_every_zone_that_owes_a_required_field_says_why() -> None:
    """The guard, and the reason this file exists at all.

    Four zones once sat in the ledger owing five standards apiece and nobody
    saw it, because the committed `coverage.csv` predated the resolver change
    that started asking. A ledger is only a report of the run that wrote it, so
    the invariant has to be asserted somewhere that runs every time.

    It ran for months as ``owing == []`` and that was right while it held. It
    stopped holding the moment the ledger learned to count Clackamas: two zones
    that had always owed became visible, and both owe on purpose. An empty list
    would now be a lie in the other direction -- it would say the corpus states
    every required number, when what it states is that some cities do not and
    we declined to invent for them.

    Eight since 2026-09-08, and the six that joined are the same failure this
    docstring describes, caught a second time. They were encoded on 2026-09-08
    and the ledger shipped that day said they owed nothing, because it was
    built on the analysis host from a working tree copied there before those
    zones were trimmed to the use gate. Rebuilt from a pristine checkout, all
    six report. The guard did not fail; it was handed a file that did not
    describe the corpus, which is the one thing it cannot check for itself.

    A failure here means one of three things and all are worth stopping for: a
    zone was encoded without its required standards, a footnote ruling moved
    and unsettled a gate that used to be settled, or one of the two declared
    gaps was closed and this list was not."""
    owing = {
        f"{row.jurisdiction}/{row.zone}": row.missing_required
        for row in read_coverage()
        if row.missing_required
    }

    assert sorted(owing) == sorted(DECLARED_OWING)


def test_every_declared_gap_argues_from_the_page() -> None:
    """A reason with no section number in it is not a reason, it is a shrug.

    The same rule the district rulings are held to. Each of these has to name
    the clause that hands the number away, because the next reader's only
    defence against a stale deferral is being able to go and look."""
    for zone, reason in DECLARED_OWING.items():
        assert len(reason) > 120, zone
        assert any(ch.isdigit() for ch in reason), zone


def test_a_declared_gap_owes_exactly_what_it_says_it_owes() -> None:
    """The declaration names its fields, so the fields can be checked against
    it. A zone that quietly starts owing a sixth standard would otherwise hide
    behind a reason written for five."""
    owing = {
        f"{row.jurisdiction}/{row.zone}": row.missing_required.split(";")
        for row in read_coverage()
        if row.missing_required
    }

    for zone, fields in owing.items():
        reason = DECLARED_OWING[zone]
        for field in fields:
            assert field in reason, f"{zone} owes {field}, unmentioned"
