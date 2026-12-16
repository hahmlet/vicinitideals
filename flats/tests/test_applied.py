"""A ruling that says it became a rule, checked against the rule.

The register has always carried ``encoded_as`` and has always described it as
"checkable against the encoding rather than taken on trust". Nothing checked
it. These are the assertions that make it true, and the load-bearing one is
``test_every_encoded_footnote_still_finds_its_rule`` -- it goes red the day
somebody deletes a variant a closed footnote was standing on, which is the
failure the whole footnote subsystem exists to prevent and the only one it
could not see.

The rest are about the number check, because the first run of this module
reported eleven broken claims and every single one was a false alarm: a zone
code read as a figure, a band bound the reader never looked at, a table number.
A check that cries wolf eleven times out of eleven trains people to close the
tab.
"""

from __future__ import annotations

import pytest

from flats.encode.applied import (
    Applied,
    Claim,
    _mask,
    _numbers_of,
    applied,
)
from datetime import date

from flats.rules.model import Band, Provenance, Value, Variant

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def rows() -> list[Applied]:
    return applied()


# --- the ledger -------------------------------------------------------------


def test_every_encoded_footnote_still_finds_its_rule(rows) -> None:
    """The check the register promised and never performed.

    ``broken`` means a ruling names a field, condition or figure the layer no
    longer has. A closed decision resting on a deleted variant reads exactly
    like a closed decision resting on a live one, and this is the only thing
    that tells them apart.
    """
    broken = [r for r in rows if r.state == "broken"]
    assert not broken, "\n".join(
        f"{r.note.layer} {r.mark}: {r.note.encoded_as!r} -> "
        + ", ".join(f"{c.kind} {c.token!r}" for c in r.failures)
        for r in broken
    )


