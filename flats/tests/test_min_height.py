"""A height standard that is a floor, and the one direction that costs a GREEN.

Every other bulk standard in this registry is a ceiling, and a ceiling nobody
encoded is safe in a boring way: the screen simply does not test it, and the
building is no more likely to pass than it deserves. A *floor* inverts that. A
minimum building height nobody encoded lets a design that is too short walk
through as GREEN, and it is the only shape in the corpus where an unheld
standard buys a verdict rather than costing one.

Which is why the field exists even though it binds on nothing today. Both
catalogued pods stand about twenty-six feet over two storeys and clear all five
encoded instances, so this whole module is currently a test of machinery with
no live consequence -- and that is the argument for building it now rather than
the argument against. The design the accessible-stall reading points at is a
SINGLE-STOREY flat, and a single-storey flat is exactly what these four
mixed-use districts were written to keep off a main street.

2026-11-12: no longer machinery only. The screened pod is 20 ft with 9 ft 2 in
storeys (rulings.yaml 2026-11-12-single-design-80x25-20ft), and every 25 ft
floor and the 12 ft first storey on file now bind.

Two conventions from ``test_stale.py`` are kept, for the same reasons:

* the mechanism is tested on rules written in this file, never on the corpus,
  so a test cannot go red because Oregon City reworded a sentence;
* the corpus tests assert only that what is on file is internally true -- that
  every encoded floor is quoted from a line that states one, and that no floor
  sits above its own zone's ceiling. Those hold at any corpus size.

The one thing asserted about a *count* is asserted at zero: no zone may state a
minimum height this screen would silently skip.
"""

from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("shapely")

from flats.designs.model import load_catalog  # noqa: E402
from flats.fit.rectangle import Fit  # noqa: E402
from flats.provenance.store import ProvenanceStore  # noqa: E402
from flats.rules.fields import OPTIONAL_FIELDS, REQUIRED_FIELDS, FIELDS  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.model import Provenance, Status  # noqa: E402
from flats.rules.resolver import Resolved, Verdict as RuleVerdict, ZoneResolution  # noqa: E402
from flats.score.paper import _height_ok  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score.screen import (  # noqa: E402
    CHECK_FIELD,
    CLOSER_LOOK_HEIGHT_AS_MEASURED,
    LotFacts,
    Triage,
    height_floor_unshown,
    screen,
)
from flats.score.slack import SlackPolicy, Verdict  # noqa: E402

# Portland holds a driveway-spacing rule (TRN-10.40 Table 1, FOLLOWUPS 227,
# 2026-11-29): the fixture lots in this file are read clear of the corner.

pytestmark = pytest.mark.unit

WHERE = "or/multnomah/portland"
PROV = Provenance(
    cite="PCC 33.110.220",
    url="https://www.portland.gov/code/33/100s/110",
    retrieved=date(2026, 8, 12),
)
POLICY = SlackPolicy(tolerance={"fit_ft": 0.5})

DESIGN = load_catalog().latest("pod56x36")

#: Generous on everything else, so a test can break exactly one standard.
CLEAR = {
    "quadplex_allowed": True,
    "min_lot_sqft": 3000,
    "min_frontage_ft": 25,
    "min_lot_width_ft": 25,
    "max_coverage_pct": 60,
    "max_far": 2.0,
    "max_height_ft": 60,
    "max_units": 4,
    "parking_min_per_unit": 1.0,
}

LOT = LotFacts(driveway_spacing="clear", lot_sqft=6000, frontage_ft=60, lot_width_ft=60)

#: The two fields this module is about, and the check name each is read under.
FLOORS = ("min_building_height_ft", "min_building_height_stories")


def rules(**overrides) -> ZoneResolution:
    values = {**CLEAR, **overrides}
    return ZoneResolution(
        jurisdiction=WHERE,
        zone="R5",
        verdict=RuleVerdict.trusted,
        values={
            name: Resolved(
                name=name,
                value=value,
                status=Status.verified,
                prov=PROV,
                layer=WHERE,
                origin="zone",
            )
            for name, value in values.items()
            if value is not None
        },
    )


def fit(design=DESIGN) -> Fit:
    """Room to spare on everything geometric, so height is the only question.

    Searched as wide as the pod's parking asks across (the building with its
    lane beside it, since 2026-09-17), or the screen would rightly refuse to
    take the depth found as evidence.
    """
    width_ft = float(design.footprint.width_ft)
    depth_ft = float(design.footprint.depth_ft)
    best = depth_ft + design.parking.court_depth_ft + 4.0
    return Fit(
        fits=True,
        width_ft=width_ft,
        depth_ft=depth_ft,
        best_depth_ft=best,
        slack_ft=best - depth_ft,
        across_ft=max(width_ft + design.parking.lane_width_ft, design.court_width_ft),
    )


