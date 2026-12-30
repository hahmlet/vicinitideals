"""The two files that hold a zone's dimensions, checked against each other.

`config/rules.yaml` is what the pipeline screens with. The FLATS corpus is what
was actually read -- every figure quoted to a line of a stored document. They
were written a month apart by the same hand from different sources and had
never been compared. The first comparison found twenty-eight differences.

Twenty-one of those were drift and all twenty-one are now resolved, every one
of them in the corpus's favour. The mistake behind most of them was a single
recurring one worth naming, because it will happen again: **rules.yaml had been
reading the detached house's row of a table that prints one row per housing
type.** A quadplex is not a house, and the codes say so in the same table --
Oregon City gives it 70 percent lot coverage where the house gets 50, Happy
Valley 60 against 50, Milwaukie a 3,000 sq ft minimum lot against the 5,000
that governs "all other uses". Screening on the house's row threw those lots
away for nothing. It ran the other way once: Milwaukie R-HD was drawn on a
5-foot front setback that the code applies only to properties mapped in a
figure, where the general standard is 20.

Gladstone Ord. 1545 (effective 2026-08-13) amends R7.2's minimum lot area and
side setback, and with them R10 (a placeholder copying R-7.2) and C1 (whose
dwellings 17.16.040 sends to R-7.2's table). Those rows say so with
`corpus_amendment: ord1545` and are compared against the law with it in force
(FOLLOWUPS 156), so they are no longer listed as differences.

The other remaining differences are not drift, and each kind has its own list
below because each closes in a different way. Nothing here is a clean bill:
the lists are a ratchet. A new divergence fails, and so does resolving one
without editing this file. That is the friction you want, because each row
needs a reader deciding which side was right, and a silent list would grow
forever.
"""

from __future__ import annotations

import re

import io
from datetime import date

import pytest

pytestmark = pytest.mark.unit

#: Empty since 2026-11-09 (FOLLOWUPS 156). It held Gladstone R7.2's minimum
#: lot and side setback, which rules.yaml carried as Ord. 1545 reads them while
#: the audit compared the codified text. The row now names `corpus_amendment:
#: ord1545` and is held to the amended block, as are R10 and C1 beside it.
KNOWN_DIVERGENT: frozenset[str] = frozenset()

#: Empty since 2026-09-02, and it took the feature rather than seven edits.
#: These were the seven dimensions where rules.yaml held the number the district
#: table PRINTS and the corpus held what a 26-foot building actually stands at:
#: Gresham 7.0420(G)(1) caps the roof at 21 ft on the rear setback line and lets
#: it rise a foot per foot beyond; Milwaukie states the same rule as a
#: 45-degree side yard height plane. rules.yaml now declares the plane beside
#: the printed setback and `common.StepBack` derives the rest, so no file holds
#: a figure a reader could not find on the page.
#:
#: The list stays because the thing it caught can happen again, and always in
#: the dangerous direction: a corpus step-back the pipeline has not declared
#: means the screen thinks the pod can stand closer to the line than it can.
KNOWN_STEP_BACK_GAPS: frozenset[str] = frozenset()

#: Also not drift, and the one place rules.yaml is RIGHT and the corpus is
#: merely richer. Lake Oswego asks 5 feet on one side and 15 across both.
#: rules.yaml has one symmetric side field and no combined field, so 7.5 is the
#: only number it can hold that satisfies the rule; "correcting" it to the
#: corpus's per-side 5 would screen a 10-foot combined yard against a code that
#: demands 15, which is a false green. Closes when the pipeline grows a
#: combined-side-yard field, not before.
KNOWN_SIDE_TOTAL_COLLAPSE: frozenset[str] = frozenset({
    "lake_oswego/R-7.5.setback_side_ft",
})

#: Dimensions inside a zone whose permission the two files dispute. Reconciling
#: these one number at a time would be answering a question nobody has asked:
#: if Wilsonville's RN really does bar the quadplex, none of its lots is
#: screened and none of these five figures matters. Closes with the permission
#: question, in one go.
KNOWN_PERMISSION_BLOCKED: frozenset[str] = frozenset({
    "wilsonville/RN.setback_front_ft",
    "wilsonville/RN.setback_rear_ft",
    "wilsonville/RN.min_lot_sqft",
    "wilsonville/RN.max_coverage_pct",
    "wilsonville/RN.min_frontage_ft",
})

#: Zones where the two files disagree about whether a quadplex is permitted.
#: All of these have rules.yaml saying yes and the corpus's base value saying
#: no, which is the dangerous direction -- if the corpus is right, every lot in
#: the zone is being screened for a building the code does not allow. Four of
#: the five are not really disputes: the corpus allows the pod there through a
#: relief (LR7's conditional use; the state middle housing law for Portland
#: RF and the county's RF and LR5, opened 2026-09-30), and rules.yaml says yes
#: so the lots are measured at all. Only Wilsonville RN is a live question.
KNOWN_PERMISSION_SPLITS: frozenset[str] = frozenset({
    "happy_valley/FU10",
    # 2026-12-13 (steps-allowance-271, FOLLOWUPS 271): King City SF, the state
    # middle housing law over 16.84.010.
    "king_city/SF",
    "multnomah_unincorporated/LR10",
    "multnomah_unincorporated/LR5",
    "multnomah_unincorporated/LR7",
    # 2026-11-10: Portland RF and the county's RF are off this list. Steph
    # ruled RF farm land outside the state middle housing law (rulings.yaml
    # 2026-11-09-rf-is-farm-land); the corpus closes both outright and
    # rules.yaml's two RF rows say quadplex_allowed: false to match.
    # 2026-10-14: Sandy R-1 back on this list -- the review rule admits it
    # again, on individual lots only (17.36.10 A.4); rules.yaml says yes so
    # the lots are measured at all.
    "sandy/R-1",
    # 2026-10-07: Estacada R-3 permits a townhouse row on individual lots only
    # (the unit_lots variant); rules.yaml says yes so the lots are measured at all.
    "estacada/R-3",
    # 2026-10-08: Estacada NCR permits it only within 200 ft of Eagle Creek Rd or
    # Hinman Rd (the near_named_street_200ft variant).
    "estacada/NCR",
    "wilsonville/RN",
    # 2026-10-15 (Steph, FOLLOWUPS 85): ORS 197A.400 reduces a conditional use
    # or a judgement review to the clear and objective standards inside a UGB,
    # so the zones whose only bar was that hearing are measured again; FLATS
    # opens them per lot (inside a UGB) and flags CLEAR-OBJECTIVE.
    "canby/R-1.5",
    "canby/R-2",
    "canby/C-R",
    "estacada/R-2",
    "estacada/C-1",
    "cornelius/CMU",
    "milwaukie/NMU",
    "milwaukie/SMU",
    "gladstone/C1",
    "gladstone/C3",
    "gladstone/LI",
    "fairview/VMU",
    "fairview/VA",
    # 2026-10-30 (FOLLOWUPS 109 chunk 6): Tualatin CO, townhouses in Block 1 only.
    "tualatin/CO",
})

#: Washington County rows written FROM the corpus (port_from_flats.py,
#: 2026-09-30), where the base says no and a variant says yes -- a mixed-use
#: or town-centre zone that allows the building on some footing. The port sets
#: `quadplex_allowed` true so s3 measures the lots and FLATS resolves the
#: variant per lot; the row is needs_verification, so quadfit caps it at
#: review. Not a dispute: the same reading, written at two resolutions.
PORTED_FROM_A_VARIANT: frozenset[str] = frozenset({
    "hillsboro/MU-C",
    "hillsboro/UC-AC",
    "hillsboro/UC-NC",
    "hillsboro/UC-OR",
    "washington_unincorporated/TO:R24-40",
    "washington_unincorporated/TO:R40-80",
    "washington_unincorporated/TO:BUS",
    "washington_unincorporated/CBD",
    "cornelius/GMU",
    # 2026-10-08 (FOLLOWUPS 52b): by-right on facts FLATS holds (a traced sub-district,
    # a street line, a lot of record, a storefront district) and ported so the pod is measured.
    "gresham/DCC",
    "gresham/DTM",
    "tualatin/CC",
    "fairview/TCC",
    "fairview/VC",
    # 2026-10-08 (zone gaps, FOLLOWUPS 52a): zones whose pod is allowed only on the
    # unit-lots path (and Milwaukie DMU only inside its mapped area); ported so the pod
    # is measured, capped at review by needs_verification.
    "tualatin/RMH",
    "tualatin/RH",
    "tualatin/RH/HR",
    "tualatin/MUC",
    "milwaukie/GMU",
    "milwaukie/DMU",
    # 2026-10-15 (Steph: "'Townhomes' will have separate lots"): zones that take the pod
    # only as four townhouses on four unit lots; ported so the pod is measured.
    "fairview/VTH",
    "clackamas_unincorporated/R2.5",
    "troutdale/HDR",
    "troutdale/MU-1",
    # 2026-10-28 (FOLLOWUPS 109 chunk 4): Gresham's townhouse-only zones, the same ruling.
    "gresham/CNTH",
    "gresham/CNTM",
    "gresham/CNRM",
    "gresham/DMU",
    "gresham/DEM",
    "gresham/DCL",
    "gresham/RTC",
    "gresham/THR-SW",
    # 2026-10-28 (FOLLOWUPS 109 chunk 4): King City's older districts, Single dwelling attached P.
    "king_city/R-9",
    "king_city/R-12",
    "king_city/R-15",
    "king_city/R-24",
    "king_city/AT",
    # 2026-10-29 (FOLLOWUPS 109 chunk 5): Estacada Downtown on its back streets and Canby
    # C-1's Transitional Commercial, each by-right only inside a traced area FLATS reads per lot.
    "estacada/D",
    "canby/C-1",
    # 2026-12-13 (fg-tct, rel20 pack): Forest Grove TCT takes the pod only as four
    # townhouses on unit lots (Table 3-10 'P' for Single Units, Attached); the base
    # stays false for the one-lot form and the port opens the row so s3 measures it.
    "forest_grove/TCT",
})


def _audit():
    """The quadfit conftest puts this directory on the path, as it does for
    `common`; loading the file by hand instead leaves the module out of
    `sys.modules`, and a dataclass whose module cannot be found back fails to
    build its own fields."""
    import audit_zone_mirror

    return audit_zone_mirror


@pytest.fixture(scope="module", autouse=True)
def cached_audit_source(zone_mirror_source):
    audit = _audit()
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(audit, "_load", lambda: zone_mirror_source)
        yield


@pytest.fixture(scope="module")
def audit_scan(cached_audit_source):
    return _audit().scan()


def _rules() -> dict:
    return _audit()._load()[0]


def _zone(juris: str, zone: str) -> dict:
    return [z for z in _rules()[juris]["zones"] if z["zone"] == zone][0]


def test_the_two_files_no_longer_drift(audit_scan) -> None:
    """A ratchet in both directions, now sitting at zero.

    Frozen as a set of keys rather than a count, so the failure message names
    the zone. A new row means somebody edited one file and not the other; a
    missing row means somebody resolved a divergence, which is good and still
    has to be recorded here.
    """
    diverge, _uncited, agree = audit_scan
    found = {d.key for d in diverge if d.is_drift}

    new = sorted(found - KNOWN_DIVERGENT)
    fixed = sorted(KNOWN_DIVERGENT - found)
    detail = {d.key: str(d) for d in diverge}
    assert not new, (
        "rules.yaml and the corpus have drifted apart on a dimension nobody "
        f"recorded: {[detail[k] for k in new]}"
    )
    assert not fixed, (
        f"these divergences are gone -- remove them from KNOWN_DIVERGENT: {fixed}"
    )
    # The agreements are the reason the small lists are worth keeping small.
    assert agree > 440


def test_the_quadplex_row_is_the_one_that_gets_read() -> None:
    """The eight numbers that came out of the drift work, pinned.

    Every one of them was rules.yaml reading a housing-type table on the
    detached house's line. They are pinned individually rather than left to the
    drift test because the drift test only proves the two files agree -- if
    somebody "corrects" both back to the house's row it would still pass, and
    these lots would go quietly missing again.
    """
    # Oregon City Table 17.10.040: "Triplex, quadplex and townhouse" coverage,
    # against 50/55 for "Single-family detached and duplex".
    assert _zone("oregon_city", "R-5")["max_coverage_pct"] == 70
    assert _zone("oregon_city", "R-3.5")["max_coverage_pct"] == 80

    # Happy Valley Table 16.22.040-2, same shape: the quadplex has its own lot
    # size row (7,000 against 5,000) and shares the 60 percent coverage row
    # with the duplex, triplex and townhome.
    hv = _zone("happy_valley", "R5")
    assert (hv["min_lot_sqft"], hv["max_coverage_pct"]) == (7000, 60)

    # Milwaukie bands permitted dwelling type by lot size; the quadplex starts
    # at the 3,000-4,999 band. The 5,000 both zones carried is the "all other
    # uses" line. R-HD's front setback of 5 ft is a mapped-properties rule.
    hd = _zone("milwaukie", "R-HD")
    assert (hd["min_lot_sqft"], hd["setback_front_ft"], hd["setback_rear_ft"]) == (
        3000, 20, 15
    )
    assert _zone("milwaukie", "R-MD")["min_lot_sqft"] == 3000

    # Ord. 1545 amends R7.2's minimum lot and side setback; rules.yaml mirrors
    # the ordinance (corpus_amendment: ord1545), and so do R10, which copies
    # R-7.2, and C1, whose dwellings take R-7.2's lot minimum (FOLLOWUPS 156).
    r72 = _zone("gladstone", "R7.2")
    assert (r72["min_lot_sqft"], r72["setback_side_ft"]) == (7200, 5)
    r10 = _zone("gladstone", "R10")
    assert (r10["min_lot_sqft"], r10["setback_side_ft"]) == (7200, 5)
    c1 = _zone("gladstone", "C1")
    assert (c1["min_lot_sqft"], c1["setback_side_ft"]) == (7200, 15)
    assert _zone("gladstone", "R5")["min_lot_sqft"] == 7000


def test_no_step_back_in_the_corpus_is_missing_from_the_pipeline(audit_scan) -> None:
    """The seven are closed, and the guard that found them still runs.

    This list held seven dimensions for as long as the pipeline had no way to
    say "the roof is capped at the setback line". It has one now: rules.yaml
    declares the plane next to the printed setback and the envelope derives
    what a `DESIGN_HEIGHT_FT` building owes.

    What must never come back is the failure that put them here. A corpus
    step-back the pipeline has not declared means the screen is standing the
    pod closer to the line than the code allows, which is a green that should
    not exist. Nobody has to remember to check; this does.
    """
    diverge, _uncited, _agree = audit_scan
    found = {d.key for d in diverge
             if not d.is_permission_blocked and d.is_step_back}
    assert found == KNOWN_STEP_BACK_GAPS, sorted(found ^ KNOWN_STEP_BACK_GAPS)


