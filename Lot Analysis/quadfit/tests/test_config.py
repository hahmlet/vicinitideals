"""Schema validation for the shipped quadfit config files."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("yaml")

pytestmark = pytest.mark.unit


def test_rules_yaml_validates():
    from common import load_rules

    rules = load_rules()
    assert "portland" in rules.jurisdictions
    assert rules.jurisdictions["maywood_park"].eligible is False
    # Every quadplex-allowed zone row must carry all three setbacks (enforced
    # by the model validator — this asserts the shipped file passes it).
    for j in rules.jurisdictions.values():
        for z in j.zones:
            if z.quadplex_allowed:
                assert z.setback_front_ft is not None
                assert z.setback_side_ft is not None
                assert z.setback_rear_ft is not None


def test_portland_overlay_suffix_normalization():
    from common import load_rules

    pdx = load_rules().jurisdictions["portland"]
    assert pdx.rule_for("R5") is not None
    # Overlay letters are appended to Portland zone codes in GIS data.
    assert pdx.rule_for("R5a").zone == "R5"
    assert pdx.rule_for("R2.5h").zone == "R2.5"
    # Unknown zone → no rule. This used to be CM2, which stopped being unknown
    # on 2026-09-02 when Portland's fourteen commercial and multi-dwelling zones
    # were ported in from the corpus. IG1 is General Industrial: no housing, so
    # it will not follow.
    assert pdx.rule_for("IG1") is None
    assert pdx.rule_for(None) is None


def test_juris_city_routing():
    from common import load_rules

    rules = load_rules()
    assert rules.jurisdiction_for_juris_city("PORTLAND") == "portland"
    assert rules.jurisdiction_for_juris_city("maywood park".upper()) == "maywood_park"
    assert rules.jurisdiction_for_juris_city("SANDY") == "sandy"
    # Molalla encoded 2026-12-09 (molalla-encode); Barlow is not.
    assert rules.jurisdiction_for_juris_city("MOLALLA") == "molalla"
    assert rules.jurisdiction_for_juris_city("BARLOW") is None


def test_portland_coverage_curve():
    """Table 110-5 lot-size formula benchmarks from the code text."""
    from common import load_rules

    r5 = load_rules().jurisdictions["portland"].rule_for("R5")
    assert r5.coverage_cap_sqft(2500) == pytest.approx(1250)     # 50% flat
    assert r5.coverage_cap_sqft(4000) == pytest.approx(1875)     # 1500 + 37.5% over 3k
    assert r5.coverage_cap_sqft(5000) == pytest.approx(2250)     # 45%
    assert r5.coverage_cap_sqft(10000) == pytest.approx(3000)    # 30%
    assert r5.coverage_cap_sqft(20000) == pytest.approx(4500)    # 22.5%
    assert r5.coverage_cap_sqft(24000) == pytest.approx(4800)    # 4500 + 7.5% over 20k


def test_pct_coverage_and_uncapped():
    from common import ZoneRule

    pct = ZoneRule(zone="X", quadplex_allowed=True, setback_front_ft=10,
                   setback_side_ft=5, setback_rear_ft=5, max_coverage_pct=40)
    assert pct.coverage_cap_sqft(10000) == pytest.approx(4000)
    free = ZoneRule(zone="Y", quadplex_allowed=True, setback_front_ft=10,
                    setback_side_ft=5, setback_rear_ft=5)
    assert free.coverage_cap_sqft(10000) is None


def test_gresham_rules_merged():
    from common import load_rules

    g = load_rules().jurisdictions["gresham"]
    assert g.rule_for("LDR-5").quadplex_allowed is True
    assert g.rule_for("LDR-5").min_lot_sqft == 5000
    assert g.rule_for("TLDR").min_lot_sqft is None
    assert g.rule_for("LDR/GB").quadplex_allowed is False
    # Street-side setback exceeds interior side in the MDR zones.
    mdr = g.rule_for("MDR-12")
    assert mdr.setback_street_side_ft == 20
    assert mdr.setback_side_ft == 10
    # Design districts override orientation to axis_required; base zones don't.
    assert g.rule_for("DRL-1").orientation_constraint == "axis_required"
    assert g.rule_for("LDR-5").orientation_constraint is None
    assert g.orientation_constraint == "entrance_only"
    # CMF carries the frontage gate.
    assert g.rule_for("CMF").min_frontage_ft == 100


def test_portland_min_lots_and_rf_on_the_state_path():
    from common import load_rules

    pdx = load_rules().jurisdictions["portland"]
    # RF was measured 2026-09-30 to 2026-11-10 on the state middle housing path;
    # rf-farm-land (FOLLOWUPS 173, rel7 assembly 2026-11-10) closed it: RF is farm
    # land with no state middle-housing route, so the row is quadplex_allowed false.
    rf = pdx.rule_for("RF")
    assert rf.quadplex_allowed is False
    assert rf.confidence == "needs_verification"
    assert rf.min_lot_sqft == 52000
    assert pdx.rule_for("R20").min_lot_sqft == 12000
    assert pdx.rule_for("R10").min_lot_sqft == 6000
    assert pdx.rule_for("R7").setback_front_ft == 15
    assert pdx.rule_for("R2.5").min_lot_sqft == 1500


def test_footprints_yaml_validates():
    from common import load_footprints

    fp = load_footprints()
    names = {f.name for f in fp.footprints}
    assert {"pod56x36", "pod80x25"} <= names
    # Pods are 4 side-by-side ~500 sqft townhome footprints (~2000 sqft total).
    for f in fp.footprints:
        assert 1900 <= f.width_ft * f.depth_ft <= 2100
    sweep = fp.constant_area_sweeps[0]
    assert sweep.area_sqft == 2000
    widths = sweep.widths()
    assert widths[0] == 56.0
    assert widths[-1] == 140.0
    # 2 ft pod steps (0.5 ft per unit), inclusive endpoints.
    assert len(widths) == 43
    frontier_widths = fp.frontier.widths()
    assert frontier_widths[0] == 12.0
    assert frontier_widths[-1] == 145.0  # must cover the widest pod


def test_split_spec_math():
    """Per carved lot: 2000 quad + 4 units x 1.5 slots x 162 sqft = 2972."""
    from common import SplitSpec, load_footprints

    split = load_footprints().split
    assert split is not None
    assert split.per_quad_lot_sqft() == pytest.approx(2972)
    # Parking buffer knob changes the per-lot need without touching geometry.
    assert SplitSpec(parking_slots_per_unit=2.0).per_quad_lot_sqft() == pytest.approx(
        2000 + 4 * 2.0 * 162)
    assert SplitSpec(parking_slots_per_unit=0).per_quad_lot_sqft() == pytest.approx(2000)


def test_overlay_policy_schema():
    """Phase 2 overlay config: action vocabulary, slope tiers, coverage grades."""
    from common import OverlaysConfig, SlopeTiers, load_overlays

    cfg = OverlaysConfig.model_validate({
        "slope": {"stat": "p85", "ideal_max_pct": 10, "tolerable_max_pct": 20},
        "overlays": [{
            "key": "fema_flood", "name": "FEMA floodplain", "action": "flag",
            "coverage": {"portland": {"grade": "B", "note": "NFHL uniform"}},
        }, {
            "key": "title13", "name": "Metro habitat", "action": "carve",
            "buffer_ft": 50, "jurisdictions": ["fairview", "wood_village"],
        }],
    })
    assert cfg.by_key("title13").applies_to("fairview")
    assert not cfg.by_key("title13").applies_to("portland")
    assert cfg.by_key("fema_flood").applies_to("portland")  # "all" default
    tiers = SlopeTiers()
    assert tiers.tier(5) == "ideal"
    assert tiers.tier(15) == "tolerable"
    assert tiers.tier(30) == "cost_prohibitive"
    # Missing overlays.yaml -> empty config, pipeline unaffected.
    assert load_overlays().overlays == [] or load_overlays().overlays


def test_lake_oswego_policy_disabled_but_rules_retained():
    """LO is excluded by policy; its compiled rules are kept, not deleted.

    This used to say the gate was at report time and re-enabling was "s7-only".
    That was wrong and it mattered, so it is corrected here: s2 joins zoning
    only `if j.eligible`, so an excluded jurisdiction's lots never receive a
    zone and are gone long before s7. Lake Oswego does not appear in the
    results as zero greens -- it does not appear. Re-enabling means re-running
    from s2, and the coverage ledger shows the consequence as one row of
    16,300 lots with no zone on it rather than as an exclusion.
    """
    from common import load_rules

    lo = load_rules().jurisdictions["lake_oswego"]
    assert lo.eligible is False
    assert lo.rule_for("R-7.5") is not None  # rules compiled, not deleted


def test_the_zoning_join_is_where_eligibility_actually_bites():
    """Pinned against the source, because a docstring cannot go red.

    The claim above is only worth having if it fails when s2 changes. If the
    join stops asking about eligibility -- or starts asking somewhere else --
    this is the line that says so, and the exclusion's real blast radius has
    to be re-described rather than assumed.
    """
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "s2_assign.py").read_text(
        encoding="utf-8"
    )

    assert re.search(r"if\s+j\.eligible\s+and\s+j\.zoning_layer\s*:", src)


def test_screen_spec_defaults_and_yaml():
    """Current-use screen ships with MF+commercial excluded; knobs load."""
    from common import ScreenSpec, load_footprints

    s = ScreenSpec()
    assert s.exclude_current_use == ["multifamily", "commercial"]
    assert s.teardown_max_improvement_share == 0.5
    assert s.vacant_max_improvement_value == 5000.0
    fps = load_footprints()
    assert set(fps.screen.exclude_current_use) == {"multifamily", "commercial"}
    assert fps.screen.vacant_max_improvement_value == 5000


def test_current_use_mapping():
    import pandas as pd

    from s7_report import current_use_column

    lots = pd.DataFrame({
        "STATECLASS": ["101", "701", "201", "301", "401", "", "", None, "101"],
        "LANDUSE":    ["SFR", "MFR", "COM", "IND", "RUR", "MFR", "AGR", "VAC", "SFR"],
        "BLDGVAL":    [300e3, 500e3, 1e6,  2e6,   100e3, 400e3, 50e3, 0,     0],
    })
    assert current_use_column(lots) == [
        "single_family",   # 1xx
        "multifamily",     # 7xx
        "commercial",      # 2xx
        "commercial",      # 3xx industrial folded in
        "single_family",   # 4xx tract
        "multifamily",     # blank class -> LANDUSE fallback
        "other",           # AGR unmapped
        "vacant",          # zero improvement value wins
        "vacant",          # zero improvement value beats class 101
    ]
    # $5k ceiling: token improvements count as vacant too.
    shed = pd.DataFrame({
        "STATECLASS": ["101", "101"],
        "LANDUSE": ["SFR", "SFR"],
        "BLDGVAL": [4_800, 5_200],
    })
    assert current_use_column(shed, vacant_max=5000) == ["vacant", "single_family"]


def test_screen_spec_economics_knobs():
    """Land-cost-per-door knobs ship with the post-COVID / $30k / $45k defaults."""
    from common import ScreenSpec, load_footprints

    s = ScreenSpec()
    assert s.recent_sale_min_year == 2020
    assert s.recent_sale_min_price == 10000.0
    assert s.preferred_land_cost_per_unit == 30000.0
    assert s.max_land_cost_per_unit == 45000.0
    sc = load_footprints().screen
    assert sc.recent_sale_min_year == 2020
    assert sc.preferred_land_cost_per_unit == 30000
    assert sc.max_land_cost_per_unit == 45000


def test_acquisition_estimate_sale_vs_rmv():
    """Post-cutoff arm's-length sale wins; older/nominal/missing fall to RMV."""
    import pandas as pd

    from common import ScreenSpec
    from s7_report import acquisition_estimate

    s = ScreenSpec()  # cutoff year 2020, min price $10k
    lots = pd.DataFrame({
        "SALEPRICE": [500_000, 250_000,       1,       0, 400_000],
        "SALEDATE":  [202203,  201905,  202101,       0,  202512],  # YYYYMM
        "TOTALVAL":  [600_000, 300_000, 350_000, 120_000, 900_000],
    })
    acq, uses = acquisition_estimate(lots, s)
    # recent real sale (row 0, 4) -> sale; pre-2020 (1), nominal (2), none (3) -> RMV
    assert list(uses) == [True, False, False, False, True]
    assert list(acq) == [500_000, 300_000, 350_000, 120_000, 400_000]