def run(rule_set=None, design=DESIGN):
    return screen(rule_set or rules(), LOT, design, fit(design), policy=POLICY)


def check(result, name: str):
    """One named check off a screening result, or None if it never ran."""
    return next((c for c in result.checks if c.check == name), None)


# --- the floor is a standard, and it is tested ------------------------


def test_a_design_that_clears_the_floor_passes_it() -> None:
    # 2026-11-12: on its structure, not only its overall figure (rulings.yaml
    # 2026-11-12-height-measured-per-city); pod56x36 states no structure, so
    # it is given one here.
    built = DESIGN.model_copy(update={"structure_height_ft": 24.0})
    result = run(rules(min_building_height_ft=24), design=built)

    assert check(result, "min_height_ft").verdict is Verdict.passes
    assert result.triage is Triage.green


def test_a_design_shorter_than_the_floor_does_not_pass() -> None:
    """The whole reason the field exists: too SHORT has to be a miss."""
    result = run(rules(min_building_height_ft=40))

    assert check(result, "min_height_ft").verdict is not Verdict.passes
    assert result.triage is not Triage.green


def test_the_storey_floor_is_counted_in_storeys_and_not_converted() -> None:
    """Oregon City's WFDD writes both limbs, so both have to be testable."""
    passes = run(rules(min_building_height_stories=2))
    misses = run(rules(min_building_height_stories=3))

    assert check(passes, "min_stories").verdict is Verdict.passes
    assert check(misses, "min_stories").verdict is not Verdict.passes


def test_a_zone_stating_both_limbs_runs_both_checks() -> None:
    """A conjunction is two standards. Neither may stand in for the other."""
    result = run(rules(min_building_height_ft=25, min_building_height_stories=2))

    assert check(result, "min_height_ft") is not None
    assert check(result, "min_stories") is not None


def test_the_floor_and_the_ceiling_are_tested_separately() -> None:
    """A building can be legal on one and illegal on the other at once."""
    result = run(rules(min_building_height_ft=40, max_height_ft=60))

    assert check(result, "height_ft").verdict is Verdict.passes
    assert check(result, "min_height_ft").verdict is not Verdict.passes


# --- silence is not a gap ---------------------------------------------


def test_a_zone_that_states_no_floor_is_still_green() -> None:
    """The invariant this field broke on its first run, and the reason for
    ``OPTIONAL_FIELDS``: a required field left unchecked blocks GREEN corpus
    wide, and most Oregon zones state no minimum height at all."""
    result = run(rules())

    assert check(result, "min_height_ft") is None
    assert result.triage is Triage.green


def test_both_floors_are_optional_fields() -> None:
    for name in FLOORS:
        assert name in OPTIONAL_FIELDS
        assert name not in REQUIRED_FIELDS


def test_both_floors_are_registered_and_reachable_from_a_check() -> None:
    names = set(FIELDS)
    for name in FLOORS:
        assert name in names
        assert name in CHECK_FIELD.values()


# --- the paper calculation folds three bounds into one answer ---------


def test_a_zone_with_no_height_standard_at_all_is_unasked_not_passed() -> None:
    assert _height_ok(DESIGN, None, None, None) is None


def test_the_paper_answer_is_false_when_any_one_bound_is_missed() -> None:
    assert _height_ok(DESIGN, 60.0, None, None) is True
    assert _height_ok(DESIGN, 20.0, None, None) is False
    assert _height_ok(DESIGN, None, 40.0, None) is False
    assert _height_ok(DESIGN, None, None, 3.0) is False
    assert _height_ok(DESIGN, 60.0, 25.0, 2.0) is True


# --- what is on file, checked against the pages it came from ----------


def encoded() -> list[tuple[str, str, str, float, str]]:
    """Every minimum height in the corpus: layer, zone, field, value, quote."""
    out = []
    for name, layer in sorted(load_rules(strict=False).items()):
        for code, zone in sorted(layer.zones.items()):
            for field in FLOORS:
                held = zone.values.get(field)
                # 2026-12-04 (rel17 round 2, oldcards-hbt): Tigard MUC holds no floor
                # (exempt, value None) with Bridgeport Village's 20 ft as a variant;
                # like Hillsboro's Center Core variant, a variant floor is not listed here.
                if held is None or held.value is None:
                    continue
                prov = held.prov or layer.cite_default
                out.append((name, code, field, float(held.value), prov.quote or ""))
    return out