def test_the_declared_planes_derive_the_corpus_figure() -> None:
    """The seven numbers are computed, and this is what they compute to.

    Pinned as arithmetic rather than as constants, because that is the point of
    the feature: change `DESIGN_HEIGHT_FT` and every one of these moves on its
    own. A 20-foot pod would owe Gresham nothing extra at all -- the roof is
    allowed to be 21 at the line -- and this asserts that too, so a future
    reader can see the plane is a rule and not a fudge.

    Gresham 7.0420(G)(1) and Milwaukie's Table 19.301.4 / 19.302.4 planes state
    the same geometry two ways: a rate ("one foot in height for every one foot
    of distance") and an angle ("Slope of plane (degrees) 45"). Both spellings
    are carried, so this walks both.
    """
    from common import DESIGN_HEIGHT_FT, load_rules

    rules = load_rules()

    def rule(juris: str, zone: str):
        return rules.jurisdictions[juris].rule_for(zone)

    # Gresham: 21 ft allowed at the line, 1 ft of height per foot beyond.
    for zone, printed in (("LDR-5", 15), ("LDR-7", 15), ("TR", 15),
                          ("LDR-SW", 15), ("LDR-PV", 10)):
        zr = rule("gresham", zone)
        assert zr.setback_rear_ft == printed, "the printed figure must not move"
        assert zr.step_back_rear is not None and zr.step_back_rear.height_ft == 21
        assert zr.effective_setback_rear_ft() == printed + max(0, DESIGN_HEIGHT_FT - 21)  # 2026-11-12: 20 ft pod, under the plane
        # A building short enough to fit under the plane owes nothing.
        assert zr.effective_setback_rear_ft(21) == printed
        assert zr.effective_setback_rear_ft(12) == printed

    # Milwaukie: the same 1:1 plane written as 45 degrees, starting at the
    # required yard rather than the lot line (MMC 19.200).
    # 2026-11-12: a 20 ft pod is at or under both planes (a 26 ft one stood
    # at 11 and 6).
    for zone, at_ft, effective in (("R-MD", 20, 5 + max(0, DESIGN_HEIGHT_FT - 20)),
                                   ("R-HD", 25, 5 + max(0, DESIGN_HEIGHT_FT - 25))):
        zr = rule("milwaukie", zone)
        assert zr.setback_side_ft == 5, "the printed figure must not move"
        sb = zr.step_back_side
        assert sb is not None and sb.slope_degrees == 45
        assert round(sb.rise, 6) == 1.0, "45 degrees is a 1:1 plane"
        assert zr.effective_setback_side_ft() == pytest.approx(effective)
        assert zr.effective_setback_side_ft(at_ft) == 5

    # And the plane only ever pushes the building AWAY from the line.
    for juris, zones in (("gresham", ("LDR-5", "LDR-7", "TR", "LDR-SW", "LDR-PV")),
                         ("milwaukie", ("R-MD", "R-HD"))):
        for zone in zones:
            zr = rule(juris, zone)
            assert zr.effective_setback_rear_ft() >= zr.setback_rear_ft
            assert zr.effective_setback_side_ft() >= zr.setback_side_ft


def test_a_collapsed_combined_side_yard_is_not_a_mistake(audit_scan) -> None:
    """The one row where rules.yaml is right and the corpus is only richer.

    Lake Oswego states both halves of the rule -- 5 feet on one side, 15 across
    both -- and the corpus holds both. rules.yaml has a single symmetric side
    field, so the only number it can carry that satisfies the combined test is
    half of it. Editing it to the corpus's per-side 5 would look like fixing a
    divergence and would screen a 10-foot combined yard against a code that
    asks 15.
    """
    diverge, _uncited, _agree = audit_scan
    found = {d.key for d in diverge
             if not d.is_permission_blocked and not d.is_step_back
             and d.is_side_total_collapse}
    assert found == KNOWN_SIDE_TOTAL_COLLAPSE, sorted(
        found ^ KNOWN_SIDE_TOTAL_COLLAPSE
    )

    for d in diverge:
        if d.is_side_total_collapse:
            assert d.shipped * 2 == d.side_total
            # The corpus base is the SMALLER number here, which is exactly why
            # this cannot be treated as drift and reconciled downward.
            assert d.shipped > d.corpus[0]


def test_the_two_files_disagree_about_the_use_in_exactly_the_known_zones() -> None:
    """The worst kind of divergence, and the shortest list.

    A setback that is five feet out moves a lot between green and review. A
    `quadplex_allowed` that is out decides whether the zone is screened at all,
    and each of these has the pipeline screening a zone the corpus's base value
    reads as closed to the pod. LR7 is open through a conditional use, Portland
    RF and the county's RF and LR5 through the state middle housing law
    (2026-09-30); Wilsonville's RN was flipped to false on 4.127(.02)B.1.a.ii,
    "quadplexes are not permitted", against a state preemption argument that is
    real but untested.
    """
    audit = _audit()
    splits = audit.permission_splits()
    keys = {s.split(": ")[0] for s in splits}
    assert keys == KNOWN_PERMISSION_SPLITS | PORTED_FROM_A_VARIANT, splits


def test_a_ported_split_is_a_variant_the_port_opened() -> None:
    """Each Washington split is the port's own rule, not a misreading.

    The corpus base is False and at least one variant is True: that, and only
    that, is what `port_from_flats._allowed` turns into a True row.
    """
    audit = _audit()
    top, corpus = audit._load()
    seen = set()
    for juris, z, zl, _layer in audit._pairs(top, corpus):
        key = f"{juris}/{z['zone']}"
        if key not in PORTED_FROM_A_VARIANT:
            continue
        seen.add(key)
        allowed = zl.values["quadplex_allowed"]
        assert allowed.value is False and any(v.value is True for v in allowed.variants), key
    assert seen == PORTED_FROM_A_VARIANT


def test_every_split_but_rn_is_a_path_the_corpus_holds() -> None:
    """A split that is really a relief says so in the audit line.

    The state-law rows were opened because the corpus carries a
    `state_middle_housing` path for them, and LR7 because it carries a
    conditional use. If one of those paths is ever removed from the corpus,
    the line falls back to a bare "False" and this goes red -- the row is
    then screening a zone the corpus closes outright. The Washington rows
    (PORTED_FROM_A_VARIANT) name the corpus's own condition.
    """
    audit = _audit()
    for s in audit.permission_splits():
        if s.startswith("wilsonville/RN:"):
            continue
        if any(s.startswith(f"{k}: ") for k in PORTED_FROM_A_VARIANT):
            continue  # the port's own rule; pinned by the test above
        assert ("conditionally permitted" in s
                or "permitted only by the state middle housing law" in s
                or "permitted only when " in s), s


def test_neither_disputed_permission_can_reach_a_green() -> None:
    """The assertion the list above cannot make, and the one that matters.

    Both rows claim a permission the corpus denies, which is the direction that
    manufactures greens -- and neither can, because both carry
    `confidence: needs_verification` and s7 caps such a lot at REVIEW however
    much else it clears. That is the whole reason the rows are allowed to stand
    while the legal question waits for a person: the looser permission buys the
    zone a measurement, not a verdict.

    So this is not a restatement of the count. If somebody promotes either row
    to `verified` without settling the preemption argument behind it, the count
    above does not move and 664 lots become eligible for a green list on a
    reading the corpus rejects. This test is what goes red instead.
    """
    audit = _audit()

    assert audit.live_permission_splits() == []
    for s in audit.permission_splits():
        assert "[capped at review by needs_verification]" in s


def test_rn_dimensions_wait_on_the_rn_permission(audit_scan) -> None:
    """Five numbers held behind one question.

    RN's dimensional differences are real, but reconciling them would mean
    picking a Frog Pond West sub-district table on behalf of a zone that may
    turn out to be closed to this building entirely. They are listed so they
    are not mistaken for agreement, and pinned to the permission split so that
    answering that question is what releases them.
    """
    diverge, _uncited, _agree = audit_scan
    found = {d.key for d in diverge if d.is_permission_blocked}
    assert found == KNOWN_PERMISSION_BLOCKED, sorted(
        found ^ KNOWN_PERMISSION_BLOCKED
    )
    for d in diverge:
        if d.is_permission_blocked:
            assert d.zone_key in KNOWN_PERMISSION_SPLITS


def test_the_village_zone_mirrors_exactly(audit_scan) -> None:
    """Wilsonville V, added 2026-09-01, and the point of adding the audit.

    Every number the site plan will screen 2,508 Villebois lots with came out
    of the corpus reading rather than beside it, so there is nothing here for
    the divergence list to catch. That is what a zone written after the audit
    exists looks like.
    """
    diverge, _uncited, _agree = audit_scan
    assert not [d for d in diverge if d.jurisdiction == "wilsonville"
                and d.zone == "V"]

    v = _zone("wilsonville", "V")
    assert v["quadplex_allowed"] is True
    assert v["min_lot_sqft"] == 7000
    assert v["setback_front_ft"] == 20
    assert v["confidence"] == "needs_verification"


#: The dimensions the two files hold under different names, split by whether
#: the two names measure the same line on the ground. Frozen as keys so a
#: newly encoded city cannot join either list silently -- the whole point is
#: that the safe half and the unsafe half look identical until somebody reads
#: the table heading.
KNOWN_ALIAS_SAME_EDGE: frozenset[str] = frozenset({
    "west_linn/R-40.min_frontage_ft", "west_linn/R-20.min_frontage_ft",
    "west_linn/R-15.min_frontage_ft", "west_linn/R-10.min_frontage_ft",
    "west_linn/R-7.min_frontage_ft", "west_linn/R-5.min_frontage_ft",
    "west_linn/R-4.5.min_frontage_ft", "west_linn/R-3.min_frontage_ft",
    "west_linn/R-2.1.min_frontage_ft",
    "west_linn/MU.min_frontage_ft",
})

#: EMPTY since 2026-09-11, and it held seven rows for a year before that: six
#: Oregon City zones and Tualatin's RL, every one a mid-lot WIDTH -- OCMC
#: 17.04.700 "between the midpoints of the two principal opposite side lot
#: lines", TDC 31.060 "at the center of the lot" -- carried in a street
#: frontage column because there was no other, and judged against the street
#: edge because that is what the column is judged against. They left by a
#: column: `ZoneRule.min_lot_width_ft` exists, the seven numbers moved into
#: it, and MIRRORED compares them under their own name. The list stays because
#: the way onto it is still open -- port a city's "lot width" into
#: `min_frontage_ft` and it lands here -- and the way off is the same as it
#: was: move the number, name the measure.
KNOWN_ALIAS_WRONG_EDGE: frozenset[str] = frozenset()


def test_the_frontage_numbers_are_quoted_after_all(audit_scan) -> None:
    """These nine read as uncited and were not.

    rules.yaml calls the standard `min_frontage_ft`; the corpus reads it off a
    row headed "Minimum lot width" and files it under that name. Every number
    matches a limb of the corpus value, which is the part that is fine. The
    part that has to stay fine is the next test.
    """
    audit = _audit()
    alias = audit.aliases()
    assert {a.key for a in alias} == (
        KNOWN_ALIAS_SAME_EDGE | KNOWN_ALIAS_WRONG_EDGE
    ), sorted({a.key for a in alias} ^ (KNOWN_ALIAS_SAME_EDGE | KNOWN_ALIAS_WRONG_EDGE))

    disagree = [str(a) for a in alias if not a.agrees]
    assert not disagree, (
        "a rules.yaml frontage number no longer matches the width standard it "
        f"was read from: {disagree}"
    )

    # And they are gone from the uncited list, which is what they were mistaken
    # for before anyone looked at the field names.
    _diverge, uncited, _agree = audit_scan
    assert not [u for u in uncited if "min_frontage_ft" in u], uncited


def test_none_of_them_measure_the_wrong_line_on_the_lot() -> None:
    """The finding, frozen -- at zero, which is where it took a column to get.

    s7 compares a lot's measured `frontage_ft` -- boundary that touches a
    street -- against `min_frontage_ft`. Oregon City 17.04.700 defines lot
    width "between the midpoints of the two principal opposite side lot lines";
    Tualatin TDC 31.060 measures it "at the center of the lot". Neither is the
    street edge, and for a year both sat in the frontage column and were
    judged against it: 896 Oregon City lots and 92 Tualatin lots excluded at
    `below_min_frontage` on a line the code never measured, 605 of them
    already fitting the pod inside their own envelope.

    Since 2026-09-11 those numbers live in `min_lot_width_ft`, s4 takes the
    measurement each city's glossary describes, and the alias fires only in
    West Linn, whose tables head the row "Minimum lot width AT FRONT LOT
    LINE". That is the only reason its nine are safe, and it is asserted
    below rather than assumed.
    """
    audit = _audit()
    alias = audit.aliases()
    same = {a.key for a in alias if a.same_edge}
    wrong = {a.key for a in alias if not a.same_edge}

    assert same == KNOWN_ALIAS_SAME_EDGE, sorted(same ^ KNOWN_ALIAS_SAME_EDGE)
    assert wrong == KNOWN_ALIAS_WRONG_EDGE, sorted(wrong ^ KNOWN_ALIAS_WRONG_EDGE)

    # A jurisdiction earns the safe list by a reason somebody wrote down, not
    # by being absent from the unsafe one.
    for a in alias:
        if a.same_edge:
            assert "FRONT LOT LINE" in a.why, a.key


def test_nothing_in_the_screen_is_unquoted(audit_scan) -> None:
    """The uncited list is empty, and it took two corrections to get there.

    Fifteen rows were a naming difference. The other eighteen were three zones
    that adopt another zone's standards by reference -- Fairview R/SFLD says the
    R-10 chapter applies, RM/TOZ says RM, Happy Valley R20CC says R20 -- which
    is how the corpus encodes an incorporation so it keeps tracking its source.
    An audit that reads a zone's own block and stops sees three unread zones and
    would send somebody off to read code that has already been read.

    Zero here means every dimension the pipeline screens with is quoted to a
    line of a stored document. It is the strongest claim this file makes, so it
    is pinned rather than printed.

    With one kind of exception, written into the row itself: a Washington
    County yard the corpus has not read yet, which quadfit requires of a zone
    that allows the pod and `port_from_flats.py` holds at the largest yard the
    layer states anywhere, naming it PLACEHOLDER in the row's notes. Those,
    and only those, may be unquoted -- FLATS answers such a lot UNKNOWN.
    """
    _diverge, uncited, agree = audit_scan
    audit = _audit()
    top, corpus = audit._load()
    placeholders = set()
    for juris, z, _zl, _layer in audit._pairs(top, corpus):
        m = re.search(r"PLACEHOLDER ([a-z_, ]+):", z.get("notes") or "")
        if m:
            placeholders |= {f"{juris}/{z['zone']}.{f.strip()}" for f in m.group(1).split(",")}
    assert {u.split("=")[0] for u in uncited} == placeholders, uncited
    # 16 -> 27 on 2026-10-19: the zones the ORS 197A.400 lane admits (FOLLOWUPS 85).
    # 27 -> 25 on 2026-11-08 (FOLLOWUPS 147, f4ac56b0): Washington County TO:R24-40 and
    # TO:R40-80 front yards are read (Table B(2) prints "None"), no longer placeholders.
    # 25 -> 26 on 2026-11-08 (FOLLOWUPS 52): Clackamas SCMU's front yard, keyed by ZDO
    # 1005.09 to Map 1005-1's street types, which nothing reads.
    # 26 -> 25 on 2026-11-09 (FOLLOWUPS 52): SCMU's front yard read off Map 1005-1
    # (10 ft, the Landscape minimum), no longer a placeholder.
    # 25 -> 22 on 2026-12-05 (rel17 coverage pack): Estacada R-2's three yards are read
    # (flats/glad-sight-240, EMC 16.20.040) and port_from_flats.py re-ported the row.
    # 22 -> 18 on 2026-12-08 (rel18 round 3, lane washco-mixed-use): Washington County
    # NMU and CCMU's interior side and rear yards are read (CDC 392-8 note (3)) and
    # port_from_flats.py re-ported the rows -- four placeholders gone.
    # 18 -> 5 on 2026-12-11 (rel19 pack, merged re-port): Washington County TO:R24-40,
    # TO:R40-80 and TO:BUS's seven yards (washco-transit-431), Estacada C-1's three
    # (clackamas-small-cards) and Cornelius CMU's three (washington-cities-cards) are read.
    # Left: Milwaukie SMU side and rear, Washington County CBD's three yards.
    # 5 -> 8 on 2026-12-13 (steps-allowance-271, FOLLOWUPS 271): King City SF opens
    # on the state middle housing path; chapter 16.88 states no yard, so its three
    # are placeholders and FLATS answers the lot UNKNOWN on them.
    assert len(placeholders) == 8
    assert agree > 460, agree