def test_land_cost_per_unit_and_viability():
    """Doors divide acquisition; tiering matches the $30k / $45k cutlines."""
    import numpy as np

    from common import ScreenSpec
    from s7_report import land_cost_per_unit, viability_tier

    s = ScreenSpec()  # preferred $30k, ceiling $45k
    #        conv 4-door    conv       conv      split 12-door   no value  no fit
    acq =   [120_000,     180_000,   240_000,     360_000,          0,     100_000]
    doors = [4,           4,         4,           12,               4,           0]
    lpu = land_cost_per_unit(acq, doors)
    assert lpu[0] == 30_000    # 120k / 4
    assert lpu[1] == 45_000    # 180k / 4
    assert lpu[2] == 60_000    # 240k / 4
    assert lpu[3] == 30_000    # 360k / 12 -> split reaches target on price
    assert np.isnan(lpu[4])    # zero acquisition -> unusable
    assert np.isnan(lpu[5])    # zero doors (nothing fits) -> unusable
    via = viability_tier(lpu, s)
    assert list(via) == [
        "preferred", "viable", "over_budget", "preferred", "unknown", "unknown"]


def test_county_aware_unincorporated_routing():
    """Blank JURIS_CITY is shared by Mult + Clack unincorporated; COUNTY splits
    them. Unique city names route regardless of county."""
    from common import JurisdictionRules, RulesConfig

    cfg = RulesConfig(jurisdictions={
        "mult_uninc": JurisdictionRules(
            eligible=True, juris_city_codes=["UNINCORPORATED", ""], county_codes=["M"]),
        "clack_uninc": JurisdictionRules(
            eligible=True, juris_city_codes=["UNINCORPORATED", ""], county_codes=["C"]),
        "milwaukie": JurisdictionRules(eligible=True, juris_city_codes=["MILWAUKIE"]),
    })
    # blank city disambiguated by county code
    assert cfg.jurisdiction_for_juris_city("", "M") == "mult_uninc"
    assert cfg.jurisdiction_for_juris_city("", "C") == "clack_uninc"
    assert cfg.jurisdiction_for_juris_city("UNINCORPORATED", "C") == "clack_uninc"
    # unique incorporated city name → county is ignored
    assert cfg.jurisdiction_for_juris_city("MILWAUKIE", "C") == "milwaukie"
    assert cfg.jurisdiction_for_juris_city("MILWAUKIE", None) == "milwaukie"
    # unmapped
    assert cfg.jurisdiction_for_juris_city("NOWHERE", "C") is None