def test_the_corpus_states_at_least_one_minimum_height() -> None:
    """Not a pinned count -- a floor under one. A corpus with none of these
    would mean the field had been registered and never used, which is a
    different bug from the one this module is about and worth failing on."""
    assert encoded()


def test_every_encoded_floor_is_quoted_from_a_line_that_states_a_floor() -> None:
    """The misquote guard, made specific: the cited lines must contain the
    words 'minimum' and 'height'. Every one of the five is a prose sentence or
    a table row that says so in as many words, so this is a real constraint
    and not a tautology.

    2026-11-13 (FOLLOWUPS 185): Portland's Kenton 33.538.230 states its floor
    as walls that "must be at least 25 feet high", with neither word; "at
    least" and "high" are taken as the same words, and nothing else is."""
    store = ProvenanceStore()
    for name, code, field, _value, quote in encoded():
        assert quote, f"{name} {code} {field} has no quote"
        text = store.quote(quote).lower()
        assert "minimum" in text or "at least" in text, f"{name} {code} {field}: {text[:120]!r}"
        assert "height" in text or "high" in text, f"{name} {code} {field}: {text[:120]!r}"


def test_no_floor_sits_above_its_own_zones_ceiling() -> None:
    """Internally true at any corpus size, and it catches the transcription
    error this field is most exposed to: reading a maximum row as a minimum."""
    for name, layer in sorted(load_rules(strict=False).items()):
        for code, zone in sorted(layer.zones.items()):
            floor = zone.values.get("min_building_height_ft")
            ceiling = zone.values.get("max_height_ft")
            if floor is None or ceiling is None:
                continue
            # 2026-09-29: a ceiling held as exempt is no ceiling, and nothing
            # sits above it. Hillsboro UC-AC (a draft from a cloud session)
            # was the first zone to hold a floor beside one: Table
            # 12.24.760-1 says "Minimum Building Height 35 feet" and
            # "Maximum Building Height None".
            if ceiling.exempt:
                continue
            assert float(floor.value) <= float(ceiling.value), f"{name} {code}"