def test_an_adopted_zone_reports_the_standards_it_adopts() -> None:
    """The mechanism behind the row above, tested where it is load-bearing.

    R/SFLD is a Metro map label, not a chapter of the Fairview code. The layer
    holds it as a pointer at R-10 and nothing else; resolving it has to produce
    R-10's numbers or the audit is comparing rules.yaml against an empty zone
    and calling the silence agreement.
    """
    audit = _audit()
    from flats.rules.loader import load_rules

    layer = load_rules()["or/multnomah/fairview"]
    sfld = layer.zones["R/SFLD"]
    assert sfld.like is not None and sfld.like.zone == "R-10"
    assert "min_lot_sqft" not in sfld.values, "R/SFLD states its own lot size now"

    effective = audit._effective(layer, sfld)
    r10 = layer.zones["R-10"]
    assert effective["min_lot_sqft"].value == r10.values["min_lot_sqft"].value


#: Zones the corpus says permit a four-plex and rules.yaml has no entry for, so
#: `s3_filter` drops every lot in them at `zone_not_in_rules` before anything is
#: measured. Counted for the first time on 2026-09-02 and worth **76,752 lots**
#: -- 30% of the universe, and the largest recoverable pool measured to date.
#: Lake Oswego is listed and contributes none of them: the jurisdiction is
#: `eligible: false` by owner decision, so its rows are reference rather than
#: debt. Portland is 74,446 of the 76,752.
#:
#: It survived five weeks because the direction is safe: a lot the screen never
#: looks at cannot come back green by mistake. That is also why nothing reported
#: it. Every ledger in this project counts what it was pointed at, and the audit
#: that compares these two files compared them NUMBER BY NUMBER, for zones they
#: both hold. Neither had ever been read as a LIST.
#:
#: Frozen so the debt cannot grow while it is being paid down. A zone leaves
#: this list by being encoded in rules.yaml, never by being deleted from it.
UNSCREENED_ZONES: dict[str, tuple[str, ...]] = {
    # All that is left of the 35. The other 29 were ported on 2026-09-02 and
    # every one arrived `needs_verification`, so their lots reach REVIEW rather
    # than GREEN -- work to do, not lots to buy.
    #
    # Lake Oswego's six stay, and they are not debt: the jurisdiction is
    # `eligible: false` by owner decision, so nothing screens there at all and
    # a zone the screen never reaches costs nothing. They are listed because a
    # decision that can be reversed should leave its consequences visible.
    "lake_oswego": ("R-10", "R-15", "R-2", "R-6", "R-DD", "R-W"),
}


#: The same silence, arrived at the other way round, and it needs its own name
#: because the ratchet above cannot hold it.
#:
#: :data:`UNSCREENED_ZONES` was frozen on the assumption that the list could
#: only grow through neglect -- somebody encoding a zone in the corpus and not
#: carrying it across. On 2026-09-08 it grew twice in one evening for the
#: opposite reason: the corpus is being extended faster than ``rules.yaml``, on
#: purpose, because FLATS replaces this pipeline rather than feeding it.
#:
#: WHY THESE ARE NOT SIMPLY PORTED, which is the question the frozen list
#: answers with "they should be". Nine of the ten hang on a condition
#: ``rules.yaml`` has no way to write down:
#:
#:   * Oregon City's five state their setbacks twice -- "Minimum required
#:     setbacks if not abutting a residential zone: None", and twenty feet
#:     where it does abut one. The corpus holds that as a base value with a
#:     variant keyed on `abuts_residential_zone`, an unmeasured site fact, so
#:     the screen returns UNKNOWN rather than GREEN. ``rules.yaml`` holds one
#:     number per field. Porting the zero produces a measurement that is wrong
#:     on exactly the lots where the standard bites; porting the twenty
#:     disagrees with the corpus, and the number-by-number half of this same
#:     audit would then report it as drift. Neither is the truth.
#:   * MR-1 and MR-2 in unincorporated Clackamas are the same shape through
#:     Table 315-4's note 14, ruled `unmeasured` against
#:     `abuts_lower_density_zone`.
#:
#: The tenth, PMD, could be ported and is held with the other three so the
#: reason for the group stays one reason.
#:
#: This list is not frozen the way the one above is. It may grow, because the
#: corpus is meant to; what it may not do is grow SILENTLY, which is the whole
#: property this test defends. Every entry names the zone, and the assertion
#: below fails the moment one appears that nobody has written a line for.
#:
#: EMPTIED 2026-09-23, and the answer to the problem above turned out to be
#: the envelope, not the table. The nine were ported with each conditioned
#: setback at its LARGER limb -- twenty in Oregon City, note 14's ten on MR-1
#: and MR-2 -- because s5 carves the envelope's sides with the rules.yaml
#: number and nothing downstream widens them, so the smaller limb is the one
#: that could manufacture a green. FLATS answers the condition per lot from the
#: zone s4 reads across each line; this file supplies the conservative
#: envelope it is read against. And the drift worry was unfounded: `scan()`
#: counts a rules.yaml figure matching ANY limb of a corpus value as
#: agreement, so the twenty is not reported. See the comment above the rows in
#: rules.yaml, and `test_a_conditioned_port_carries_its_larger_limb` below.
#:
#: 2026-10-14: two again. Steph's review rule admits Clackamas HDR and SCMU
#: (design review, YELLOW in FLATS), and neither can be ported: HDR's
#: dimensions were never encoded (its setbacks are the 1005.02(L) solar plane,
#: which needs a lot line's bearing), and SCMU's front setback is keyed to a
#: street-type map (1005.09) nothing reads. quadfit refuses a zone with no
#: yards, so they wait here until the corpus fills them.
#:
#: 2026-10-14, later: one. The lot-line-bearing lane encoded HDR's dimensions
#: (FOLLOWUPS 61) and its row is ported; SCMU still waits.
#:
#: 2026-11-08: none (FOLLOWUPS 52, flats/dropped-lots-fairview). SCMU is ported
#: with its front yard a PLACEHOLDER, the way the Washington County and ORS
#: 197A.400 rows are: FLATS answers its lots UNKNOWN on the unread yard, and
#: its 34 lots are measured instead of dropped `zone_not_in_rules`.
AHEAD_OF_QUADFIT: dict[str, tuple[str, ...]] = {}


def test_a_zone_missing_from_the_pipeline_is_a_debt_somebody_wrote_down() -> None:
    """The gap that comparing numbers could never find.

    Two files carry a zone's dimensions and they had been checked against each
    other figure by figure, for every zone they both hold. That is not the same
    as checking the LISTS. Doing that on 2026-09-02 found 35 zones the corpus
    says a four-plex is permitted in and rules.yaml has never heard of --
    Portland's RM1, RM2, EX, CM2 and CX among them, which is 74,446 of the
    76,752 lots involved.

    Every one of those lots is dropped at `zone_not_in_rules` before it is
    measured, so nothing about it can ever be wrong in the dangerous direction.
    That is precisely why it lasted: safety made it silent.

    This list may SHRINK, by encoding the zone. It may not grow, and a zone may
    not leave it by being removed from the corpus.

    It grew anyway on 2026-09-08, and the growth was correct: the corpus is
    now being extended faster than ``rules.yaml``, deliberately, because FLATS
    replaces this pipeline rather than feeds it. So the assertion is against
    :data:`UNSCREENED_ZONES` and :data:`AHEAD_OF_QUADFIT` together -- the first
    still frozen as debt, the second an open list that may grow and may not
    grow silently. Whichever side a zone is on, appearing on neither is what
    fails.
    """
    audit = _audit()
    found = {j: tuple(z) for j, z in audit.unscreened_zones().items()}
    expected = {
        j: tuple(sorted(set(UNSCREENED_ZONES.get(j, ())) | set(AHEAD_OF_QUADFIT.get(j, ()))))
        for j in set(UNSCREENED_ZONES) | set(AHEAD_OF_QUADFIT)
    }
    assert found == expected, (
        "zone coverage moved: "
        f"{sorted(set(found) ^ set(expected))} differ by jurisdiction, "
        f"and per-jurisdiction "
        f"{ {j: sorted(set(found.get(j, ())) ^ set(expected.get(j, ()))) for j in set(found) | set(expected)} }"
    )


#: The site facts about the zone ACROSS a lot line. FLATS answers each per lot
#: from s4's per-line reading; rules.yaml cannot, and carries one number.
NEIGHBOUR_FACTS: frozenset[str] = frozenset({
    "abuts_residential_zone",
    "abuts_lower_density_zone",
    "abuts_nonresidential_zone",
})


def test_a_conditioned_port_carries_its_larger_limb() -> None:
    """A side yard that turns on the neighbouring zone is carved at its widest.

    s5 cuts the envelope's SIDES with the rules.yaml figure and nothing after
    it widens them: FLATS reconciles the rear (`behind`) and never the sides.
    So where the corpus says "0, or 20 if a residential zone abuts", a rules.yaml
    zero builds the envelope a house-backing lot is not allowed, and the screen
    reads its fit off that envelope. The larger limb costs fit on the lots
    where the condition is false and can never buy a green; that is the
    direction the port took on 2026-09-23 for Oregon City's commercial side
    and Clackamas MR-1 / MR-2, and this holds every row to it.

    Only the side is held. The rear's difference is charged back per lot, and
    a zone's other limbs (a band, a lot-type) are not neighbour facts.
    """
    audit = _audit()
    top, corpus = audit._load()
    short: list[str] = []
    for juris, z, zl, layer in audit._pairs(top, corpus):
        shipped = z.get("setback_side_ft")
        value = zl.values.get("setback_side_ft")
        if shipped is None or value is None:
            continue
        limbs = [
            float(v.value)
            for v in value.variants or ()
            if v.value is not None and NEIGHBOUR_FACTS & set(v.when)
        ]
        if limbs and float(shipped) < max(limbs):
            short.append(f"{juris}/{z['zone']}: {shipped} < {max(limbs)}")
    assert short == [], short