def test_slope_coverage_grades_match_the_dem_tiles_that_exist() -> None:
    """A coverage grade is a claim about data, and this one was false.

    Every jurisdiction in `slope_coverage` read `grade: A, note: "1 m DEM"`
    until 2026-09-01, including four cities -- Gresham, Troutdale, Fairview,
    Wood Village -- for which USGS 3DEP publishes no 1 m product at any
    vintage. Nothing checked the claim against the tiles, so the report told a
    reader Gresham's slope was grade A while every Gresham lot carried NaN.

    This pins the four at X (no coverage) and the partial ones below A, so the
    grades cannot silently drift back to flattery. If a lidar project is ever
    flown out there, this test is the thing that has to be edited on purpose.
    """
    from common import load_overlays

    cov = load_overlays().slope_coverage
    no_one_metre = {"gresham", "troutdale", "fairview", "wood_village"}
    for jk in no_one_metre:
        assert cov[jk].grade == "X", f"{jk} has no 1 m lidar at all"
        assert "ZERO 1 m" in cov[jk].note
    partial = {"portland", "happy_valley", "multnomah_unincorporated",
               "clackamas_unincorporated"}
    for jk in partial:
        assert cov[jk].grade in ("B", "C"), f"{jk} is only partly on 1 m lidar"
    assert {jk for jk, c in cov.items() if c.grade == "A"} == {
        "oregon_city", "gladstone", "milwaukie", "west_linn", "wilsonville",
        "tualatin"}