def test_the_register_and_the_ledger_agree_on_how_many_are_encoded(rows) -> None:
    """59 as of 2026-09-23. A number that moves means a footnote was ruled or
    un-ruled, which is a thing to notice rather than a thing to absorb.

    57 -> 59 on 2026-09-23: Wood Village Table 235-2 notes (2) and (3), the
    Town Center's step-down toward a Light Residential zone and its fifteen
    feet from any residential zone. Both sat `unmeasured` because nothing read
    the zone across a lot line; they are variants on TC's side and rear yard
    now (the step-down with its own step-back, 27 ft for the pod), the city
    declares both neighbour facts, and both reach TC and confirm.

    56 -> 57 on 2026-09-22: Clackamas ZDO Table 315-4 note 14, the ten-foot
    side setback an MR-1 or MR-2 two-storey building owes beside an Urban Low
    Density Residential, VR-5/7 or VR-4/5 lot. It had sat `unmeasured` on
    `abuts_lower_density_zone` since 2026-09-08 because nothing read the zone
    across a lot line; s4 reads it now, so the note is a variant beside the
    storey ladder's 7 and the county declares the fact. It reaches MR1 and
    MR2 and confirms in both.

    49 -> 56 on 2026-09-20, when the September county map's zone codes were
    ruled and seven footnotes became part of a refusal's quote rather than a
    qualification on one. Clackamas ZDO Table 513-1 note 2 is the whole of
    housing in the RC district -- one detached single-family dwelling on a lot
    of record created before December 7, 1983 -- and narrows the only dwelling
    row that table has. Happy Valley's six are the notes that decide its
    commercial and industrial use tables: Table 16.23.010-1 notes 2 and 3
    (residential only on upper floors of a mixed-use building, freestanding
    only when nonresidential uses occupy the street side) close MUC, MUE and
    RCMU together; Table 16.23.030-1 notes 1 to 3 close CCC and MCC the same
    way; Table 16.25.010-1 note 1 closes EC and IC. Every one reports reaching
    exactly the zones its refusal names, and all seven confirm.

    45 -> 46 on 2026-09-08: Clackamas ZDO Table 316-1 note 8, the sentence the
    five rural refusals rest on. "Each lot of record may be developed with only
    one of the following", and the following is five things ending at a duplex.
    It reaches FF10, FU10, RA1, RA2 and RRFF5 and confirms in all five, which
    is what an `encoded` ruling is supposed to look like: a footnote that did
    not qualify a number so much as become one.

    46 -> 49 later the same day, and all three come from the OA District in
    Clackamas ZDO Table 510-1 -- the one refusal in that chapter that rests on
    a permission rather than on a prohibition. The cell reads `L[15]`, so it
    takes three sentences to close: note 15, which says quadplexes "may be
    developed in the same building as a primary use", and the column head's
    own notes 2 and 3, which require 60 percent of a site's floor area to be
    primary uses and cap limited uses at 40. All three report reaching NC, C-2
    and OA rather than OA alone, and that is the notes-block scope working as
    designed: a footnote governs its whole block, and all three zones quote a
    line inside it. Narrowing that would take a `zones:` key, which is not
    warranted here -- the two prohibitions are decided by their `X` and do not
    care what these three sentences say.

    59 -> 60 on 2026-09-27, re-reading Ord. ZDO-293 (in force 2026-09-08).
    Table 1015-2 now requires zero parking in every urban district inside the
    Metro UGB, and its new note 2 -- which says which districts are "urban" --
    is what puts the quadplex in that column, so it is encoded beside note 1.
    Both now reach the layer default alone: PMD, MR-1, MR-2 and VA no longer
    carry a minimum of their own.

    60 -> 85 on 2026-09-29, Beaverton (draft, a cloud session): 21 sentences
    ruled `encoded`, 25 printings. The Beaverton Development Code puts much of
    what matters in its table notes -- the RMA/RMB/RMC minimum lot for a
    quadplex, the RMB and RMC height plane, the MR and commercial rows that
    admit the pod only attached, the OI-WS and C-WS refusals, the CM front
    maximum, the parking maximum's rounding, and the stall and aisle sizes --
    and every one confirms. Three first read `broken` or `unreadable` because
    their sentences named figures the layer holds only in a reason (the 25
    feet of the 20.30 plane, RC-OT's alternative 18, the 7.2 stalls); the
    claims were rewritten to name the field and the figure the layer holds.

    85 -> 87 on 2026-09-29, Sherwood (draft, the same cloud session): notes
    3 and 6 of the 16.12.030 table. Note 3, "Maximum height is the lesser of
    feet or stories", is the feet and stories held together; note 6 forbids
    adjusting the 5-foot interior side yard, and is quoted on it. Note 3
    first read `broken`: its claim named MDRH's two and a half stories as a
    figure, which the layer holds nowhere (the stories field takes whole
    numbers), and was rewritten in words.

    87 -> 92 on 2026-10-01, Tigard (draft, a cloud session): Table 18.110.3
    note 2 (rowhouses of up to five units a grouping, on the RES-A to RES-C
    use gates), Table 18.280.1 notes 1 and 2 (the attached-wall side and
    alley rear variants) and Table 18.650.3 notes 2 and 4 (MU-CBD's 45 ft
    height and its residential-only minimum density). All five confirm.

    92 -> 93 on 2026-10-21, Gresham: Table 4.0130 note 2 (an undersized lot
    of record may be developed), taken as lot_of_record_relief lot_area on
    Steph's ruling that every existing taxlot is a lot of record.

    93 -> 94 on 2026-11-08, Oregon City: Table 17.12.040 note 1 (the ten-foot
    landscaped yard an R-2 lot owes beside R-10, R-8 or R-6), taken as R-2's
    side yard and parking strip variants on `abuts_lower_density_zone`
    (FOLLOWUPS 2(a)). It sat `unmeasured` while note 2's easement cap held
    the same values; Steph's easement ruling answers that one now.

    94 -> 95 on 2026-11-08 (rel5 merge), Gresham (FOLLOWUPS 37 iii): Table 4.0131 note 5,
    the 25 ft maximum setback from the end of a Minor Access Street, taken as
    setback_front_max_ft 25 on at_street_end in LDR-5, LDR-7, TLDR and TR.
    It sat `unmeasured` with no number; the 5 ft minimum is never the
    stricter figure, and MDR-12, MDR-24, OFR and CMF hold a 20 ft maximum.

    95 -> 94 on 2026-11-09 (FOLLOWUPS 166, drift-clack), Happy Valley: Ord.
    603 deleted Table 16.43.030-1's old note 4 ("Parking maximums apply only
    to multifamily units in town centers ..."), which was ruled `encoded` as
    the layer's parking_max_per_unit exemption. The table now prints the
    maximum in the quadplex row (2.0 per non-studio unit), held as a value,
    and the new note 4 (non-surface parking may be exempted) is dismissed.

    94 -> 95 on 2026-11-18 (FOLLOWUPS 204), Portland: Table 480-1 note [1]
    ("Larger minimum setbacks in overlay zone and plan district supersede
    this setback"), held as setback_scenic_corridor_ft 20 taken per street
    line as the larger of it and the line's own setback.

    95 -> 96 on 2026-11-29 (FOLLOWUPS 229, clack-dedicate-229), Clackamas
    County: Roadway Standards drawing C110 note 10 ("These standard shall apply
    except where Comprehensive Plan requirements specify a differing section"),
    held as the layer's row_to_centerline_local_ft giving way to the plan's
    figures -- zone overrides and named-street rows, each cited to its figure.
    95 -> 104 on 2026-11-29 (FOLLOWUPS 201 footnote-scope hunt): notes already
    carried but ledgered as dismissed, and two newly carried. Troutdale six
    (3.130 notes on the driveway-access 20 and 18 ft yards, two sentences
    printed in 3.130.A/B/C and 3.230.B; the 18 is now carried on HDR, MU-1 and
    MU-2), Gresham 4.0420 note 3 (RTC Stark frontage), Happy Valley 16.22.050
    note 8 (MUR-A unit-lot height 45, new) and Cornelius 18.70.050 note 1 (CR
    min lot qualified on flag lots).
    Both together: 105 (rel15 pack, 2026-11-29).
    105 -> 116 on 2026-11-29 (lane pws-gw, the rel15 pack): Wilsonville's
    TSP Chapter 3 street-section notes (tsp.txt#L2761-L2833, nine) and
    Gresham Table A5.501 notes 1 and 2 (a5.000.public-facilities.txt#L759,
    #L760), encoded on the layers' row_to_centerline_every_street_width_by_class.
    The Gresham two read as confirmed once the ledger reads a by-class table's
    rows as figures (flats.encode.applied._numbers_of, same day).
    116 -> 128 on 2026-11-30 (rel15-notes): Clackamas Roadway Standard
    Drawings C130 and C140, notes 9 to 14 on each (12): the drawing yields to
    the Plan's differing section, and the turn lane, lane width, parking,
    median and bicycle notes sit inside the Plan section the collector and
    arterial values hold.
    128 -> 132 on 2026-12-08 (rel18 pack round 2; flats/footnote-scope, FOLLOWUPS
    201): notes read under inline "Notes: [1]" / "Reference Key:" headings and
    encoded -- Portland Table 120-3 note [1] (33.120.206), Canby 16.10.070 notes
    (1) and (2) (driveway_spacing.yaml), Washington County 392 one.
    132 -> 134 on 2026-12-08 (rel18 pack round 3; flats/washco-mixed-use): Washington
    County 392-7 note (1) (Required Outdoor Area) and 392-8 note (3) (interior
    yards) flipped from dismissed to encoded once the lane held the fields.
    134 -> 144 on 2026-12-12 (rel19 pack, forest-grove-encode): the pack ruled
    Forest Grove's table notes; 8 confirm on the zones they reach (17.3.130
    L58/L59/L85, 17.3.320 L100/L101, 17.3.330 L29/L31, 17.3.420 L98), and the
    same "lot width is measured at the front building line" sentence reprinted
    in Ordinance 2022-01 (L887, L946) is found there too, as `elsewhere`.
    144 -> 153 on 2026-12-16 (rel20 pack, fg-tct): Forest Grove's Town Center
    Transition table notes [1]-[7] (17.3.430 L31-L46) confirm on TCT, and the
    ordinance's copies of [1] and [4] (L1414, L1425) are found as `elsewhere`.
    """
    assert len(rows) == 153