#: Standards the corpus reads, cites and holds on a zone BOTH files carry, that
#: rules.yaml has no column for and that reach the pipeline no other way. The
#: step-back was one of these and it took a feature to close; this is the rest
#: of the list, with the number of zones each one is silent on.
#:
#: Most of them would not move a verdict. A minimum lot WIDTH is largely said
#: again by area and frontage; a garage entrance setback means nothing to a pod
#: with no garage; a minimum number of STORIES is not a constraint on a
#: two-storey building.
#:
#: `max_density_du_per_acre` looks like the dangerous one and is not: OAR
#: 660-046-0220(2)(b) forbids a Large City applying a density maximum to a
#: quadplex, and the state layer strikes it out with `exempt: true, preempts:
#: always`. West Linn's R-5 prints 8.7 units per acre against a 5,000 sq ft
#: minimum lot -- four units is four times that -- and the zone still is not a
#: wall, because the state says the row does not apply. A column here would
#: have to carry the exemption too, and not having one carries it by accident.
#:
#: Two are live, and both were measured on 2026-09-02 against the pre-overlay
#: run rather than argued about.
#:
#: A MAXIMUM front setback pushes the building toward the street and the
#: placement search has never heard of it. 23 zones state one and 21 of them are
#: `needs_verification`, so their lots reach REVIEW anyway; the two that are
#: verified -- unincorporated Clackamas VR57 and Gresham CMF -- hold **zero
#: greens between them**. So the gap moves no verdict as the corpus stands,
#: which is a fact about the corpus and not about the rule. (Portland IR used to
#: be the 24th and the reason to keep looking: 13 ft minimum against a 10 ft
#: maximum, no legal front setback at all. Resolved 2026-09-02 -- see the note
#: below the list.)
#:
#: The other live one was minimum density, and it left this list the same day
#: it arrived: 2026-09-02, count 14 -> 13. (2)(b) is about maximums and no part
#: of -0220 relieves a quadplex of a floor, so a lot can be too BIG for four
#: units to be enough -- 110 of 10,106 greens, every one in Oregon City, sat
#: above their zone's. `flats.score.screen` already applied it and this pipeline
#: had no column, so it was a gap between two screens rather than an unread
#: rule, and the cheapest close was the column. It is now mirrored on all 40
#: zones that state a floor, checked by the mirror audit like any other
#: dimension, and s7 routes a lot over its floor to REVIEW rather than RED --
#: the code divides by NET developable area and nothing here surveys that, so
#: clearing the floor on gross area settles it and failing on gross area does
#: not.
#:
#: THE OTHER SIX, WALKED 2026-09-02. Six entries had a place on this list and
#: no reason on it, which is the same shape of silence the list was built to
#: end. Two kinds of answer came back, and the difference between them is the
#: only part worth remembering.
#:
#: INERT BY ARITHMETIC -- these cannot bite whatever the corpus does next,
#: because the pod's own numbers clear them:
#:   * `max_units`: both Gladstone zones state FOUR. The pod is four units. A
#:     cap met exactly is not a cap, and it would still be met if Gladstone
#:     were the greenest city in the screen.
#:   * `min_units_at_trigger` / `min_density_trigger_lot_sqft`: the floor is
#:     TWO units on every one of the five zones -- Portland R2.5/R5/R7 above
#:     5,000/10,000/14,000 sq ft, and unincorporated Multnomah's two copies of
#:     the same Portland sections. Four clears two on any lot.
#:   * `min_building_separation_ft`: 10 ft between buildings, Fairview and
#:     Happy Valley (and since 2026-09-23 Clackamas PMD's 10 and VA's 20). The
#:     pod is ONE building. There is nothing to separate it from.
#:
#: ZERO GREENS TODAY -- a fact about the corpus, not about the rule, and it can
#: change the moment one of those zones is verified:
#:   * `min_landscaped_pct` is the biggest of the thirteen after lot width, and
#:     the only one that would plainly compete with the pod for ground: 20% in
#:     Fairview and Happy Valley, 30% in Portland's RM zones. Its 33 zones hold
#:     50,132 lots on the 2026-09-02 run and **not one of them is green** --
#:     46,205 red and 3,927 in review. Every Portland zone on the list is one
#:     of the 29 recovered ones, which are `needs_verification` and capped at
#:     review; Fairview and Happy Valley have no greens at all.
#:   * `min_lot_depth_ft` WAS the sharpest of these and is now CLOSED -- see
#:     the 2026-09-11 entry below. The argument recorded here for leaving it
#:     alone was that no green-producing zone's greens were anywhere near their
#:     depth floor, so a column would be "for a lot that does not exist yet".
#:     That reasoning was sound about GREENS and silently wrong about the
#:     screen: it measured the risk of the column changing an answer instead of
#:     the risk of never asking the question, and the second is the one a
#:     screen is judged on. It is kept here rather than deleted because it is a
#:     shape worth recognising again -- "this would move nothing" is an
#:     argument for cheapness, never for correctness.
#:   * `max_lot_depth_ratio` (3:1, four Fairview zones) and
#:     `setback_side_total_ft` (Lake Oswego R-7.5) sit behind cities with no
#:     greens -- Lake Oswego is `eligible: false` and its side yard already has
#:     its own entry in KNOWN_SIDE_TOTAL_COLLAPSE.
#:
#: A THIRD WAY OFF THE LIST, found 2026-09-02: `setback_front_max_ft` 24 -> 23.
#: Portland's IR left it, and not by getting a column. Its maximum front
#: setback had been stated flat at 10 ft while its minimum -- the corpus's only
#: standard measured off the BUILDING, 1 ft per 2 ft of height -- comes to 13 ft
#: for the pod. Table 150-2's note [5] says "for frontages where the maximum
#: building setback applies, there is no minimum setback", and the maximum's own
#: row is headed "Street Lot Line, Transit Street or Pedestrian District". So
#: the ceiling reaches only the frontage where the floor lifts: 13 and no
#: ceiling off a transit street, no floor and 10 on one. Held flat, the two
#: described a zone no building fits in. The maximum is now exempt at the base
#: with the 10 as a transit-street variant, so the corpus no longer holds a
#: number there and this pipeline no longer needs a column for one.
#:
#: That is a reading, not a deletion, and it is the only kind of shrink allowed
#: besides a column: the standard has to stop applying, quoted, on the page.
#:
#: Frozen so the list cannot grow quietly. A standard leaves it by getting a
#: column or by being read as not applying, never by being dropped from the
#: corpus.
#: MOVED 2026-09-08, and two of the moves had been sitting red for days
#: because nothing runs this directory. `Lot Analysis/quadfit/tests` is in no
#: CI job -- the light gate runs `tests/` and `flats/tests` -- so the mirror
#: audit, the only thing comparing what the screen RUNS on against what was
#: READ, went stale the moment a corpus commit landed without somebody
#: remembering to run it by hand. Three moves, attributable to the line:
#:
#:   8a6924a5  -3 setback_garage_entrance_ft  (67 -> 64) three numbers quoted
#:             from an exception and held as the rule, withdrawn
#:   c9ed261f  +3 setback_front_max_ft        (23 -> 26) three dismissals that
#:             quoted a number and declined it anyway, encoded
#:   this one  +1 to five fields              Oregon City R-2
#:
#: A CI step now runs this directory, which is the actual fix; the numbers
#: below are the second fix.
#:
#: MOVED AGAIN 2026-09-10, and the CI step did exactly what it was put there to
#: do -- it went red and stayed red, which is how this was found. Four moves,
#: and only the last of them belongs to the commit that is writing this line:
#:
#:   01df7d29  +1 min_building_height_ft     (-- -> 1) the field did not exist
#:             before that commit; Troutdale MU-3 states a floor of 25 ft and
#:             this pipeline has no column for a MINIMUM height. It is the one
#:             shape where an unheld standard buys a false GREEN rather than a
#:             false RED, so it is the entry on this list to close first.
#:   e8c9dd11  +1 min_lot_width_ft           (66 -> 67)
#:             +6 min_lot_depth_ft           (29 -> 35) Milwaukie R-MD/R-HD and
#:             Gresham's low-density family. That commit is the only one in the
#:             range that encoded a lot width or depth, and `rules.yaml` has not
#:             been touched since the numbers below were last written -- so
#:             every move here came from the corpus side, which is the ordinary
#:             direction: reading a page creates the debt, it does not pay it.
#:   this one  +8 min_average_lot_width_ft   (-- -> 8) West Linn states an
#:             average lot width beside the width at the front lot line, and
#:             CDC 02.030 measures them on two different lines. `rules.yaml`
#:             has one width slot and `lot_width_measure` names one measure per
#:             city, so the second row has nowhere to go. Direction of the
#:             error is a possible false GREEN on a lot that tapers -- the
#:             audit's own docstring carries the long version.
#:
#: Three of the four had been red on `main` before anybody looked: SIX
#: consecutive CI runs failed on this step -- e8c9dd11, 048938f6, b32583bd,
#: 01df7d29, ffe4bf56, a3bbd72d -- each one pushed and deployed on top of the
#: red, and because the full gate is gated on the light gate, the integration,
#: E2E, Trivy and Semgrep steps were SKIPPED all six times. The list is a
#: ratchet, not a report: it is only worth what somebody does when it moves.
#:
#: SHRANK 2026-09-11, and by a column rather than a reading -- the first time
#: an entry has left this list that way:
#:
#:   this one  -35 min_lot_depth_ft          (35 -> gone) `ZoneRule` grew a
#:             `min_lot_depth_ft`, `s7.policy_gates` judges it, and s4 had
#:             already begun measuring the depth each city's own glossary
#:             defines. Nothing had to be read to close it; the standard was
#:             encoded, cited and mirrored all along, and what was missing was
#:             a column here and a measurement there. Both now exist.
#:
#:             `max_lot_depth_ratio` deliberately STAYS at 4. Fairview states
#:             depth as a multiple of width in four zones, and this pipeline
#:             measures Fairview's depth and not its width -- so the ratio has
#:             one of its two terms. Encoding it against a missing width would
#:             be a number divided by nothing, which is worse than the gap.
#:
#: SHRANK AGAIN 2026-09-11, later the same day, by the same route:
#:
#:   this one  -67 min_lot_width_ft          (67 -> gone) `ZoneRule` grew a
#:             `min_lot_width_ft`; s4 measures the width under each city's own
#:             definition -- six forms across eleven cities -- and s7 judges
#:             it at `below_min_lot_width`. The seven Oregon City and Tualatin
#:             numbers that had been sitting in the frontage column moved into
#:             it, and fifty-seven more were carried across from the corpus
#:             under their own name. Sixty-four filled, not sixty-seven: R-3 in
#:             West Linn states only the front-line width, which is the
#:             frontage alias; Lake Oswego's R-7.5 is switched off; and
#:             Tualatin's RML is left blank on purpose, because TDC 31.060's
#:             "average lot width" is front-plus-rear over two, a seventh form
#:             nothing measures. That blank is now pinned in UNFILLED below,
#:             which is the ledger this shrink created a need for.
#:            -8 min_average_lot_width_ft    (8 -> gone) West Linn's second
#:             width row, the one measured at the midpoints of opposite lot
#:             lines. It is Oregon City's form under another name, so it
#:             needed no new measurement -- only somewhere to go. It goes in
#:             `min_lot_width_ft`, and the audit's REMAPPED table sends that
#:             column to the corpus's `min_average_lot_width_ft` for West Linn
#:             alone, so R-10's 50 is compared against the 50 it came from
#:             rather than the 35 on the row above it.
#:
#:             `max_lot_depth_ratio` STILL stays at 4, and the reason has
#:             flipped: Fairview's width now exists, so the ratio has both its
#:             terms. It is a follow-on, not a rider -- a ratio of two
#:             measurements is a new comparison, and this commit is already
#:             moving verdicts in eleven cities.
#: Grew 2026-09-23 by the nine AHEAD_OF_QUADFIT ports, every one of them
#: `needs_verification` so its lots reach REVIEW here: MR-1 / MR-2 / PMD
#: garage entrance, PMD / VA building separation, VA / MUC-2 / C / WFDD
#: maximum front, the four Oregon City landscaping minimums, MUC-1's storeys,
#: and the MUC-2 / MUD / WFDD minimum height (WFDD's storeys as well). FLATS
#: reads every one of them from the corpus; this pipeline does not.
#: Grew 2026-09-28 by `setback_street_off_corridor_ft` (FOLLOWUPS 8(d)): the
#: Map 130-1 side street's own number, a PER-LINE field only FLATS's envelope
#: reads. This pipeline keeps the corridor's 10 ft on every street line, the
#: strict end, so the gap can only cost it a lot, never grant one.
#: Grew 2026-09-29 by `setback_street_across_nonresidential_ft` (CM2, CM3, CE,
#: CX; Portland 33.130.215.B.1.b): the plain "none" row on a street line read
#: facing no RF-RM2/RMP zone across the street, a PER-LINE field only FLATS's
#: envelope reads. This pipeline holds the across-the-street 5 on every street
#: line, the strict end, so again the gap can only cost it a lot.
#: Grew 2026-10-01 by one `min_landscaped_pct` (Happy Valley FU-10, opened on
#: the state middle housing path, takes the city's 20 percent like R-40).
#: Grew 2026-09-30 by Washington County's six jurisdictions, whose rows
#: came from the corpus (port_from_flats.py): the garage entrance, front
#: maximum, density, separation, storeys, unit caps and minimum heights of
#: those zones, plus seven fields only their codes state -- the parking area's
#: share of the frontage, the aisle widths, the driveway approach, the corner
#: access street, impervious cover and average lot width. FLATS reads them all.
#: Grew 2026-10-07 by Sandy (FOLLOWUPS 53): `min_landscaped_pct` (R-2 and R-3, 25 percent)
#: and `max_density_du_per_acre` (R-1, R-2, R-3), figures this pipeline has no column for.
#: Grew 2026-10-07 by Estacada (FOLLOWUPS 53): `min_landscaped_pct` (the commercial zones, 5 percent).
#: Grew 2026-10-07 by Canby (FOLLOWUPS 53): `max_density_du_per_acre` (R-1.5 and
#: C-R, 13 an acre) and `max_impervious_pct` (R-1.5, R-2 and C-R, 70 percent)
#: are the code's figures and FLATS reads them; this pipeline has no column
#: for either.
#: Grew 2026-10-08 by Tigard and Cornelius (FOLLOWUPS 51), whose rows came from
#: the corpus too: stall and aisle geometry, driveway widths, a ground-story
#: height, covered parking and a solar-shade limit that only FLATS reads.
#: Grew 2026-10-08 by the zone-gap ports (FOLLOWUPS 52b): Gresham DCC/DTM, Tualatin CC and
#: Fairview TCC/VC add `setback_front_max_ft` (2), `max_density_du_per_acre` (2),
#: `min_landscaped_pct` (2), `setback_garage_entrance_ft` (3) and `front_lot_line_through` (1).
#: Then the same day the (a) zones (FOLLOWUPS 52a): Gladstone C2/MR, Tualatin RMH/RH/RH-HR/MUC,
#: Milwaukie GMU/DMU and West Linn MU add front-max, stories, density, landscaping and
#: building-height standards, and the first two parking-lot rules this pipeline cannot hold.
#: Grew 2026-10-19 by the townhouse-lots merge (FOLLOWUPS 93, carrying 85): the zones
#: the ORS 197A.400 lane admits and the townhouse unit-lot rows add front-max, density,
#: landscaping, garage-entrance, unit-count and review-tier standards.
#: Grew 2026-12-09 by Molalla (molalla-encode): R-2 and R-3 each add front-max
#: (and its streets), density, landscaping, open-space dimension, side total,
#: review tier and the lot-of-record relief and condition (+2 each).
UNEXPRESSIBLE: dict[str, int] = {
    #: FOLLOWUPS 153 (2026-11-08): the front-door orientation rule per place
    #: (required / alternative / not_required / unclear). quadfit has one
    #: orientation column, written entrance_only for every place; the new
    #: field is read by FLATS alone. (61 for an hour in round 2, while Oregon
    #: City's six residential zones carried their own blocks; round 3 folded
    #: them back into the city default.)
    # 55 -> 57 (rel6 2026-11-09, combining two lanes): +1 FOLLOWUPS 155
    # (flats/ci1-quadfit) Portland CI1 pairs with its RICAP 11 block, which
    # imports RM1's standards whole; +1 FOLLOWUPS 52 (flats/dropped-lots-fairview)
    # Clackamas SCMU ported.
    # 57 -> 65 on 2026-11-09 (FOLLOWUPS 162, flats/tigard-entrances): Tigard RES-A to
    # RES-E, MUR, MUC (18.280.040.H) and MU-CBD (18.650.080.A) record `required`.
    # 65 -> 68 on 2026-12-09 (flats/washco-transit-431): Washington County TO:R24-40,
    # TO:R40-80 and TO:BUS, 431-5.2 B(2) entrance oriented to the street.
    "entrance_faces_street": 68,
    #: rel4 move-read finding 2 (2026-11-08): the angle a door face may stand
    #: off the street (`entrance_angle_max_deg`, the printed 45 or 0) -- read
    #: by the FLATS facing fitter alone; quadfit has no angle column.
    # 25 -> 26 on 2026-11-09 (rel6: ci1-quadfit x rel4-fixes): CI1 is `like: RM1`
    # and so carries RM1's door angle.
    #: FOLLOWUPS 159 (2026-11-09): +1, Tigard TMU 45 (18.660.080.C.2).
    # 26 -> 27 on 2026-11-09 (rel6: CI1 +1 and FOLLOWUPS 159 Tigard TMU +1).
    "entrance_angle_max_deg": 27,
    #: FOLLOWUPS 109 chunk 4 (2026-10-28): Gresham's eight townhouse-only districts
    #: (CNTH, CNTM, CNRM, DMU, DEM, DCL, RTC, THR-SW) carry their townhouse rows --
    #: storeys, density ceilings, maximum fronts, garage setbacks, discretion and
    #: RTC's Rockwood frontage share -- none of which this file has a column for.
    # 125 -> 125 and 60 -> 61 (rel6 2026-11-09, combining two lanes): +1 garage and +1
    # landscaped for FOLLOWUPS 155 (flats/ci1-quadfit), Portland CI1 on its RICAP 11 block
    # (RM1's standards); -1 garage for FOLLOWUPS 112 (flats/pagecheck-findings), Wilsonville
    # OTR's garage setback NOT ENCODED (the OTR book measures it from the front building
    # line, which no field holds; 4.138(.04)A puts the book first).
    # 2026-12-09 +5: Forest Grove encoded (forest-grove-encode).
    "setback_garage_entrance_ft": 130,
    # 61 -> 77 on 2026-11-28 (rel12): flats/credit-clack-1009 gives the ZDO 1009 districts a
    # landscaping minimum and flats/credit-milwaukie-vegetation R-MD / R-HD a vegetation minimum.
    # 77 -> 80 on 2026-11-29 (flats/mult-docs-232, FOLLOWUPS 232): MR4, LR5 and
    # LR7 take 39.8045(C)(1)'s 15 % landscaping through design review.
    # 80 -> 82 on 2026-11-30 (rel16 pack round 2): flats/cards-wash -- Washington County
    # R-9 NB and R-24 NB, 25 percent (CDC 407-1.3); no lane re-counted this test.
    # 82 -> 84 on 2026-12-08 (flats/washco-mixed-use): Washington County NMU and
    # CCMU, 25 percent (CDC 407-1.3).
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 84 -> 87.
    # 87 -> 88 on 2026-12-11 (rel19 pack, counted at the merged re-port): Estacada C-1's 5% (clackamas-small-cards, via rulings-1211).
    # 88 -> 89 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "min_landscaped_pct": 89,
    # 2026-11-28 (rel12): flats/credit-pdx-narrow-cm, Portland CM2, CM3, CE, CX (33.130.215.B.1.b).
    "driveway_street_setback_barred": 4,
    # 2026-11-28 (rel12): flats/credit-beaverton-cm, Beaverton CM-RM S8 on top of S4.
    "open_space_pct_in_addition": 1,
    # 105 -> 104 on 2026-11-08 (FOLLOWUPS 147, 33911e99): Beaverton MR's maximum
    # is exempt -- note 18 confines it to 60.05.15.6 frontage, which MR is not.
    # 104 -> 107 (rel6 2026-11-09, combining two lanes): +1 FOLLOWUPS 52
    # (flats/dropped-lots-fairview), Clackamas SCMU's 15 ft maximum off Map 1005-1
    # (ZDO 1005.09(H)(1), (K)(1)); +2 FOLLOWUPS 112 (flats/pagecheck-findings), Gresham
    # DCC and DTM hold Table 4.1130's maximum front.
    # 107 -> 108 on 2026-11-10 (rel7 assembly): flats/drift-wash (FOLLOWUPS 166): Cornelius GMU re-read from Ord. 2026-06.
    # 108 -> 114 on 2026-11-28 (rel12): flats/rm-max-front (FOLLOWUPS 205 item 1): Portland RM1-RM4, RX and CI1 hold Table 120-4's transit-street maximum front.
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 114 -> 117.
    # 117 -> 118 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU's 10 ft maximum front (washington-cities-cards).
    # 118 -> 119 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    # +2 on 2026-12-24 (FOLLOWUPS 523): Gresham DRL-1, DRL-2, Table 4.1130.
    "setback_front_max_ft": 121,
    #: FOLLOWUPS 147 (2026-11-08): which streets a maximum front holds (named
    #: streets, every street, the front) and the share of the facade it binds --
    #: qualifiers of `setback_front_max_ft`, which this pipeline already cannot place.
    # 34 -> 36 on 2026-11-09 (pagecheck-findings): Gresham DCC and DTM hold Table
    # 4.1130's maximum front.
    # 36 -> 42 and 10 -> 16 on 2026-11-28 (rel12): flats/rm-max-front (FOLLOWUPS 205 item 1):
    # Portland RM1-RM4, RX and CI1 (transit streets or a Pedestrian District; 50% of the facade).
    # 42 -> 43 on 2026-11-29 (rel15 pack, flats/yg-census, FOLLOWUPS 58): Portland CE's
    # transit_else_one (33.130.215.C.2.d).
    # 43 -> 44 on 2026-12-05 (holds-pdx, flats/pdx-plan-measures): Portland EX's
    # transit_or_district (33.140.215).
    # 44 -> 56 on 2026-12-10 (flats/front-max-l8, FOLLOWUPS 247): Hillsboro
    # SCR-LD, SCR-OTC, SCR-DNC, SCC-SC, SCC-MM, MU-VTC (`one`) and MU-C
    # (`every`); Oregon City MUC-2 and Fairview R-10 and RM (`named_front`),
    # with the zones that take them by `like`.
    # 56 -> 58 on 2026-12-11 (rel19 pack): Molalla R-2 and R-3 (molalla-encode, +2 on 44).
    # 58 -> 59 on 2026-12-12 (rel19 pack): Milwaukie GMU `conditional` (MMC 19.303.4.C.2.b).
    # +2 on 2026-12-24 (FOLLOWUPS 523): Gresham DRL-1, DRL-2, Table 4.1130.
    "setback_front_max_streets": 61,
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    "setback_front_max_facade_pct": 17,
    # 2026-12-22 (FOLLOWUPS 323): what the maximum is measured to where it is
    # not the facade: Molalla R-2 and R-3 (a main door), Estacada D.
    "setback_front_max_measure": 3,
    #: FOLLOWUPS 131: Tualatin CO prints no base density (Table 50-2); its 25 is
    #: a Block 1 variant now, so CO leaves the count.
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 63 -> 66.
    # 66 -> 67 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "max_density_du_per_acre": 67,
    "min_building_separation_ft": 22,
    "min_density_trigger_lot_sqft": 5,
    "min_units_at_trigger": 5,
    # 4 -> 8 on 2026-10-21 (FOLLOWUPS 104(e)): Gresham SC, SC-RJ, CMU and CMF
    # hold Table 4.0430 row C, 0.5 : 1 width/depth. FLATS screens it; this
    # pipeline still compares no ratio of two measurements.
    "max_lot_depth_ratio": 8,
    # 14 -> 11 on 2026-11-09 (FOLLOWUPS 156): Gladstone R7.2, R10 and C1 are
    # held to Ord. 1545, whose 17.10.050 drops the "not more than four
    # dwelling units on a lot" sentence the codified table carried, so the
    # three rows read no unit cap.
    "max_units": 11,
    # 25 -> 26 on 2026-11-10 (rel7 assembly): flats/drift-wash (FOLLOWUPS 166): Cornelius GMU re-read from Ord. 2026-06.
    # 26 -> 27 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU's three storeys (washington-cities-cards).
    # 27 -> 28 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "max_height_stories": 28,
    "setback_side_total_ft": 5,
    #: New on 2026-11-18 (FOLLOWUPS 205, flats/gap-fixes): Milwaukie R-MD,
    #: MMC 19.301.5.A -- over 7,000 sq ft one side yard is 5 ft and the other
    #: 10 ft. FLATS cuts its own envelope with the larger on one side; this
    #: pipeline's s5 has one side yard and no column for a second.
    "setback_side_larger_ft": 1,
    #: 2026-11-08 (FOLLOWUPS 52, flats/dropped-lots-fairview): +1, Clackamas SCMU ported.
    # 18 -> 16 on 2026-11-12 (pod80x25@3, FOLLOWUPS 185): Oregon City MUC-2/MUD hold
    # the "or two stories" limb instead of 25 ft.
    # 16 -> 17 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU's 16 ft floor (washington-cities-cards).
    # 17 -> 18 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "min_building_height_ft": 18,
    #: FOLLOWUPS 186 (2026-11-12, flats/gresham-end-glass): Gresham 7.0420(I)(2)
    #: 5% clear glass on each non-street facade, read by the FLATS wall-openings
    #: check alone; quadfit has no facade or lot-line-distance column.
    # 22 -> 34 on 2026-11-12 (FOLLOWUPS 187): Gresham DEM/DCL/CN, Beaverton
    # commercial/MU, Oregon City South End, South Hillsboro, Gladstone C-2.
    # 34 -> 38 on 2026-11-30 (rel16 pack round 2): flats/cards-wash -- Beaverton RC-BC,
    # RC-OT, RC-MU, RC-DT, 25 percent (BDC 70.20.10 S5.b.I, S6).
    # 38 -> 39 (rel20 pack 2026-12-13): catalog-findings Gresham THR-SW end-wall glass.
    "facade_glass_other_pct": 39,
    # 2026-11-12 (rel8 assembly): flats/clackamas-roof (FOLLOWUPS 181(a)) ZDO 1005.03(F)(4)
    # in 13 unincorporated Clackamas zones; flats/roof-rereads (181(b)) Wilsonville V's
    # unread style book. Tualatin's roof_design_elements_min sits in defaults, not counted.
    "flat_roof_outdoor_use_max_stories": 13,
    "roof_style_book_unread": 1,
    # 2026-11-09 (FOLLOWUPS 112(b), multco-pockets): Multnomah unincorporated R5, R7, R10
    # and R20 restate PCC 33.266.120 and 33.110 at zone level (Title 33 governs the
    # Portland-administered pockets): stall, driveway, side-yard reach, corner street,
    # 33.910's front lot lines, the 40% front paving cap and the outdoor square -- +4 on
    # each of those keys. Their footprints.yaml row stays the county's (per jurisdiction).
    # 5 -> 6 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "front_lot_line_through": 6,
    # 4 -> 5 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "front_lot_line_corner": 5,
    # 4 -> 5 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    # 5 -> 7 on 2026-11-29 (rel15 pack, flats/crossref-6, FOLLOWUPS 105 round 6): Wood
    # Village LR 7.5 and LR 12, WVDC 210.350.B's 40% hard-surface cap on the front yard.
    "parking_front_yard_max_pct": 7,
    # New 2026-11-29 (rel15 pack, flats/crossref-6): the same cap on Wood Village LR 7.5
    # and LR 12's rear yard.
    "parking_rear_yard_max_pct": 2,
    # 3 -> 8 on 2026-11-05 (FOLLOWUPS 150): Troutdale LDR-2 and MDR and
    # Sandy R-1, R-2 and R-3 keep the court the stricter neighbour district's
    # yard off the lot lines (TDC 9.095 A, SDC 17.98.50 A); quadfit has no
    # neighbour fact.
    # 8 -> 20 on 2026-11-07 (rescreen-1110, FOLLOWUPS 146 merged): the
    # side-yard lane's new planted strips (Oregon City and Wood Village QP,
    # West Linn, Clackamas and Washington unincorporated). The side-yard
    # permission itself has no column here either.
    # 20 -> 23 on 2026-11-08 (FOLLOWUPS 105 round 3): Tigard RES-A, RES-B and
    # RES-C screen side and rear parking to S-3, a 5 ft strip (Table 18.420.2).
    # 23 -> 24 on 2026-11-08 (FOLLOWUPS 2(a), rel5 merge): Oregon City R-2 restates the strip
    # so Table 17.12.040 note 1 can widen it to 10 ft beside R-10/R-8/R-6.
    # 24 -> 28 on 2026-11-09 (FOLLOWUPS 105 round 4): Washington County R-9 NB,
    # R-24 NB, NMU and CCMU reach 413-4.10 and so 407-6.4's 5 ft strip.
    # 28 -> 36 on 2026-11-09 (FOLLOWUPS 171, flats/pdx-cm-buffer): Portland CR, CM1, CM2,
    # CM3, CE and CX keep 33.130.215.B.2.b's 10 ft L3 strip beside RF-RM4/RMP/IR, EX Table
    # 140-3's 5 ft, IR Table 150-2's 10 ft; quadfit has no neighbour fact.
    # 36 -> 40 on 2026-11-30 (rel16 pack round 2): flats/cards-wash -- Beaverton RC-BC,
    # RC-OT, RC-MU, RC-DT, 5 ft / 10 ft beside residential (BDC 70.20.05 S5.c, S9).
    # 40 -> 41 on 2026-12-04 (flats/new-cards): Portland CI2, Table 150-2's 5 ft L3
    # strip abutting an R zoned lot (homes allowed in CI2 since RICAP 11).
    # 41 -> 44 on 2026-12-09 (flats/washco-transit-431): Washington County TO:R24-40,
    # TO:R40-80 and TO:BUS, 407-6.4's 5 ft strip through 413-4.10.
    # 2026-12-09 +6: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): washco-transit-431 +3 and forest-grove +6 on 41 -> 50.
    # 50 -> 52 (rel20 pack 2026-12-13): parking-strips-36 Wood Village TC +1, fg-tct Forest Grove TCT +1.
    "parking_lot_line_buffer_ft": 52,
    # 16 -> 20 on 2026-11-09 (multco-pockets: Multnomah R5/R7/R10/R20 +4).
    # 20 -> 21 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "parking_side_yard_allowed": 21,
    # 16 -> 21 on 2026-11-09 (pagecheck-findings): Gresham DCC, DTM, DMU, DEM and DCL
    # restate the field so the townhouse variant cites 4.1152 S14(a)(i).
    # 21 -> 25 on 2026-11-09 (rel6: pagecheck-findings 16 -> 21 plus multco-pockets +4).
    # 25 -> 26 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "parking_side_yard_stated": 26,
    # FOLLOWUPS 150 (2026-11-08, 75837198): Troutdale's seven districts hold the
    # doubtful larger court buffer (20 ft, TDC 3.130.A, when the adjoining district
    # is unknown) as a question; quadfit has no neighbour fact.
    "parking_lot_line_buffer_doubt_ft": 7,
    # 2026-12-05 (flats/holds-reading, coverage wave 2): the strip stands where OAR
    # 660-046-0220(2)(e)(E) cannot reach -- Oregon City MUC-1, MUC-2, MUD, C and Clackamas
    # MR1, MR2, HDR, RCHDR, C3, CC, OC, RCC (coordinator call 2026-12-05-oar-strip-*). quadfit
    # has no strip waiver, so it screens these strips as binding already.
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 16 -> 18 (rel20 pack 2026-12-13): parking-strips-36 Wood Village TC +1, fg-tct Forest Grove TCT +1.
    "parking_lot_line_buffer_binds": 18,
    # 2026-11-30 (rulings-1130b, Steph's 232 answers): Troutdale LDR-1, LDR-2 and MDR hold
    # the single-house table's 20 ft front and rear (3.130.A via 8.120.B.1.a.ii) beside the
    # quadplex yards; FLATS' bridge re-screens a GREEN at them. quadfit screens the quadplex yards.
    "setback_front_doubt_ft": 3,
    "setback_rear_doubt_ft": 3,
    # 2026-11-30 (rulings-1130b, coordinator call): MDR's single-house frontage, 20 ft,
    # raises anything only inside the Town Center, where the quadplex table prints 16.
    "min_frontage_doubt_ft": 1,
    # 2026-11-30 (rulings-1130b): Tigard's rowhouse porch, 48 sq ft (TDC 18.280.040.I) in
    # RES-A to RES-E, MUC and MUR; the pod has none, RED in FLATS. quadfit has no porch column.
    # 7 -> 8 (rel20 pack 2026-12-13): catalog-findings West Linn MU porch.
    "front_porch_min_sqft": 8,
    # 2026-12-07 (cards-240-work, coordinator call 2026-12-07-wilsonville-old-town-porch-red):
    # Wilsonville OTR's 6 ft by 6 ft street porch; the pod has none, RED in FLATS.
    # 1 -> 2 (rel20 pack 2026-12-13): catalog-findings West Linn MU porch.
    "front_porch_min_depth_ft": 2,
    # 2026-12-07 (rulings-1207 batch 5, Steph 2026-12-07-canby-street-side-15-drive-elsewhere;
    # rel18 pack round 2): Canby's 15 ft street side where the drive uses the other street
    # (R-1.5, C-R by like, R-2). FLATS screens it again off the drawn drive
    # (street_side_drive_checked); quadfit has no drive-aware street-side column.
    "setback_street_side_no_drive_ft": 3,
    # 2026-11-30 (rulings-1130b): Wilsonville 4.182 front-yard averaging, a flag in FLATS only
    # (R, OTR, PDR1-PDR6, RN, V); the neighbours' front yards are not measured.
    "front_yard_averaging": 10,
    # 1 -> 6 on 2026-11-09 (pagecheck-findings): Gresham DCC, DTM, DMU, DEM and DCL
    # restate the field so the townhouse variant cites 4.1152 S14(a)(i).
    # 6 -> 8 on 2026-12-08 (flats/washco-mixed-use): Washington County NMU and CCMU,
    # the 411-4 buffer void of parking.
    # 8 -> 11 on 2026-12-09 (flats/washco-transit-431): Washington County TO:R24-40,
    # TO:R40-80 and TO:BUS, the 411-4 buffer void of parking.
    "parking_required_yard_prohibited": 11,
    #: FOLLOWUPS 68 (2026-11-01): Portland RM1-RM4 and RX owe 33.120.206's
    #: 90 ft on ONE street, on Map 120-2 only; this pipeline sums frontage.
    # 5 -> 6 on 2026-11-09 (rel6: ci1-quadfit x pdx-map-120): CI1 is `like: RM1`
    # and so carries RM1's 33.120.206 one-street frontage.
    # 6 -> 16 on 2026-11-10 (rel7 assembly): flats/corner-min-frontage (FOLLOWUPS 175): Durham SDR and the WashCo "on a public or private street" zones read one street.
    "min_frontage_one_street": 16,
    # 6 -> 8 on 2026-11-12 (pod80x25@3, FOLLOWUPS 185): Oregon City MUC-2/MUD.
    "min_building_height_stories": 8,
    "parking_area_max_frontage_pct": 6,
    # 17 -> 21 on 2026-11-10 (rel7 assembly): flats/pockets-parking: Steph's 20 ft aisle in the pockets' R5, R7, R10, R20 (was exempt).
    "parking_aisle_two_way_ft": 21,
    # 17 -> 21 on 2026-11-10 (rel7 assembly): flats/pockets-parking: Steph's 20 ft aisle in the pockets' R5, R7, R10, R20 (was exempt).
    "parking_aisle_one_way_ft": 21,
    # 10 -> 15 on 2026-11-09 (pagecheck-findings): Gresham DCC, DTM, DMU, DEM and DCL
    # restate the field so the townhouse variant cites 4.1152 S12(b).
    # 15 -> 16 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "driveway_approach_max_width_ft": 16,
    # 4 -> 9 on 2026-11-09 (pagecheck-findings): Gresham DCC, DTM, DMU, DEM and DCL
    # restate the field so the townhouse variant cites 4.1152 S14(a)(ii).
    # 9 -> 13 on 2026-11-09 (rel6: pagecheck-findings 4 -> 9 plus multco-pockets +4).
    # 13 -> 14 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "corner_access_street": 14,
    # 20 -> 27 on 2026-11-29 (rel14-a, FOLLOWUPS 232): Fairview R-6, R-7.5, R-10, R/SFLD, RM,
    # RM/TOZ and VSF take Table 19.30.030.A row 16 (impervious area coverage).
    "max_impervious_pct": 27,
    # 4 -> 6 on 2026-11-29 (flats rel14-b, FOLLOWUPS 232): Wilsonville RN and V print
    # plain "lot width", the 4.001 mean; quadfit measures the city at the building line.
    "min_average_lot_width_ft": 6,
    "setback_street_off_corridor_ft": 6,
    "setback_street_across_nonresidential_ft": 4,
    #: The outdoor square (FOLLOWUPS 7(b)): quadfit charges the open-space
    #: AMOUNT, never its shape; FLATS measures the square on the lot.
    # 10 -> 11 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "open_space_min_dimension_ft": 13,
    # 21 -> 22 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "driveway_min_width_one_way_ft": 22,
    # 21 -> 22 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "driveway_min_width_two_way_ft": 22,
    "driveway_one_lane_ft": 1,
    "min_ground_story_ft": 2,
    # 5 -> 4 on 2026-11-10 (rel7 assembly): flats/drift-wash (FOLLOWUPS 166): Ord. 2026-06 struck GMU's covered-parking rule.
    "parking_covered_required": 4,
    # 18 -> 19 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "parking_stall_depth_ft": 19,
    # 18 -> 19 on 2026-11-10 (rel7 assembly): flats/rf-farm-land (FOLLOWUPS 173): pocket RF takes Title 33's parking card.
    "parking_stall_width_ft": 19,
    "solar_shade_limit": 2,
    #: Road land to a distance from the street's centre line (FOLLOWUPS 67/77):
    #: per street lot line, measured by the FLATS bridge
    #: (flats/geom/dedication.py); quadfit has no street lines to charge it on.
    #: Counted where a ZONE states it (Washington County's twelve middle-housing
    #: districts); the cities state theirs once, in the layer defaults.
    #: 13 -> 23 on 2026-11-29 (flats/clack-dedicate-229, FOLLOWUPS 229): Clackamas
    #: County's VR57, VR45, VA (Sunnyside Village 63 ft), SCMU (Type D 82 ft) and
    #: RTL, CC, C3, OC, RCC, RCO (URBAN COMMERCIAL 60 ft) state a local width.
    #: 23 -> 27 on 2026-11-29 (rel15 pack, flats/mult-docs-232, FOLLOWUPS 232):
    #: unincorporated Multnomah MR4, LR5, LR7 and LR10 state the street-widening
    #: yard of MCC 39.4910(F) / 39.4782(E) at the DCM's maximum widths.
    # 27 -> 28 on 2026-12-11 (rel19 pack, counted at the merged re-port): Tigard TMU 76 ft (washington-cities-cards).
    "row_to_centerline_local_ft": 28,
    # 13 -> 14 on 2026-12-11 (rel19 pack, counted at the merged re-port): Tigard TMU 76 ft (washington-cities-cards).
    "row_to_centerline_neighborhood_route_ft": 14,
    "row_to_centerline_collector_ft": 12,
    "row_to_centerline_arterial_ft": 12,
    "row_to_centerline_neighborhood_collector_ft": 4,
    "row_to_centerline_major_collector_ft": 4,
    "row_to_centerline_minor_arterial_ft": 4,
    "row_to_centerline_major_arterial_ft": 4,
    "row_to_centerline_principal_arterial_ft": 4,
    "row_to_centerline_class_by": 4,
    "row_to_centerline_stated_as_width": 4,
    #: Yards by lot-line bearing (Clackamas ZDO 1005.02(L), FOLLOWUPS 61):
    #: quadfit's yards are front/side/rear; FLATS assigns them per compass edge.
    #: 9 -> 12 (cards-mult, 2026-11-30): Multnomah County LR5, LR7 and LR10
    #: hold MCC 39.4801's shade point setback as a north yard.
    "setback_north_ft": 12,
    "setback_east_west_ft": 9,
    "setback_north_street_credit_ft": 9,
    #: Steph's rulings of 2026-10-14: the review a fourplex goes through
    #: (FLATS flags it; quadfit's needs_verification is its nearest cap) and
    #: the parking cap read on every street frontage, measured on FLATS's
    #: drawn plan. 28 -> 37 the same day: Clackamas HDR and the eight 1102
    #: blocks (SHD, RCHDR, RTL, CC, C3, OC, RCC, RCO) admitted by the same rule.
    #: 2026-11-08 (FOLLOWUPS 52, flats/dropped-lots-fairview): +1, Clackamas SCMU ported.
    #: 2026-11-29 (flats/mult-docs-232, FOLLOWUPS 232): +1, MR4 through MCC 39.4960's design review.
    # 2026-12-09 +6: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 49 -> 57 (+2 +6).
    # 57 -> 59 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT +1, wv-tc-80 Wood Village TC +1.
    "review_discretion": 59,
    "type_i_max_buildable_sqft": 11,
    "type_i_density_escape_du_per_acre": 8,
    "type_i_standard_plat_required": 8,
    # 2026-12-27 (FOLLOWUPS 562) 4 -> 6: Forest Grove states it, Canby and Tigard state it does not.
    "parking_area_frontage_any_street": 6,
    #: 2026-11-09 (FOLLOWUPS 52 extra 2, flats/dropped-lots-fairview): new, Fairview TCC
    #: states its own side-parking answer (FMC 19.65.100(A)(2), behind or beside the building).
    "parking_side_prohibited": 1,
    #: FOLLOWUPS 84 (2026-10-15): Beaverton 60.05.15.6.C's 35 percent is the
    #: driveway inside the ten-foot street strip, not a parking cap -- twelve
    #: blocks move off `parking_area_max_frontage_pct` (17 -> 5).
    "driveway_max_frontage_pct": 12,
    #: Steph 2026-10-21 (FOLLOWUPS 104/108): every taxlot is a legal lot of
    #: record, so a Gresham lot missing the size, frontage or width/depth row
    #: may still take one building (4.0431.C, Table 4.0130 note 2). FLATS
    #: lifts those rows per form; quadfit has no per-form lift.
    #: 10 -> 94 on 2026-11-07 (FOLLOWUPS 108, legal-lots merged into
    #: rescreen-1110): the lot-of-record reliefs of every other layer, with
    #: the floors some print and the conditions (creation date, adjoining
    #: ownership) others ask.
    # 94 -> 95 and 43 -> 44 on 2026-11-08 (FOLLOWUPS 155): Portland CI1 on its
    # RICAP 11 block takes RM1's lot-of-record relief and condition.
    # 95 -> 103 and 44 -> 52 on 2026-12-04 (rel17 round 2): 33.110.202 Table 110-3's
    # 36 ft width lifted by C.1/C.3/C.4.b on R20/R10/R7/R5, Portland (oldcards-pdx)
    # and the county pockets' copy (oldcards-mult).
    # 103 -> 104, 14 -> 15 and 52 -> 53 on 2026-12-05 (rel17 coverage pack): Estacada R-2
    # takes R-3's 16.84.040 lot-of-record relief, 5,000 sq ft floor and per-dwelling
    # condition (flats/glad-sight-240), mirrored once the row was re-ported.
    # 2026-12-09 +6: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 104 -> 112 (+2 +6).
    # 2026-12-30 (FOLLOWUPS 612) -6: Milwaukie Ord. 2267 took middle housing out of 19.501.1.
    "lot_of_record_relief": 106,
    "lot_of_record_floor_sqft": 15,
    # 2026-12-09 +5: Forest Grove encoded (forest-grove-encode).
    # 2026-12-11 (rel19 pack): molalla +2 and forest-grove +1 on 53 -> 60 (+2 +5).
    "lot_of_record_condition": 60,
    #: 2026-11-09 (FOLLOWUPS 167 item 3): Portland RX's relief reaches Table
    #: 120-3's 10 ft only, not 33.120.206's 90 ft variant; quadfit has no
    #: relief to narrow.
    "lot_of_record_relief_base_only": 1,
    #: New on 2026-11-10 (rel7 assembly), standards quadfit has no column for:
    #: flats/corner-min-frontage (FOLLOWUPS 175) -- which street line a minimum
    #: frontage is read on (front, radius_end); flats/hillsboro-side-max
    #: (FOLLOWUPS 170) -- Hillsboro SCR-MD, SCR-HD, SCR-DNC side maximum;
    #: flats/pockets-parking -- the pockets' alley back-out (R5-R20).
    "min_frontage_line": 29,
    #: flats/oldcards-hbt (2026-12-04) -- Hillsboro SCC-SC residential side max 5 ft.
    "setback_side_max_ft": 4,
    "parking_alley_backout_ft": 4,
    #: 2026-11-08 (FOLLOWUPS 77, tigard-road-land merged into rescreen-1110):
    #: Washington County's R and TO zones and Milwaukie measure the minimum lot
    #: area before the road strip; quadfit takes no strip off the lot area.
    "min_lot_sqft_before_dedication": 11,
    #: FOLLOWUPS 109 (2026-10-21): the building's share of the street
    #: frontage, measured on FLATS's drawn plan (flats/fit/frontage.py
    #: building_runs). Beaverton's twelve 60.05 blocks and four Downtown
    #: blocks, Washington County NMU and CCMU; quadfit draws no building.
    # fg4-fixes 2026-11-10: Clackamas ZDO 1005.02(E)'s share joins PMD, MR1, MR2,
    # VA, HDR and the eight zones that take HDR's standards: +13 on the three keys.
    # cards-240-work 2026-12-07: Milwaukie DMU (19.508.4, 90 / floor 50), Cornelius
    # GMU (Ord. 2026-06, 50 / floor 0) and CMU (18.60.060, 100 / floor 0): +3 on both.
    # Tigard MUC's Bridgeport share is only_when the plan district and is not counted.
    # 46 -> 47 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU (washington-cities-cards).
    # 47 -> 48 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "building_frontage_min_pct": 48,
    # 8 -> 9 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU (washington-cities-cards).
    "building_frontage_min_pct_least": 9,
    # bvt-street-type 2026-11-29: Beaverton Downtown's S1 share row by row,
    # by the street type traced off Figure 70.15.15.1 (four blocks).
    "building_frontage_min_pct_by_street_type": 4,
    "building_frontage_other_pct": 19,
    "building_frontage_through_one": 2,
    "building_frontage_less_drive": 27,
    "building_frontage_plaza_pct": 12,
    #: Design districts chunk 3 (FOLLOWUPS 109, run 85): Gresham's design
    #: districts join the frontage share, which is measured on the unit lot or
    #: the whole site as the code bases it (Steph 2026-10-21); the pitched roof
    #: Sandy and others require (a flat-roofed pod is RED); and the outdoor
    #: square's newly read districts. Quadfit draws no building and no roof.
    # +13, fg4-fixes 2026-11-10 (1005.02(E))
    # 41 -> 42 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU (washington-cities-cards).
    "building_frontage_basis": 42,
    # rel7 add-ons 2026-11-10 (flats/roof-ban): Wood Village LR/MR 5:12, Hillsboro SCR 4/12 -- 11 -> 17;
    # new flat_roof_cornice_min_in (Tigard 18.280.040.J) in 7 zones. Quadfit draws no roof.
    "min_roof_pitch_in_12": 17,
    # 7 -> 21 on 2026-12-11 (rel19 pack, counted at the merged re-port): Beaverton's fourteen 60.05.15 parapet zones (washington-cities-cards).
    "flat_roof_cornice_min_in": 21,
    # rel7 add-ons 2026-11-10 (flats/pdx-9ft): the 9 ft drive lane (33.266.120.D.2) in Portland
    # and the four county pocket zones R5, R7, R10, R20. Quadfit keeps the 12 ft reading.
    "driveway_lane_narrow_ft": 4,
    #: Steph 2026-10-22: a Gresham corner lot owes the share on its main
    #: street only (GDC 3.0100 Primary Street), measured per street class.
    #: 2026-12-05 (rel17 second pack, holds-traces): Beaverton's 11 corridor and
    #: centre zones (CM-HDR, NS, CS, CC, GC, RC-E, TC-MU, TC-HDR, SC-MU, SC-HDR, SC-S)
    #: owe the frontage share on the transit-then-class street; quadfit has no column.
    # 13 -> 26 on 2026-12-10 (flats/clack-transit-trace): Clackamas ZDO 1005.02(E)(3)'s
    # one frontage (major transit street, then class, then longest) in PMD, MR1, MR2, VA,
    # HDR and by like SHD, RCHDR, RTL, CC, C3, OC, RCC, RCO.
    "building_frontage_corner": 26,
    #: FOLLOWUPS 109 chunk 4 (2026-10-28): King City's five townhouse districts (R-9,
    #: R-12, R-15, R-24, AT) carry 16.84.050's per-lot outdoor area (no dimension under
    #: 10 ft), and with it 16.132's stalls and aisles, 16.136.030 A's 30 ft access strip,
    #: 16.84.040's garage and maximum-front rows, note 3's 24 ft average width and the
    #: coverage of buildings and paving -- counted on the keys above.
    # 5 -> 7 on 2026-12-08 (flats/washco-mixed-use): Washington County NMU and CCMU,
    # 307-7.2 E's 250 sq ft outdoor area, no dimension under 10 ft.
    # 7 -> 8 on 2026-12-09 (flats/washco-reread): Washington County R-24 NB,
    # 306-7.2 E's outdoor area by 390-11.6.
    "private_open_space_min_dimension_ft": 8,
    #: FOLLOWUPS 109 chunk 5 (2026-10-29): Estacada D and Canby C-1 measured at last
    #: (ported from a variant). Canby's Downtown Overlay brings the floor-area minimum
    #: and the share counted at the minimum setback; with Estacada's Downtown rows they
    #: add landscaping, maximum fronts, impervious, frontage shares, review tiers,
    #: a parking frontage cap and a height floor -- counted on the keys above.
    #: 14 -> 16 on 2026-12-04 (clack-gaps-1204, rel17 round 3): Milwaukie R-MD and R-HD,
    #: the 19.505.3.D.5 band stored as an offset from the required front setback.
    # +13, fg4-fixes 2026-11-10 (1005.02(E))
    # 16 -> 17 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU's zero-line band (washington-cities-cards).
    "building_frontage_band_ft": 17,
    # 1 -> 2 on 2026-11-08 (FOLLOWUPS 147, 8adfedd5): Hillsboro MU-VTC's minimum
    # FAR, 0.5 inside the traced Center Cores and 0.4 outside (Table 12.24.360-1).
    # 2 -> 9 on 2026-11-19 (rel11 assembly): flats/commercial-fixes (FOLLOWUPS 203) --
    # Beaverton RC-E, TC-MU, TC-HDR, SC-MU, SC-HDR, SC-S (BDC Table 20.20.15 row B.1)
    # and Hillsboro SCR-V (Table 12.24.460-1).
    # 9 -> 10 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "min_far": 10,
    #: New on 2026-11-19 (rel11 assembly): flats/commercial-fixes (FOLLOWUPS 203) --
    #: Estacada D, EMC 16.26.020(D)(4): the fourplex use is conditioned on 16 du/acre.
    #: FLATS holds it as a closer look (DENSITY-USE); this pipeline has no column.
    # 1 -> 2 (rel20 pack 2026-12-13): fg-tct Forest Grove TCT.
    "min_density_conditions_use": 2,
    #: New on 2026-11-19 (rel11 assembly): flats/overlay-fixes-a (FOLLOWUPS 204) --
    #: Portland's scenic corridor setback (PCC 33.480.040.B.2.a, Table 480-1), taken
    #: per street lot line on a mapped scenic drive. FLATS cuts its own envelope;
    #: this pipeline's s5 has one front setback and no per-line column.
    "setback_scenic_corridor_ft": 1,
    #: fg4-fixes 2026-11-10: Beaverton RMA, RMB, RMC and CM-RM let a plex's court
    #: stand in front behind the 10 ft yard within S11's half (60.05.60.2).
    #: Quadfit draws no court against the building.
    "parking_front_share_allowed": 4,
    #: 0 -> 5 on 2026-11-28 (rel13): flats/corner-court-223 (FOLLOWUPS 223): the
    #: Multnomah Title 33 pocket zones R5, R7, R10, R20 and RF keep the court behind
    #: every street's building line (33.266.120.C.1.a(1)); FLATS draws it, quadfit
    #: draws no court against a building line (Portland holds it at city level).
    #: 5 -> 8 on 2026-12-05 (flats/read-223-220, FOLLOWUPS 223; rel17 coverage pack): Cornelius
    #: CMU and GMU (18.60.050(B), Ord. 2026-06 055(B)) and Fairview TCC (19.65.100(A)(2)) keep
    #: the court behind every street's building line; Sherwood is not in the mirror's pairs.
    #: 8 -> 9 on 2026-12-08 (rel18 round 3, lane estacada-30): Estacada NCR keeps parking
    #: behind the Eagle Creek Rd building line (rulings.yaml
    #: 2026-12-07-estacada-ncr-eagle-creek-parking-strict).
    "parking_behind_building_lines": 9,
    #: New on 2026-11-30: flats/cards-clack-2 -- Oregon City MUC-2's maximum
    #: corner side yard, 20 ft (OCMC 17.29.060.G.3). FLATS measures the drawn
    #: building's nearest point to the side street; quadfit has no maximum
    #: street-side column.
    #: flats/oldcards-hbt (2026-12-04) -- Hillsboro SCR-LD 5 ft along a street.
    # 2 -> 3 on 2026-12-11 (rel19 pack, counted at the merged re-port): Cornelius CMU's 10 ft street-side maximum (washington-cities-cards).
    "setback_street_side_max_ft": 3,
    #: New on 2026-11-30 (rel16 pack round 2; the lanes did not re-count this
    #: test). FLATS-only standards with no quadfit column:
    #: flats/cards-wash -- King City KTTC, KTBB, KTC, KTRC walkway beside the drive,
    #: 5 ft (16.114.120 H.1-H.3).
    #: 2026-12-04 (oldcards-pdx, rel17 round 2): Portland EX, 6 ft path from the
    #: main entrances to parking (33.140.240.B). 4 -> 5.
    "driveway_walkway_ft": 5,
    #: flats/cards-wash -- Washington County TO:R24-40, TO:R40-80, TO:BUS, parking 5 ft
    #: off the building (CDC 431-6.1 B(2)).
    #: 3 -> 17 on 2026-12-08 (rel18 round 4, lane reread-gaps): Clackamas ZDO
    #: 1005.02(D)(5)(e), a 7 ft walkway bordering the stalls, in the 14 zones Table 1001-1
    #: sends to Section 1005 (PMD, MR1, MR2, VA, HDR, SHD, RCHDR, SCMU, RTL, CC, C3, OC,
    #: RCC, RCO).
    "parking_building_buffer_ft": 17,
    #: New on 2026-12-08 (rel18 round 4, lane reread-gaps): Estacada NCR keeps the court
    #: behind the building line of Eagle Creek Rd only (Steph 2026-12-08); quadfit has
    #: no column naming the street.
    "parking_behind_building_lines_street": 1,
    #: flats/cards-wash (coordinator call 2026-11-30-beaverton-downtown-unmeasured-yellow)
    #: -- Beaverton RC-BC, RC-OT, RC-MU, RC-DT row-end parking islands (BDC 70.20.05 S10).
    "parking_row_end_island_ft": 4,
    #: flats/cards-wash (coordinator call 2026-11-30-north-bethany-springville-53ft) --
    #: Washington County R-6 NB, R-9 NB, R-15 NB, R-24 NB, NW Springville Road 53 ft.
    # 4 -> 5 on 2026-12-11 (rel19 pack, counted at the merged re-port): Tigard TMU, 72nd Avenue 104 ft (washington-cities-cards).
    "row_to_centerline_named_ft": 5,
    #: flats/dedicate-sandy-glad -- Gladstone C1, C2, C3 dedication by street width
    #: (GMC 17.50.040, TSP Table 16 "Commercial Zones" rows).
    "row_to_centerline_every_street_width_ft": 3,
    #: New on 2026-12-09 (lane forest-grove-streets): Forest Grove CC reads a local
    #: street at Table 8-7's Local Industrial row (66 ft), FGDC 17.8.610.
    "row_to_centerline_every_street_width_by_class": 1,
    # New fields (rel20 pack 2026-12-13): catalog-findings' flat-roof parapet (WashCo TO
    # zones, Villebois V) and parallel-court-92 / parallel-read-92's parallel stall rows.
    # quadfit has no column for any of them; FLATS alone reads them.
    "flat_roof_parapet_required": 4,
    "parking_parallel_aisle_two_way_ft": 21,
    "parking_parallel_stall_length_ft": 22,
    "parking_parallel_stall_width_ft": 22,
    # New on 2026-12-17 (lane court-setback, rel20 move-read 1S2E17BD08000): the parking
    # setback stated of the front lot line only (PCC 33.266.120.C.2, Canby 16.41.050), read
    # by the FLATS bridge's drawn-court hold (quadfit.court_setback_lines). quadfit has no
    # column for it.
    "parking_street_setback_front_only": 6,
}