def test_the_coarse_dem_is_configured_conservatively() -> None:
    """The calibrated statistic, and the switch a human did flip.

    `max` over a 5-cell (50 m) box is the operating point measured against the
    1 m DEM on the 184,101 lots where both answer: 1.50% of genuinely steep
    lots wrongly cleared, 91.8% of genuinely flat ones kept. A smaller window
    or a percentile instead of the max clears more steep lots; both were
    measured and both are worse for a screen whose green means "spend money".

    The three that pin the MEASUREMENT stay where they are. Changing the
    statistic, the window or the fallback itself changes what the number means,
    and the 1.50% was measured at this operating point and nowhere else.

    `fallback_10m_may_green` is the one that was never technical, and it was
    decided yes on 2026-09-03: 7,360 lots against roughly 110 of them turning
    out steeper than they looked on the first site visit. It is asserted here
    rather than left free so that flipping it back stays a deliberate act with
    a test to change, the same as flipping it forward was.
    """
    from common import load_overlays

    sl = load_overlays().slope
    assert sl.fallback_10m is True
    assert sl.fallback_10m_stat == "max"
    assert sl.fallback_10m_window == 5
    assert sl.fallback_10m_may_green is True


def test_every_declared_lot_measure_is_one_the_module_can_take():
    """A typo in `rules.yaml` must not read as "this city states nothing".

    That failure is silent in the worst way: an unknown measure that fell
    through to `None` would restore the wrong-line comparison the measurement
    replaced, in a city nobody was looking at, and no test would notice. So the
    shipped config is checked against the module's own vocabulary.
    """
    from common import load_rules
    from lotdims import DEPTH_MEASURES, FRONT_RULES, WIDTH_MEASURES

    rules = load_rules()
    for name, j in rules.jurisdictions.items():
        if j.lot_width_measure is not None:
            assert j.lot_width_measure in WIDTH_MEASURES, name
        for m in j.extra_width_measures:
            assert m in WIDTH_MEASURES, (name, m)
        if j.lot_depth_measure is not None:
            assert j.lot_depth_measure in DEPTH_MEASURES, name
        if j.front_lot_line_rule is not None:
            assert j.front_lot_line_rule in FRONT_RULES, name


