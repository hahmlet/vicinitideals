"""Corner-lot status is a correctness fix, not an opportunity.

Fourteen jurisdictions define what a corner lot is; nothing computes which lots
are corners, so all seventy-eight `corner_lot` variants in the corpus are inert
and the base limb binds everywhere. That has sat on the work list described as
buildable room waiting to be released -- "worth ~10 ft of buildable envelope
wherever corner variants exist" -- and it is the other way round.

The corpus does hold twenty-eight corner variants that loosen, and they are big:
Gresham drops a 100 ft frontage minimum to 32 on a corner and a 75 ft width to
20. **Every one of them also requires `unit_lots`**, the middle-housing
land-division plat, which the site plan does not draw. So computing corner
status would release none of them. It would release twenty-nine that tighten:
Wood Village's side yard from 5 ft to 10 and rear from 15 to 20, Gresham's
frontage minimums from 35 to 40, MDR's lot width from 16 to 70.

The ten feet in the old note is real. It is a cost. That is still worth
building, because a false green is the dangerous kind of error and this is a
pile of them -- but it is worth scheduling as a correctness fix with no upside
in lot count, which goes on a different list to an opportunity.

These tests exist so the finding survives the next person to read the
work list, and so a newly encoded city that adds a REACHABLE loosening corner
rule -- which would genuinely change the calculation -- fails loudly instead of
quietly making the docstring above wrong.

*The first one, 2026-09-29.* Hillsboro's single-dwelling tables print a corner
lot's coverage five points above a standard lot's -- R-10 40 to 45, R-7 and
R-8.5 45 to 50, R-6 and R-4.5 55 to 60 (Tables 12.21.150-1 to 12.21.550-1,
"45% for standard lot / 50% for corner lot") -- with no land-division gate.
That is real upside, and it is small in kind: coverage decides whether a pod
is allowed onto a lot a few hundred square feet short of the standard figure,
and it moves no wall. It is pinned below as `BY_RIGHT_GAINS` so the next one
still fails loudly. Hillsboro also adds two corner rules that tighten a
setback (MR-1's front 15 to 20, R-8.5's side 6 to 8). How many Hillsboro lots
either set touches is unmeasured until the Washington County map exists.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

#: The corner rules that loosen BY RIGHT -- no `unit_lots` gate -- and that
#: the screen would reach once corner status is computed. Hillsboro's
#: coverage rows, read 2026-09-29; see the module docstring.
BY_RIGHT_GAINS = {
    "or/washington/hillsboro/R-10.max_coverage_pct",
    "or/washington/hillsboro/R-8.5.max_coverage_pct",
    "or/washington/hillsboro/R-7.max_coverage_pct",
    "or/washington/hillsboro/R-6.max_coverage_pct",
    "or/washington/hillsboro/R-4.5.max_coverage_pct",
    # Canby 16.18.030 (D)(2) and 16.20.030 (D)(2), 2026-10-07: a corner lot's
    # two-story rear yard is 15 ft against 20 on any other lot, no plat
    # needed. A room gain of five feet on a corner lot's back, drafted
    # unsigned; the corner flag is computed, so it is reachable. (C-R takes
    # R-1.5's figures.)
    "or/clackamas/canby/R-1.5.setback_rear_ft",
    "or/clackamas/canby/R-2.setback_rear_ft",
    # 2026-10-29 (FOLLOWUPS 109 chunk 5): Canby C-1 is measured at last (its
    # Transitional Commercial takes R-2's figures, 16.22.030), so R-2's corner
    # rear comes with it.
    "or/clackamas/canby/C-1.setback_rear_ft",
    # 2026-10-29 (chunk 5, King City looser rules, coordinator's go): a corner
    # lot's front yard by right -- R-9 12 to 10 (16.84.040), the Kingston
    # Terrace districts 10 to 8 (Table 16.114-4). Two feet at a corner's front.
    "or/washington/king-city/R-9.setback_front_ft",
    "or/washington/king-city/KTBB.setback_front_ft",
    "or/washington/king-city/KTC.setback_front_ft",
    "or/washington/king-city/KTRC.setback_front_ft",
    "or/washington/king-city/KTTC.setback_front_ft",
    # 2026-10-31 (FOLLOWUPS 138): the East Hillsboro overlay lays Hillsboro's
    # R-10 coverage on county R-5 inside the Reedville / TV Highway subareas,
    # corner 45 against 40 with it -- the same Hillsboro row as above, reached
    # through the county layer (only_when east_hillsboro_city_standards).
    "or/washington/_unincorporated/R-5.max_coverage_pct",
    # 2026-11-10 (rel7 assembly; failing since rel6, FOLLOWUPS 68's Eastern Pattern
    # Area rear setback): PCC 33.120.220.B.2.b(1) exempts corner lots from the 25
    # percent rear yard, so the EPA corner variant spells out Table 120-4's own
    # figure, 5 ft low-rise. The audit reads that as 10 -> 5 against the zone's
    # unconditioned base, but a low-rise RM3/RM4 lot off the corner already takes
    # the same 5 ft (`when: [low_rise]`): no room a non-corner lot lacks.
    "or/multnomah/portland/RM3.setback_rear_ft",
    "or/multnomah/portland/RM4.setback_rear_ft",
}


def _audit():
    """The quadfit conftest puts this directory on the path, as it does for
    `common`."""
    import audit_corner_variants

    return audit_corner_variants


@pytest.fixture(scope="module")
def corner_variants():
    return _audit().scan()


def test_no_corner_rule_the_screen_could_reach_adds_room_but_hillsboros_coverage(corner_variants) -> None:
    """The whole finding, in one assertion.

    If this ever fails it is good news and the docstring above is out of date:
    somebody encoded a city whose corner rule loosens by right. Read it before
    changing the test -- a corner-lot computation with real upside is scheduled
    differently to one without. It failed once, for Hillsboro's coverage, and
    was read (module docstring).
    """
    gain = {v.key for v in corner_variants if v.reachable and v.direction == "loosens"}
    assert gain == BY_RIGHT_GAINS, sorted(gain ^ BY_RIGHT_GAINS)


def test_every_loosening_corner_rule_is_gated_behind_a_plat_we_do_not_draw(corner_variants) -> None:
    """Why the upside is not real rather than merely absent.

    Twenty-eight variants loosen and all of them are double-gated on
    `unit_lots`. That is the middle-housing land-division path: four lots under
    one building. The site plan places a pod on one lot, so the condition is
    never set, and corner status is not what is holding these back.

    Except `BY_RIGHT_GAINS`, which are not gated at all.
    """
    loosening = [v for v in corner_variants
                 if v.direction == "loosens" and v.key not in BY_RIGHT_GAINS]
    assert len(loosening) > 20, len(loosening)
    for v in loosening:
        assert "unit_lots" in v.when, str(v)


def test_the_reachable_corner_rules_are_the_ones_that_take_room_away(corner_variants) -> None:
    """Same population from the other side, so the count is not zero by
    accident: there ARE corner rules the screen would pick up today, and every
    one of them makes a lot harder to build on, `BY_RIGHT_GAINS` aside."""
    reachable = [v for v in corner_variants
                 if v.reachable and v.key not in BY_RIGHT_GAINS]
    assert len(reachable) > 30, len(reachable)

    directions = {v.direction for v in reachable}
    assert "loosens" not in directions, sorted(directions)
    assert "tightens" in directions


def test_the_ten_feet_in_the_old_note_is_wood_village_and_it_is_a_cost(corner_variants) -> None:
    """The specific claim that sent this to the work list as an opportunity.

    WVDC 720.030 hands over a corner-lot definition word for word from
    Portland's curve clause, and the rule it feeds takes the LR 7.5 side yard
    from 5 ft to 10 -- ten feet across a 56 ft pod, in the direction that loses
    lots rather than wins them.
    """
    wv = {
        v.key: v for v in corner_variants
        if v.layer == "or/multnomah/wood-village" and v.reachable
    }
    side = wv["or/multnomah/wood-village/LR 7.5.setback_side_ft"]
    assert (side.base, side.alt) == (5, 10)
    assert side.direction == "tightens"

    rear = wv["or/multnomah/wood-village/LR 7.5.setback_rear_ft"]
    assert (rear.base, rear.alt) == (15, 20)
    assert rear.direction == "tightens"


def test_only_seven_reachable_corner_rules_can_move_a_building(corner_variants) -> None:
    """How much the unbuilt feature is actually worth, pinned.

    Twenty-nine corner rules would fire, but a lot-width or frontage minimum
    only ever decides whether a zone's rules apply at all -- it does not move a
    wall. Four touched a setback, which is what changes an envelope, and 23 of
    the other 25 are Gresham's, a city with no green lots at all.

    Measured against the 2026-09-01 run: 20 green lots are corners in the one
    jurisdiction (Wilsonville) holding a reachable corner setback. That is why
    this is scheduled rather than built. If the number here grows in a NEW
    jurisdiction -- a newly encoded city with greens and a corner setback --
    the calculation changes and the feature stops being cheap to defer.

    Eight joined 2026-09-16 without changing it: Wilsonville's street-side
    yard on a corner lot over 10,000 sq ft and under 100 ft wide is 20
    percent of the lot width (WDC 4.113(.02)A.2), carried as a share on the
    eight zones that take their setbacks from 4.113(.02). Same jurisdiction,
    and the quadfit envelope already charges every street edge of a corner
    lot the larger of the front and the street side, where the over-10,000
    front is 20 -- more than 20 percent of any width under 100 -- so the
    pipeline's corner lots were being cut at least that deep already.

    Two joined 2026-09-29 in a NEW jurisdiction, which is the case this test
    was written to flag: Hillsboro's MR-1 front yard, 15 ft to 20 on a corner,
    and R-8.5's side yard, 6 to 8 (Tables 12.22.150-1 and 12.21.250-1). Both
    are drafts, and how many Hillsboro greens they would cost waits on the
    Washington County map -- measure it then, before deferring again.

    One joined 2026-10-02 in another NEW jurisdiction: Tualatin CC's front
    yard, "None" but 0-20 ft along each frontage of a corner lot (Table 53-2,
    held at the top of the Architectural Review range). It costs a corner
    nothing the street-side yard does not already charge -- the same row is
    CC's 20 ft street side -- and CC admits the pod only on the 91 lots of the
    Residential Sub-District, none screened yet (the next full re-screen).

    One joined 2026-10-07 in another NEW jurisdiction: Canby R-2's rear yard
    on a lot that is both a corner and beside an R-1 or R-1.5 lot (CMC
    16.20.030 (D)(5), (E)(3)) -- the buffer's height plane holds the yard at
    the building's height whatever the corner's 15 ft would say. Canby has no
    greens yet (its lots are weighed at the next weekly run).
    """
    setbacky = [v for v in corner_variants
                if v.reachable and v.direction == "tightens"
                and v.field.startswith("setback_")]
    # 16 -> 17 on 2026-10-29: Canby C-1, measured at last, carries R-2's
    # corner-and-beside-R-1 rear (the same layer, so the set below holds).
    # 17 -> 16 on 2026-11-01: Wilsonville OTR takes the Old Town Design
    # Book's flat 10 ft street side (4.138(.04)A), so its 20%-of-width corner
    # share is gone; R and PDR1-6 keep theirs.
    # 16 -> 14 on 2026-11-12: the screened pod is 20 ft (ruling
    # 2026-11-12-single-design-80x25-20ft). Canby R-2 and C-1's corner-and-
    # beside-R-1 rear is held at the building's height, which was 26 against
    # the printed 20 and is now 20 against 20: the same yard, so no longer a
    # corner rule that tightens. Canby leaves the set below.
    # 14 -> 7 on 2026-11-30 (rel14, 60d938f9, FOLLOWUPS 232 rel14-b):
    # Wilsonville R and PDR1-6 read 4.169(.01) -- a corner lot meets the front
    # yard on both streets -- so their street side holds the front figure, 15
    # and 20 over 10,000 sq ft, never less than 4.113(.02)A.2's 20%-of-width
    # share (which tops out under 20). The street side is a corner lot's yard
    # in any case, so the band is no longer gated `when: [corner_lot]`, and
    # the seven 20%-of-width shares leave this set. Wilsonville stays on RN.
    # 7 -> 14 on 2026-12-12 (rel19 pack; rulings-1209, Steph 2026-12-09 "Use the
    # gentler side yard"): Wilsonville R and PDR1-6's second street takes
    # 4.113(.02)'s 10 ft, or 20% of width with a 10 ft floor over 10,000 sq ft and
    # under 100 ft wide, gated `when: [corner_lot]` again, so the seven shares
    # rejoin the set. Quadfit still charges a corner's street edges the larger of
    # front and street side, so it moves no lots.
    assert len(setbacky) == 14, [str(v) for v in setbacky]
    assert {v.layer for v in setbacky} == {
        "or/multnomah/wood-village", "or/clackamas/wilsonville",
        "or/washington/hillsboro", "or/clackamas/tualatin",
    }, sorted({v.layer for v in setbacky})
    shares = [v for v in setbacky if getattr(v.alt, "pct", None) is not None]
    # The seven 20%-of-width shares are Wilsonville R and PDR1-6's street side
    # (rulings-1209, above); no other jurisdiction carries one.
    assert sorted((v.layer, v.zone, v.field) for v in shares) == [
        ("or/clackamas/wilsonville", z, "setback_street_side_ft")
        for z in ("PDR1", "PDR2", "PDR3", "PDR4", "PDR5", "PDR6", "R")
    ], [str(v) for v in shares]