def test_a_standard_with_no_column_is_a_standard_nobody_applies() -> None:
    """The step-back's siblings, counted.

    A number the corpus holds and rules.yaml cannot express is not a
    disagreement between the files -- it agrees perfectly, on nothing. It took
    building `StepBack` to see that this was a CATEGORY rather than one odd
    rule, and the honest thing is to say how big it is rather than close it
    quietly by hard-coding.

    Anything routed into the pipeline some other way is excluded by
    `ROUTED_ELSEWHERE`: the per-city parking and open-space figures live in
    `footprints.yaml` and `common.py`, not here, and are not missing.
    """
    audit = _audit()
    found = {k: len(v) for k, v in audit.unexpressible_standards().items()}
    assert found == UNEXPRESSIBLE, (
        "the set of standards this pipeline cannot express moved: "
        f"{ {k: (UNEXPRESSIBLE.get(k), found.get(k)) for k in set(found) ^ set(UNEXPRESSIBLE) | {k for k in found if found[k] != UNEXPRESSIBLE.get(k)}} }"
    )


#: The three entries on UNEXPRESSIBLE whose reason is the pod's own arithmetic
#: rather than the state of the corpus, and the value each has to keep for that
#: reason to hold. See the ledger note above.
INERT_BY_ARITHMETIC: dict[str, float | None] = {
    #: A cap of four on a four-unit building is met exactly, not breached.
    "max_units": 4,
    #: A floor of two units is cleared by four on any lot, at any trigger size.
    "min_units_at_trigger": 2,
    #: Distance between buildings, and the pod is one building. None because the
    #: reason is the COUNT of buildings, not the figure: it held at Fairview's
    #: and Happy Valley's ten, and holds at the twenty Clackamas VA states
    #: (ported 2026-09-23). Asserting ten here broke on a number that was
    #: never the argument.
    "min_building_separation_ft": None,
}