#: The floors a 26-foot, two-storey pod does not reach.
#:
#: 2026-09-29: the first five, all Hillsboro, a draft from a cloud session.
#: Until then the only floor in the corpus a 26-foot pod failed was
#: Wilsonville's Coffee Creek overlay, on industrial land nobody encoded.
#: Hillsboro's mixed-use and urban-center tables state floors taller than
#: the pod in zones that permit a quadplex: MU-C 45 feet (Table 12.24.260-1),
#: SCC-SC 30 feet within 800 feet of a light-rail station (Table 12.23.460-1,
#: held everywhere because no fact measures the distance), UC-MU and UC-AC 35
#: feet (Tables 12.24.660-1 and 12.24.760-1), and MU-VTC 3 stories inside a
#: Center Core (Table 12.24.360-1, held everywhere because no fact says a lot
#: is outside one). Each is a doubt and a question in the Washington handoff;
#: the pod fails them as drafted, and this set says so instead of hiding it.
FLOORS_ABOVE_THE_POD = {
    ("or/washington/hillsboro", "MU-C", "min_building_height_ft"),
    # MU-VTC left 2026-11-04 (FOLLOWUPS 147): the Center Cores are traced, the
    # base is 2 stories and the 3 is a variant on `hillsboro_center_core`.
    ("or/washington/hillsboro", "SCC-SC", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-AC", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-MU", "min_building_height_ft"),
    # 2026-11-12 (rulings.yaml 2026-11-12-single-design-80x25-20ft): the pod
    # is 20 ft, no longer 26, and every 25 ft floor on file now binds.
    # Oregon City MUC-2 and MUD write "twenty-five feet OR two stories"; their
    # held limb moved to the storeys the same day, which the pod meets, so
    # they are not here. WFDD writes "AND", and misses on the feet.
    ("or/clackamas/milwaukie", "DMU", "min_building_height_ft"),
    ("or/clackamas/oregon-city", "WFDD", "min_building_height_ft"),
    ("or/multnomah/troutdale", "MU-3", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-NC", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-OR", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-RM", "min_building_height_ft"),
    ("or/washington/hillsboro", "UC-RP", "min_building_height_ft"),
    # 2026-11-12 (rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet):
    # the pod measures 19 ft 1 in (8 in slab, 18 ft 4 in structure, 1 in
    # roofing, no parapet), and every 20 ft floor on file now binds.
    ("or/clackamas/tualatin", "MUC", "min_building_height_ft"),
    ("or/washington/tigard", "MU-CBD", "min_building_height_ft"),
    ("or/washington/_unincorporated", "TO:BUS", "min_building_height_ft"),
    ("or/clackamas/_unincorporated", "SCMU", "min_building_height_ft"),
    # 2026-11-13 (FOLLOWUPS 185, flats/kenton-538): Kenton 33.538.230, walls
    # at least 25 ft high on the Map 538-4 frontages -- only on the lots
    # pdx_kenton_building_line traces (only_when), silent elsewhere.
    ("or/multnomah/portland", "CM2", "min_building_height_ft"),
    ("or/multnomah/portland", "CM3", "min_building_height_ft"),
    ("or/multnomah/portland", "CE", "min_building_height_ft"),
}


def test_both_catalogued_pods_clear_every_floor_on_file() -> None:
    """True today, and the sentence that makes this field worth having: it
    stops being true the moment a single-storey design enters the catalog, and
    THAT is when the screen needs to already know how to say so.

    2026-09-29: true today except for :data:`FLOORS_ABOVE_THE_POD`, which is
    pinned both ways -- a new floor the pods miss fails here, and so does one
    of these that stops binding (five; four since MU-VTC left 2026-11-04)."""
    for design in load_catalog().active():
        missed = set()
        for name, code, field, value, _quote in encoded():
            observed = (
                design.min_height_measure_ft
                if field.endswith("_ft")
                else float(design.stories)
            )
            if observed < value:
                missed.add((name, code, field))
        assert missed == FLOORS_ABOVE_THE_POD, design.id


def test_a_zone_holding_a_floor_has_it_screened_rather_than_skipped() -> None:
    """The count asserted at zero. A field can be registered, encoded, and
    still read by nothing -- that is the silent set the reach ledger exists
    for, and it is exactly how a floor would come to buy a false GREEN."""
    skipped = [
        (name, code, field)
        for name, code, field, _value, _quote in encoded()
        if field not in CHECK_FIELD.values()
    ]
    assert skipped == []


# --- the ground storey's own floor ------------------------------------
#
# 2026-10-01: Tigard TMU's Table 18.660.7, "First story 12 feet (min.)".
# A floor under one storey, not under the building, so it is compared with
# what the design states its ground storey to be. Steph, the same day, on
# the pod: "Yes, 12 ft or more." The archived pods state 12; the screened
# pod80x25@3 states 9 ft 2 in (Steph 2026-11-12).


def test_the_screened_pod_states_a_nine_foot_two_ground_storey() -> None:
    # 2026-11-12 (rulings.yaml 2026-11-12-single-design-80x25-20ft): each
    # storey is an 8 ft wall and a 14 in truss, 9 ft 2 in; the 12 ft Steph
    # stated 2026-10-01 belongs to the archived pods.
    for design in load_catalog().active():
        assert design.ground_story_ft == pytest.approx(9 + 2 / 12, abs=1e-3), design.id
        assert design.ground_story_ft <= 9 + 2 / 12, design.id
        assert any("2026-11-12" in a and "ground_story_ft" in a for a in design.assumptions), design.id


def test_the_screened_pod_misses_tigard_tmus_twelve_foot_first_storey() -> None:
    """The false GREEN the 2026-11-12 height change could have bought:
    Tigard TMU's "First story 12 feet (min.)" passed the 12 ft ground storey
    and must now miss the 9 ft 2 in one."""
    (screened,) = load_catalog().active()
    result = run(rules(min_ground_story_ft=12), design=screened)

    assert check(result, "min_ground_story_ft").verdict is not Verdict.passes
    assert result.triage is not Triage.green
    assert _height_ok(screened, None, None, None, 12.0) is False


def test_the_screened_pod_misses_a_twenty_foot_floor_and_meets_nineteen() -> None:
    # 2026-11-12 (rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet):
    # tested on the 19 ft 1 in the pod measures, not its overall 20 ft.
    (screened,) = load_catalog().active()

    assert check(run(rules(min_building_height_ft=25), design=screened), "min_height_ft").verdict is not Verdict.passes
    assert check(run(rules(min_building_height_ft=20), design=screened), "min_height_ft").verdict is not Verdict.passes
    assert check(run(rules(min_building_height_ft=19), design=screened), "min_height_ft").verdict is Verdict.passes


def test_the_pod_meets_a_twelve_foot_first_storey() -> None:
    result = run(rules(min_ground_story_ft=12))

    assert check(result, "min_ground_story_ft").verdict is Verdict.passes
    assert result.triage is Triage.green


def test_a_first_storey_floor_above_the_pods_is_a_miss() -> None:
    """MU-CBD's 15 ft first storey in two downtown subareas is the shape."""
    result = run(rules(min_ground_story_ft=15))

    assert check(result, "min_ground_story_ft").verdict is not Verdict.passes
    assert result.triage is not Triage.green


def test_a_design_that_states_no_ground_storey_has_not_answered() -> None:
    """Unrun rather than passed: nothing stated is not twelve feet."""
    silent = DESIGN.model_copy(update={"ground_story_ft": None})
    result = run(rules(min_ground_story_ft=12), design=silent)

    assert check(result, "min_ground_story_ft") is None
    assert "min_ground_story_ft" in result.unchecked
    assert _height_ok(silent, None, None, None, 12.0) is False


def test_the_paper_answer_reads_the_ground_storey() -> None:
    assert _height_ok(DESIGN, None, None, None, 12.0) is True
    assert _height_ok(DESIGN, None, None, None, 15.0) is False


def test_the_ground_storey_floor_is_optional_and_screened() -> None:
    assert "min_ground_story_ft" in OPTIONAL_FIELDS
    assert "min_ground_story_ft" in CHECK_FIELD.values()


# --- the floor as the city measures it --------------------------------
#
# 2026-11-12 (rulings.yaml 2026-11-12-height-measured-per-city): "Different
# cities measure height differently. Our 8' walls will be secured to the slab
# and flooring will start on the slab." The pod is 18 ft 4 in of structure
# above the slab. The same day (2026-11-12-pod-height-19ft-1in-no-parapet):
# "Slab 8" above ground level", roofing "~1" thick", "no parapet for now" --
# 19 ft 1 in on flat ground. A code MINIMUM above 19 ft 1 in is missed the
# same way a 25 ft minimum is; the HEIGHT-AS-MEASURED hold remains only for a
# design that states no measured height. Maxima and everything else that
# grows with height stay on the overall 20 ft.

#: The four 20 ft floors on file, each now missed (they were YELLOW holds
#: under HEIGHT-AS-MEASURED before the slab, roofing and parapet were stated).
TWENTY_FOOT_FLOORS = [
    ("or/clackamas/tualatin", "MUC"),  # 57.300.txt#L19-L20; no stated method
    ("or/washington/tigard", "MU-CBD"),  # 18.650.070.txt#L20-L21; 18.40.040
    ("or/washington/_unincorporated", "TO:BUS"),  # 375-10.txt#L316-L319; 106-101.1
    ("or/clackamas/_unincorporated", "SCMU"),  # 1005.09.txt#L35
]

MEASURED = 19 + 1 / 12


def test_the_screened_pod_states_eighteen_foot_four_of_structure() -> None:
    for design in load_catalog().active():
        assert design.structure_height_ft == pytest.approx(18 + 4 / 12, abs=1e-3), design.id
        # A floor under what the building measures, so never rounded up.
        assert design.structure_height_ft <= 18 + 4 / 12, design.id
        assert design.structure_height_ft < design.height_ft, design.id
        assert any(
            "2026-11-12" in a and "structure_height_ft" in a for a in design.assumptions
        ), design.id


def test_the_screened_pod_measures_nineteen_foot_one() -> None:
    for design in load_catalog().active():
        assert design.slab_rise_in == 8, design.id
        assert design.roofing_in == 1, design.id
        assert design.parapet_in == 0, design.id
        assert design.measured_height_ft == pytest.approx(MEASURED, abs=1e-3), design.id
        # Tested against floors, so never rounded up.
        assert design.measured_height_ft <= MEASURED, design.id
        assert design.min_height_measure_ft == design.measured_height_ft, design.id
        # The ceiling side stays on the overall 20 ft.
        assert design.height_ft == 20, design.id
        assert any(
            "2026-11-12" in a and "measured_height_ft" in a for a in design.assumptions
        ), design.id


def test_a_measured_height_that_is_not_its_parts_is_refused() -> None:
    (screened,) = load_catalog().active()
    with pytest.raises(ValueError):
        type(screened).model_validate(
            {**screened.model_dump(), "measured_height_ft": 19.5}
        )


def test_a_twenty_foot_floor_is_missed_like_a_twenty_five_foot_one() -> None:
    """Same check, same verdict, same colour, same reasons as the 25 ft
    minimums (Milwaukie DMU, Oregon City WFDD, Troutdale MU-3, Hillsboro
    UC-*); no HEIGHT-AS-MEASURED hold."""
    (screened,) = load_catalog().active()
    twenty = run(rules(min_building_height_ft=20), design=screened)
    twenty_five = run(rules(min_building_height_ft=25), design=screened)

    assert check(twenty, "min_height_ft").verdict is not Verdict.passes
    assert check(twenty, "min_height_ft").verdict is check(twenty_five, "min_height_ft").verdict
    assert twenty.triage is twenty_five.triage
    assert twenty.triage is not Triage.green
    assert set(twenty.reasons) == set(twenty_five.reasons)
    assert CLOSER_LOOK_HEIGHT_AS_MEASURED not in twenty.reasons
    assert not [f for f in twenty.flags if f.code == "HEIGHT-AS-MEASURED"]
    assert height_floor_unshown(rules(min_building_height_ft=20), screened) is None
    assert _height_ok(screened, None, 20.0, None) is False


def test_a_floor_at_or_under_the_measured_height_stays_green() -> None:
    """A hypothetical 19 ft floor, and Estacada D's 17 ft."""
    (screened,) = load_catalog().active()
    for floor in (19, 17, 19.0833):
        result = run(rules(min_building_height_ft=floor), design=screened)

        assert check(result, "min_height_ft").verdict is Verdict.passes, floor
        assert result.triage is Triage.green, floor
        assert CLOSER_LOOK_HEIGHT_AS_MEASURED not in result.reasons, floor
        assert _height_ok(screened, None, float(floor), None) is True, floor


def test_the_ceiling_stays_on_the_overall_height() -> None:
    """A 19.5 ft maximum is missed: the pod is tested at 20 ft against a
    limit, the cautious side, though it measures 19 ft 1 in."""
    (screened,) = load_catalog().active()
    result = run(rules(max_height_ft=19.5), design=screened)

    assert check(result, "height_ft").verdict is not Verdict.passes
    assert _height_ok(screened, 19.5, None, None) is False


def test_no_floor_no_hold() -> None:
    (screened,) = load_catalog().active()
    assert height_floor_unshown(rules(), screened) is None


def test_a_design_that_states_no_measured_height_is_still_held() -> None:
    """The hold survives for a design that states a structure but no
    measured height: a floor above the structure and at or under the overall
    figure is not shown met."""
    structure_only = DESIGN.model_copy(update={"structure_height_ft": 24.0})
    assert height_floor_unshown(rules(min_building_height_ft=25), structure_only) == 25.0
    result = run(rules(min_building_height_ft=25), design=structure_only)
    assert result.triage is Triage.yellow
    assert CLOSER_LOOK_HEIGHT_AS_MEASURED in result.reasons
    (flag,) = [f for f in result.flags if f.code == "HEIGHT-AS-MEASURED"]
    assert flag.bounds == (pytest.approx(24.0), 25.0)


def test_a_design_that_states_no_structure_shows_no_floor_met() -> None:
    """Unstated is the conservative answer: the overall figure alone shows
    nothing about how a city measures it."""
    silent = DESIGN.model_copy(update={"structure_height_ft": None})
    assert height_floor_unshown(rules(min_building_height_ft=25), silent) == 25.0
    assert run(rules(min_building_height_ft=25), design=silent).triage is Triage.yellow


@pytest.mark.parametrize(("where", "zone"), TWENTY_FOOT_FLOORS)
def test_each_twenty_foot_floor_on_file_is_missed(where, zone) -> None:
    (screened,) = load_catalog().active()
    got = RuleSet(load_rules()).resolve(where, zone)

    assert got.get("min_building_height_ft") == 20
    assert height_floor_unshown(got, screened) is None
    assert screened.min_height_measure_ft < 20


def test_the_floors_between_the_measured_and_overall_heights_are_the_four() -> None:
    """Pinned: the floors in the band the old hold covered are exactly the
    four 20 ft floors, and each is now a miss."""
    (screened,) = load_catalog().active()
    band = {
        (name, code)
        for name, code, field, value, _quote in encoded()
        if field == "min_building_height_ft"
        and screened.structure_height_ft < value <= screened.height_ft
    }
    assert band == set(TWENTY_FOOT_FLOORS)
    for name, code in band:
        assert (name, code, "min_building_height_ft") in FLOORS_ABOVE_THE_POD