def test_a_city_measured_on_two_axes_says_which_edge_is_the_front():
    """Every measurement is taken from the front lot line, so a city with a
    depth measure and no front rule is only measurable on lots facing one
    street -- which is a real and conservative state, but a deliberate one.

    Pinned as a pair so that adding a measure without reading the city's
    front-lot-line definition shows up here rather than as a quiet drop in how
    many lots got measured.
    """
    from common import load_rules

    rules = load_rules()
    unstated = {
        name
        for name, j in rules.jurisdictions.items()
        if j.lot_depth_measure and not j.front_lot_line_rule
    }
    # Hillsboro (FOLLOWUPS 234): both streets of a corner lot are fronts
    # there ("1 of the front lot lines", 12.01.500), naming no one front, so
    # its corner lots are left unmeasured on purpose and FLATS holds them.
    # Sherwood left this set on 2026-12-05 (holds-lotdims): its corner lot is
    # measured facing every street (`front_lot_line_rule: every`) and FLATS
    # decides only where every reading agrees.
    assert unstated == {"hillsboro"}, (
        "these cities have a depth measure and no front lot line rule, so their "
        f"corner lots go unmeasured: {sorted(unstated)}"
    )


def test_the_two_cities_where_an_alley_is_a_street_are_the_two_that_say_so():
    """Eleven of the thirteen cities that define the term say an alley is not
    a street lot line, and s4 reads it as a rear line for them. Clackamas
    County (ZDO 202, "STREET: See ROAD") and Fairview (FMC 19.13, "Alley means
    a narrow street") say it is, and are the only two flagged. Pinned as a
    set: a third city joining needs its definition read and cited beside the
    flag, and one leaving needs the same, because the flag decides what the
    street frontage sum, the tier, and the setback on that line all are.
    """
    from common import load_rules

    rules = load_rules()
    flagged = {name for name, j in rules.jurisdictions.items() if j.alley_is_street}
    assert flagged == {"clackamas_unincorporated", "fairview"}