def test_the_inert_standards_are_inert_because_of_their_values() -> None:
    """Three of the twelve can never bite, and this is why rather than that.

    The ledger note above says these are safe whatever the corpus does next,
    which is a claim about the NUMBERS: four units meet a cap of four and clear
    a floor of two, and one building has nothing to be separated from. Written
    only as prose, that claim survives a re-reading that changes the number
    underneath it -- Gladstone amending its cap to three, or a city raising a
    density floor to five, would leave the sentence standing and the reasoning
    false.

    So the values are asserted. If one moves, this goes red and the standard
    has to be argued again rather than inherited.
    """
    from flats.encode.port_quadfit import layer_id_for

    audit = _audit()
    unexpressible = audit.unexpressible_standards()
    _top, corpus = audit._load()

    for field, expected in INERT_BY_ARITHMETIC.items():
        zones = unexpressible.get(field, [])
        assert zones, f"{field} left the ledger; its note has to go with it"
        for key in zones:
            juris, _, zone = key.partition("/")
            layer = corpus[layer_id_for(juris)]
            # Through the audit's own resolution, not the zone's raw values:
            # Fairview's R/SFLD states almost nothing of its own and adopts
            # R-6's block, which is the encoding rather than a gap in it.
            effective = audit._effective(layer, layer.zones[zone])
            value = effective.get(field) or layer.defaults.get(field)
            assert value is not None and (
                expected is None or float(value.value) == expected
            ), (
                f"{key}.{field} reads {value and value.value}, not {expected} "
                f"-- the reason it is inert no longer holds"
            )