def test_no_ruling_is_pure_prose(rows) -> None:
    """A sentence naming no field, condition or figure cannot be checked at
    all, and a register full of them would grade itself clean."""
    assert [r.mark for r in rows if r.state == "unreadable"] == []


def test_a_ruling_found_outside_its_own_region_is_reported_not_hidden(rows) -> None:
    """Happy Valley's 16.42.030 note is encoded on every zone in the layer
    while its own block sits under one table. That is not a defect and it is
    not confirmation either, so it gets its own word.

    Tigard's Table 18.110.3 note 2 joined it when Tigard was cut into
    sections (2026-10-24): the quadplex values it is encoded on quote lines in
    two sections, so their citations stayed on the chapter's proof copy, and
    no footnote reached a proof-copy citation. It left again with FOLLOWUPS
    123: the join follows such a citation into its sections, where the note's
    region holds the use-table row, so the note governs those values again."""
    elsewhere = [r for r in rows if r.state == "elsewhere"]
    # 2026-12-12 (rel19 pack): Forest Grove's Ordinance 2022-01 reprints Table
    # 3-3/3-4 note [1] (L887, L946); the values quote the code, not the
    # ordinance, so the ordinance's two copies are found outside their region.
    # 2026-12-16 (rel20 pack): and of 17.3.430's notes [1] and [4] (L1414, L1425).
    assert sorted(r.note.layer for r in elsewhere) == [
        "or/clackamas/happy-valley", *["or/washington/forest-grove"] * 4]
    assert sorted(r.note.line for r in elsewhere if r.note.layer.endswith("forest-grove")) == [
        887, 946, 1414, 1425]
    tigard = [r for r in rows if r.note.layer == "or/washington/tigard" and r.note.mark == "2"
              and r.note.doc.endswith("18.110.040.txt")]
    assert tigard and all(r.state != "elsewhere" for r in tigard)