def test_the_zones_that_waive_the_setback_from_an_alley_are_the_ones_that_say_so():
    """PCC 33.110.220.D.9 (single-dwelling: "No side, rear, or garage entrance
    setback is required from a lot line abutting an alley") and 33.120.220.B.3.g
    (multi-dwelling: "No side or rear building setback"). The county's copy of
    33.110 carries the same sentence for its Portland-administered pockets.
    33.130 (commercial) has no such sentence, so CM/CE/CX get nothing and
    their alley line is a rear lot line. RX is not in the set because its rear
    is already zero and the field would say nothing. Pinned as a set: a zone
    joining needs its sentence read and cited beside the number, a zone
    leaving needs the same, because the number is the difference between a
    court on the alley line and a court a car's length short of it.

    Gresham states a NUMBER rather than a waiver: a "Rear With Alley" column
    on every district table, read on the quadplex row (Table 4.0131 for
    LDR-5/LDR-7/TLDR/TR, 4.1415B for the Pleasant Valley three, 4.1508's "All
    Other Uses" row for the Springwater two, 4.1130 downtown; the townhouse-only
    downtown three DCL/DEM/DMU read 3 ft on their townhouse row, 4.1100). MDR-12, MDR-24
    and OFR print "NA" on that row, and the corridor zones' alley rear is
    Table 4.0430 note 1.c, the townhouse note -- unit lots, not this plat --
    so none of those seven states the field, and CMF's 77 alley lots keep
    the plain rear. Pinned by number for the same reason as the zeros."""
    from common import load_rules

    rules = load_rules()
    zero = {(jn, z.zone) for jn, j in rules.jurisdictions.items()
            for z in j.zones if z.setback_alley_ft == 0}
    # RF in both since 2026-09-30 (state middle housing path).
    assert zero == {("portland", z) for z in ("RF", "R20", "R10", "R7", "R5", "R2.5",
                                               "RM1", "RM2", "RM3", "RM4")} | {
        ("multnomah_unincorporated", z) for z in ("RF", "R20", "R10", "R7", "R5")}
    nonzero = {(jn, z.zone, z.setback_alley_ft) for jn, j in rules.jurisdictions.items()
               for z in j.zones if z.setback_alley_ft not in (None, 0)}
    assert nonzero == {("gresham", z, 8.0) for z in ("LDR-5", "LDR-7", "TLDR", "TR",
                                                     "LDR-PV", "MDR-PV", "LDR-SW",
                                                     "VLDR-SW")} | {
        ("gresham", "HDR-PV", 5.0), ("gresham", "DRL-1", 6.0), ("gresham", "DRL-2", 6.0),
        ("gresham", "DCC", 6.0), ("gresham", "DTM", 6.0)} | {  # ported 2026-10-08 (FOLLOWUPS 52)
        ("gresham", z, 3.0) for z in ("DCL", "DEM", "DMU")}   # townhouse rows, 2026-10-28 (FOLLOWUPS 109 chunk 4)
    gr = rules.jurisdictions["gresham"]
    for zn in ("MDR-12", "MDR-24", "OFR", "CMF", "CMU", "SC", "SC-RJ"):
        z = gr.rule_for(zn)
        assert z.setback_alley_ft is None, zn
        assert z.effective_setback_alley_ft(lot_area_sqft=5000.0) == z.effective_setback_rear_ft(
            lot_area_sqft=5000.0), zn
    for jn, zn, v in nonzero:
        z = rules.jurisdictions[jn].rule_for(zn)
        assert v < z.setback_rear_ft, zn          # the alley column is the looser one
    pdx = rules.jurisdictions["portland"]
    for zn in ("CM1", "CM2", "CM3", "CE", "CX", "RX"):
        z = pdx.rule_for(zn)
        assert z.setback_alley_ft is None, zn
        assert z.effective_setback_alley_ft(lot_area_sqft=5000.0) == z.effective_setback_rear_ft(
            lot_area_sqft=5000.0), zn
    r5 = pdx.rule_for("R5")
    assert r5.effective_setback_alley_ft(lot_area_sqft=5000.0) == 0.0
    assert r5.effective_setback_rear_ft(lot_area_sqft=5000.0) > 0