#: Standards the corpus states in more than one column of LOT AREA where
#: rules.yaml still carries a single number. Each one needs a reason, and each
#: of these has the same reason: the column that would differ cannot be reached.
#:
#: Wilsonville's rear yard is 15 ft on a small lot for a ONE-STOREY building
#: and 20 ft for two or more; over 10,000 sq ft it is 20 either way. The pod is
#: two storeys at 26 ft, so it owes 20 ft in every column and the band would
#: only restate it. Milwaukie's rear yard drops to 15 ft in the 1,500-2,999
#: sq ft column, and R-MD's own minimum lot is 3,000 unless the plat is unit
#: lots -- which is not how this pod is built -- so no lot the screen looks at
#: is ever in that column.
#:
#: R-MD's STREET FRONTAGE sat here from 2026-09-10 to the evening of
#: 2026-09-11 and is now a band, not a FLAT row. Table 19.301.4 row B.3.b
#: prints 35 / 30 / 35 / 35 across the four columns, so the only column that
#: differs is a RELAXATION: 30 ft where the rest of the table asks 35 -- and
#: while rules.yaml held nothing for it at all the argument was that a flat
#: 35 would be the stricter, safe reading. When the row was filled the band
#: was cheaper than the argument: `min_frontage_ft: 30` with a step to 35 at
#: 5,000 sq ft says exactly what the table says, `banded()` answers per lot,
#: and s7's frontage gate learned to ask it (it had been reading the scalar).
#: The 1,500-2,999 column is unreachable anyway, R-MD's minimum lot being
#: 3,000, so the band and a flat 35 grade the same lots; the band is here
#: because it is the table and needs no prose to defend it.
#:
#: R-MD's LOT DEPTH joined 2026-09-11, the day `min_lot_depth_ft` entered
#: MIRRORED and this check could see it. Table 19.301.4 row B.2 prints 70 ft
#: in the 1,500-2,999 column and 80 in the other three; rules.yaml holds 80.
#: Same reason as the rear yard two rows up: the zone's own minimum lot is
#: 3,000, so no lot that reaches the depth gate is in the column that differs,
#: and where the band would matter the flat figure is the stricter one.
#:
#: R-MD's LOT WIDTH is the counter-example, and it is deliberately NOT here:
#: 30 / 50 / 60 across the three reachable columns, where the higher columns
#: are STRICTER than the lowest. Held flat at 30 it would pass a 7,000 sq ft
#: lot the city asks 60 of, so it is carried as a band and reads `banded`.
#:
#: Wilsonville's STREET SIDE joined 2026-09-16, the day the corpus learned to
#: hold WDC 4.113(.02)A.2: on a corner lot over 10,000 sq ft and under 100 ft
#: wide the street-side yard is 20 percent of the lot width, never under ten.
#: That is a share of the lot's own width, which `lot_size_bands` cannot
#: carry -- it holds one number per column -- and it does not need to. s5
#: charges every street edge of a corner lot the LARGER of the front and the
#: street-side setback, and the over-10,000 front is 20 (`lot_size_bands`
#: setback_front_ft [[10000, 20]] on every one of these zones): 20 percent of
#: any width under 100 is under 20, so the flat 10 and the share grade every
#: lot in the band the same, and no county verdict moves. The eight rows
#: below say exactly that. If the front band ever drops under 20, or s5
#: stops taking the max, this reason is gone with it and the rows come out.
#:
#: The seven came out 2026-11-29 (flats rel14-b, FOLLOWUPS 232): WDC
#: 4.169(.01) puts the FRONT setback on both streets of a corner lot, so the
#: street side is now the front figure in both files, 15 and [[10000, 20]],
#: held as a band like the front itself.
#:
#: The seven came back 2026-12-09 (Steph, ruling
#: 2026-12-09-wilsonville-corner-side-yard, "Use the gentler side yard"): the
#: corner lot takes the 4.113(.02) corner side yard, 10 ft or the share, and
#: the reason above holds again.
FLAT_BUT_BANDED: frozenset[str] = frozenset({
    "milwaukie/R-MD.min_lot_depth_ft",
    "milwaukie/R-MD.setback_rear_ft",
    "wilsonville/PDR1.setback_rear_ft",
    "wilsonville/PDR2.setback_rear_ft",
    "wilsonville/PDR3.setback_rear_ft",
    "wilsonville/PDR4.setback_rear_ft",
    "wilsonville/PDR5.setback_rear_ft",
    "wilsonville/PDR6.setback_rear_ft",
    "wilsonville/R.setback_rear_ft",
    "wilsonville/PDR1.setback_street_side_ft",
    "wilsonville/PDR2.setback_street_side_ft",
    "wilsonville/PDR3.setback_street_side_ft",
    "wilsonville/PDR4.setback_street_side_ft",
    "wilsonville/PDR5.setback_street_side_ft",
    "wilsonville/PDR6.setback_street_side_ft",
    "wilsonville/R.setback_street_side_ft",
    # 2026-12-13 (fg-tct, rel20 pack): TCT's 16.22 minimum density binds only lots of
    # half an acre or more (Table 3-11 footnote [7]); shipped flat it holds smaller lots
    # to it too, which only fails more lots in quadfit, never passes one FLATS fails.
    "forest_grove/TCT.min_density_du_per_acre",
})


def test_a_table_with_two_columns_of_lot_area_is_held_as_two_columns() -> None:
    """The blind spot in the check above, and the largest one found so far.

    `scan()` accepts a shipped number when it matches ANY limb of the corpus
    value. A standard written as several columns of lot area therefore agrees
    with itself whichever column you ship, and Wilsonville shipped the small-lot
    single-storey column for every residential zone it has -- with the correct
    reading spelled out in its own `notes:` line, because rules.yaml had no way
    to hold a number that depends on the size of the lot.

    `lot_size_bands` is that way. This test says every banded standard in the
    corpus is either held as a band or listed above with a reason.
    """
    audit = _audit()
    flat = {
        row.split(" ")[1] for row in audit.banded_standards() if row.startswith("FLAT ")
    }
    assert flat == FLAT_BUT_BANDED, (
        "a banded standard is being screened as one number: "
        f"new {sorted(flat - FLAT_BUT_BANDED)}, closed {sorted(FLAT_BUT_BANDED - flat)}"
    )


def test_a_band_that_tightens_with_lot_size_is_carried_as_a_band() -> None:
    """The one banded standard where FLAT would be the wrong answer, pinned.

    Milwaukie R-MD's lot width climbs with the lot: 30 ft under 5,000 sq ft,
    50 to 7,000, 60 above. Every other FLAT row in this file is safe because
    the column that differs is a relaxation nothing reaches; this one is the
    other way round, and a flat 30 would wave through a 9,000 sq ft lot that
    is 40 ft wide against a code asking 60. So it is held as a band, the
    audit reads it as `banded`, and the band answers per lot.
    """
    from common import load_rules

    audit = _audit()
    rows = {r.split(" ")[1]: r.split(" ")[0] for r in audit.banded_standards()}
    assert rows.get("milwaukie/R-MD.min_lot_width_ft") == "banded", rows

    r = load_rules().jurisdictions["milwaukie"].rule_for("R-MD")
    assert [r.banded("min_lot_width_ft", a) for a in (3_000, 4_999, 5_000, 6_999, 7_000, 9_000)] == [
        30, 30, 50, 50, 60, 60,
    ]
    # And with no area in hand the scalar is the smallest reachable column,
    # so a caller that has not learned the band is lenient, never strict on a
    # lot it cannot place.
    assert r.banded("min_lot_width_ft", None) == 30