# --- reading a figure out of prose ------------------------------------------


@pytest.mark.parametrize(
    "text, zones, gone",
    [
        ("MDR-24 min_lot_width_ft variants", ("MDR-24",), "24"),
        ("R-7.5 max_density_du_per_acre exempt", ("R-7.5",), "7.5"),
        ("LR 7.5 and LR 12, the unit_lots band", ("LR 7.5", "LR 12"), "12"),
        ("none of it appears in Table 210-3 itself", (), "210"),
        ("Pursuant to Section 16.42.030", (), "16.42.030"),
        ("under ruling 2026-12-13-forest-grove-tct-buffer-by-review.", (), "13"),
        ("read on 2026-12-13", (), "2026"),
    ],
)
def test_a_name_is_never_read_as_a_figure(text, zones, gone) -> None:
    """Every false alarm in this module's first run was one of these.

    "MDR-24" is not a claim that something equals 24, and a check that cannot
    say so has no business reporting a ruling broken.
    """
    assert gone not in _mask(text, zones)


def test_masking_leaves_the_figures_alone() -> None:
    masked = _mask("MDR-24 min_lot_width_ft variants, when [unit_lots] 42 ft", ("MDR-24",))
    assert "42" in masked


PROV = Provenance(
    cite="X 1.00",
    url="https://example.invalid/x",
    retrieved=date(2026, 9, 7),
    quote="or/x/1.txt#L1",
)


def test_a_band_bound_is_a_figure_a_ruling_may_quote() -> None:
    """"exempt below 11,000 sq ft" is a claim about 11,000, and 11,000 lives
    on the band rather than on the value. Reading `value` alone reported three
    Gresham rulings broken over exactly this."""
    variant = Variant(
        exempt=True, band=Band(measure="lot_sqft", less_than=11000), prov=PROV
    )
    assert 11000.0 in set(_numbers_of(variant))


def test_the_figure_a_sentence_states_counts_as_much_as_the_one_it_means() -> None:
    """`per_dwelling` carries what the page says where `value` carries what
    the field means, and a ruling quotes the page."""
    value = Value(name="min_lot_sqft", value=6000, per_dwelling=1500, prov=PROV)
    assert {6000.0, 1500.0} <= set(_numbers_of(value))


def test_a_flag_is_not_a_figure() -> None:
    """`exempt: true` must not read as the number 1."""
    assert list(_numbers_of(Variant(exempt=True, prov=PROV))) == []


# --- how a claim is graded --------------------------------------------------


def _applied(*claims: Claim) -> Applied:
    from flats.encode.dispositions import Note

    note = Note(layer="or/x", doc="or/x/1.txt", line=1, mark="1", text="t", state="encoded")
    return Applied(note=note, zones_named=(), claims=claims)


@pytest.mark.parametrize(
    "claims, state",
    [
        ((Claim("field", "a", "R.a", True),), "confirmed"),
        ((Claim("field", "a", "R.a", False),), "elsewhere"),
        ((Claim("field", "a", "", False),), "broken"),
        # One broken claim outranks any number of confirmed ones: a ruling is
        # only as good as the part of it that no longer resolves.
        (
            (Claim("field", "a", "R.a", True), Claim("number", "9", "", False)),
            "broken",
        ),
        ((Claim("field", "a", "R.a", True), Claim("number", "9", "S.a", False)), "elsewhere"),
        ((), "unreadable"),
    ],
)
def test_the_state_is_the_worst_thing_that_happened_to_any_claim(claims, state) -> None:
    assert _applied(*claims).state == state