def test_wilsonvilles_corner_side_yard_share_never_exceeds_the_front_s5_charges() -> None:
    """The reason the eight street-side FLAT rows are safe, pinned as a
    mechanism rather than as a list.

    WDC 4.113(.02)A.2 asks 20 percent of the lot width on a corner lot over
    10,000 sq ft and under 100 ft wide -- at most 20 ft, just under. The
    corpus holds that as a share (see `flats/tests/test_lot_width_share.py`);
    rules.yaml holds the ten-foot floor. That is enough because s5 charges
    every street edge of a corner lot (tier B) the LARGER of the front and
    the street-side setback, and the over-10,000 front is 20 in each of these
    zones. So the share is inside what the envelope already cuts, on every
    lot the band reaches, and the two encodings grade the same lots. The
    assertion below is the premise; if it fails, the FLAT rows above are no
    longer safe and the share has to be carried here too.
    """
    from common import load_rules
    from s5_envelope import lot_setbacks

    wilsonville = load_rules().jurisdictions["wilsonville"]
    zones = [
        row.split("/")[1].split(".")[0]
        for row in FLAT_BUT_BANDED
        if row.startswith("wilsonville/") and row.endswith(".setback_street_side_ft")
    ]
    # 8 -> 7 on 2026-11-01: OTR takes the Old Town Design Book yards, one
    # figure for every lot (4.138(.04)A), so it is no longer banded.
    assert len(zones) == 7, zones
    for zone in zones:
        r = wilsonville.rule_for(zone)
        # The widest lot in the band is just under 100 ft; 20 percent of it
        # is just under 20 ft.
        share_at_most = 0.2 * 100
        for area in (10_001, 12_000, 20_000):
            corner = lot_setbacks(r, area, "B")
            assert corner["F"] >= share_at_most, (zone, area, corner)
        assert r.setback_street_side_ft == 10, zone


#: Zones where the corpus states a number, rules.yaml has a column for it, and
#: the row is blank. Found 2026-09-11 by the check built to pin one deliberate
#: blank -- Tualatin RML's lot width -- which turned up thirty-seven more that
#: nobody had deliberately anything. Thirty-eight on the morning of
#: 2026-09-11; ONE by that evening, and the thirty-seven went three ways:
#:
#: FILLED, 33. Street frontage in Gresham (10), Happy Valley (8) and
#: Milwaukie (2, R-MD as a band -- 30 ft under 5,000 sq ft, 35 from there);
#: the nine Clackamas County minimum lots; Happy Valley MURS and Tualatin
#: RML minimum lots; Milwaukie R-HD and Tualatin RL street-side setbacks.
#: Each is one number from the corpus, cited beside its row in rules.yaml.
#: The Clackamas nine had been blank on a written reading that ZDO 845 waives
#: the minimum for a middle-housing land division; the county's text says
#: "the subject lot shall be a minimum of ... 7,000 square feet for a
#: quadplex", the waiver is 1012.02(H)'s and reaches the child lots a
#: division creates, and 845.01(2)'s own exemption list skips 845.01. Every
#: fill moves verdicts in the strict direction or not at all; the run ledger
#: in memory has the counts.
#:
#: NEVER BLANK, 3. Gresham HDR-PV's street frontage and SC/SC-RJ's minimum
#: density have an EXEMPT base and numbers only on `when:` variants (corner
#: lot, unit lot). The corpus states no number for the general case, which is
#: the row rules.yaml holds; `unfilled_standards()` now asks about the base.
#:
#: WRONG IN THE CORPUS, 1. Gresham TLDR's 8,000 sq ft minimum lot quoted
#: 4.0137 -- the Large Lot Subdivision Option FOR LDR-5 AND LDR-7, a
#: subdivision type in two other districts. Table 4.0130's TLDR column prints
#: None in both rows that could hold a minimum, and gresham.yaml's own CMF
#: prose already said "TLDR has no minimum lot size". The cell is exempt now.
#: A ledger built to find blanks in rules.yaml found a wrong number in the
#: corpus, because it asked WHY the blank was there.
#:
#: LEFT BLANK ON PURPOSE, 1. Tualatin RML's lot width: TDC 41.220 heads the
#: row "Minimum AVERAGE lot width" and 31.060 defines it as front lot line
#: plus rear lot line over two -- a seventh form `lotdims.py` does not take,
#: on two lines `center_parallel` does not draw. RML has no mapped lots. Left
#: unmeasured rather than measured wrong; rules.yaml says so beside the row.
UNFILLED: frozenset[str] = frozenset({
    "tualatin/RML.min_lot_width_ft",
})


def test_a_blank_row_under_an_existing_column_is_written_down() -> None:
    """The gap between `scan` and `unexpressible_standards`, closed.

    `scan` compares numbers both files state. `unexpressible_standards` asks
    whether rules.yaml has a column at all. A column that exists corpus-wide
    and is blank in one zone is invisible to both, and that is the shape of a
    deliberate omission and a forgotten one alike. Milwaukie's frontage lived
    in that gap as a paragraph of prose; this is the list instead.

    Every width-stating zone the corpus holds is filled but one, and the one
    is here with its reason. A zone that stops being blank leaves the list and
    this goes red until the entry is removed, which is the moment to say what
    moved. A zone that joins goes red the same way.
    """
    audit = _audit()
    found = {row.split(" ")[0] for row in audit.unfilled_standards()}
    assert found == UNFILLED, (
        f"new {sorted(found - UNFILLED)}, filled {sorted(UNFILLED - found)}"
    )

    # The one deliberate blank, and the reason it is deliberate has to be on
    # the row in rules.yaml, not only here.
    rml = _zone("tualatin", "RML")
    assert "min_lot_width_ft" not in rml
    src = io.open(_audit().RULES, encoding="utf-8").read()
    assert "AVERAGE lot width" in src and "seventh form" in src

    # And every OTHER width-stating zone both files hold is filled: the width
    # column did not arrive with holes in it.
    blank_widths = {k for k in found if k.endswith(".min_lot_width_ft")}
    assert blank_widths == {"tualatin/RML.min_lot_width_ft"}, blank_widths


def test_a_number_the_corpus_states_only_for_a_special_case_is_not_a_blank() -> None:
    """Gresham HDR-PV's street frontage is exempt at the base and 20 on a
    corner lot; SC's minimum density is exempt at the base and 18 on a unit
    lot. Neither states a number for the ordinary lot, which is the row
    rules.yaml holds, so neither is a blank -- and on 2026-09-11 all three
    were listed as one, which would have had somebody fill the general case
    from a special one. The ledger asks about the base."""
    audit = _audit()
    found = {row.split(" ")[0] for row in audit.unfilled_standards()}
    for key in ("gresham/HDR-PV.min_frontage_ft", "gresham/SC.min_density_du_per_acre",
                "gresham/SC-RJ.min_density_du_per_acre"):
        assert key not in found, key

    # The exemption really is at the base, not a missing row.
    from flats.rules.loader import load_rules as load_corpus

    layer = load_corpus()["or/multnomah/gresham"]
    frontage = layer.zones["HDR-PV"].values["min_frontage_ft"]
    assert frontage.value is None and getattr(frontage, "exempt", False)
    assert any(v.value == 20 for v in frontage.variants)


def test_the_frontage_band_answers_per_lot() -> None:
    """Milwaukie R-MD's standard-lot frontage is 35 / 30 / 35 / 35 across the
    table's four lot-area columns -- not monotonic, so the middle band cannot
    be inferred from either neighbour. The scalar is the smallest reachable
    column and the band carries the step at 5,000."""
    from common import load_rules

    rows = {r.split(" ")[1]: r.split(" ")[0] for r in _audit().banded_standards()}
    assert rows.get("milwaukie/R-MD.min_frontage_ft") == "banded", rows
    r = load_rules().jurisdictions["milwaukie"].rule_for("R-MD")
    assert [r.banded("min_frontage_ft", a) for a in (3_000, 4_999, 5_000, 9_000)] == [30, 30, 35, 35]
    assert r.banded("min_frontage_ft", None) == 30


def test_the_band_answers_per_lot_and_not_per_zone() -> None:
    """Wilsonville's two columns, read off a lot of each size.

    The numbers are WDC 4.113(.14): A for lots over 10,000 sq ft, B for lots
    not exceeding it, and inside B a storey branch the pod's own height settles.
    A 9,000 sq ft lot and a 12,000 sq ft lot in the same zone owe different
    yards, which is the whole point and exactly what a single column cannot say.
    """
    from common import load_rules

    r = load_rules().jurisdictions["wilsonville"].rule_for("R")
    assert (r.effective_setback_front_ft(9_000),
            r.effective_setback_side_ft(lot_area_sqft=9_000),
            r.effective_setback_rear_ft(lot_area_sqft=9_000)) == (15, 7, 20)
    assert (r.effective_setback_front_ft(12_000),
            r.effective_setback_side_ft(lot_area_sqft=12_000),
            r.effective_setback_rear_ft(lot_area_sqft=12_000)) == (20, 10, 20)

    # 4.122's coverage is a four-step table and the steps are steep: the same
    # zone allows half the lot at 6,000 sq ft and a quarter of it at 12,000.
    assert r.coverage_cap_sqft(6_000) == 3_000
    assert r.coverage_cap_sqft(12_000) == 3_000

    # And with no area in hand every one of them falls back to the scalar, so
    # a caller that has not been taught the band keeps the answer it had.
    assert r.effective_setback_side_ft() == 7


def test_a_floor_that_does_not_reach_a_small_lot_is_no_floor() -> None:
    """Gresham states 12.1 du/acre as a minimum and then confines it to sites
    of 11,000 sq ft and up. Carried flat it would ask a 9,000 sq ft lot to meet
    a floor its own code does not apply -- the band is what says "no floor
    here", which is not the same as a floor of zero."""
    from common import load_rules

    z = load_rules().jurisdictions["gresham"].rule_for("MDR-24")
    assert z.density_floor_lot_sqft(lot_area_sqft=9_000) is None
    assert z.density_floor_lot_sqft(lot_area_sqft=12_000) == pytest.approx(14_400, abs=1)


# --- the seam between a signature and the screen ---------------------------


def test_nothing_is_signed_and_still_capped_at_review() -> None:
    """The gap that opens the day signing starts, watched before it does.

    "Verified" means two unconnected things. In the corpus it means a person
    read the quoted sentence against the number and signed it. To the pipeline
    it means a `confidence:` field on the zone's rules.yaml row, and s7 sends
    every lot in a `needs_verification` zone to REVIEW whatever else it clears.
    No code carries the first to the second; flipping the flag and re-running
    s7 is a separate step somebody has to remember.

    So a zone can be fully read, fully signed, and still cap its lots -- with
    the corpus reporting it finished and the screen reporting it unverified,
    both truthfully about their own file. 710 lots in the current run are held
    by nothing but that flag.

    Zero today because nothing is signed anywhere, which is exactly why it is
    worth having now. A check written the first time it fires is written by
    somebody who has already lost the lots.
    """
    assert _audit().stalled_signatures() == []


def test_a_signed_zone_whose_flag_never_flipped_is_reported() -> None:
    """And the check actually fires, which zero cannot demonstrate.

    Built rather than found: one signed zone, one rules.yaml row still marked
    `needs_verification`, and the two names matched up the way the real files
    match them.
    """
    from flats.encode.port_quadfit import layer_id_for
    from flats.rules.model import Layer, Provenance, Status, Value, Zone

    audit = _audit()
    # A row the pipeline really does distrust, taken from the feed rather than
    # named, so the test does not go red the day that zone is verified.
    juris, zone_code = next(
        (j, z["zone"])
        for j, spec in _rules().items()
        if isinstance(spec, dict) and spec.get("zones")
        for z in spec["zones"]
        if str(z.get("confidence", "")) == "needs_verification"
    )
    layer_id = layer_id_for(juris)

    signed = Value(
        name="setback_front_ft",
        value=10,
        prov=Provenance(
            cite="somewhere",
            url="https://example.invalid/code",
            retrieved=date(2026, 9, 2),
            quote="doc.txt#L1",
        ),
        status=Status.verified,
        reviewer="sjk",
        reviewed=date(2026, 9, 2),
    )
    layer = Layer(
        layer=layer_id,
        kind="city",
        label="X",
        zones={zone_code: Zone(zone=zone_code, values={"setback_front_ft": signed})},
    )

    class _Trusted:
        layers = {layer_id: layer}

    import flats.encode.load as load

    original = load.load_trusted
    load.load_trusted = lambda *a, **k: _Trusted()
    try:
        rows = audit.stalled_signatures()
    finally:
        load.load_trusted = original

    hit = [r for r in rows if r.startswith(f"{juris}/{zone_code}:")]
    assert hit, f"a signed {juris}/{zone_code} was not reported: {rows}"
    assert "needs_verification" in hit[0]


def test_ci1_is_mirrored_against_its_reprinted_block() -> None:
    """Portland CI1 since RICAP 11 (2026-11-01, FOLLOWUPS 155).

    Until the 11/1/26 Title 33 reprint the corpus loaded CI1 as the old
    codified text (the home refused, 15 ft on every line) and rules.yaml's row
    named ``corpus_amendment: ricap11`` to be held to the amendment. The
    reprint prints the change, the corpus took the entry off (pdx-drift,
    FOLLOWUPS 165, 2026-11-09), and the codified block is now `like: RM1`. The
    row names no amendment, is held to the codified block, and agrees.
    """
    audit = _audit()
    top, corpus = audit._load()
    pairs = {(j, z["zone"]): zl for j, z, zl, _layer in audit._pairs(top, corpus)}
    ci1 = pairs[("portland", "CI1")]
    assert ci1.values["quadplex_allowed"].value is True
    assert ci1.like is not None and ci1.like.zone == "RM1"
    rm1 = pairs[("portland", "RM1")]
    for field in ("setback_front_ft", "setback_side_ft", "setback_rear_ft", "min_lot_sqft",
                  "min_lot_width_ft", "max_coverage_pct", "min_density_du_per_acre"):
        assert ci1.values[field].value == rm1.values[field].value, field
    assert not [s for s in audit.permission_splits() if s.startswith("portland/CI1")]
    diverge, _uncited, _agree = audit.scan()
    assert not [d for d in diverge if d.zone == "CI1"]
    with pytest.raises(LookupError):
        audit.corpus_block(corpus["or/multnomah/portland"].zones["CI1"], "ricap11")


def test_a_row_reaching_an_amendment_through_like_is_held_to_it() -> None:
    """Gladstone C1 on Ord. 1545 (FOLLOWUPS 156).

    C-1 prints no lot minimum for a dwelling; 17.16.040 sends one to R-7.2's
    17.10.050, which the corpus writes as ``like: R7.2``. Ord. 1545 re-reads
    that table and C1's own block carries no amendment, so the row is held to
    the layer with ord1545 in force: R-7.2's amended 7,200 sq ft through the
    ``like:``, C-1's own 15 ft side yard over it. R10, a placeholder copying
    R-7.2, carries the amendment itself.
    """
    audit = _audit()
    top, corpus = audit._load()
    pairs = {(j, z["zone"]): zl for j, z, zl, _layer in audit._pairs(top, corpus)}
    for zone, side in (("R7.2", 5), ("R10", 5), ("C1", 15)):
        held = pairs[("gladstone", zone)]
        assert held.values["min_lot_sqft"].value == 7200, zone
        assert held.values["setback_side_ft"].value == side, zone
    diverge, _uncited, _agree = audit.scan()
    assert not [d for d in diverge if d.jurisdiction == "gladstone"]
    layer = corpus["or/clackamas/gladstone"]
    # The codified text is untouched: C1 through R-7.2 still reads 3,600.
    assert audit._effective(layer, layer.zones["C1"])["min_lot_sqft"].value == 3600
    # A zone neither carrying the id nor adopting one that does is an error.
    with pytest.raises(LookupError):
        audit.amended_layer(layer, "ord1545", "C2")
    with pytest.raises(LookupError):
        audit.amended_layer(layer, "ord9999", "C1")
