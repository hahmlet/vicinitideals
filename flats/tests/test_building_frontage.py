"""The building's share of the street frontage (FOLLOWUPS 109).

Three codes ask a building to fill a share of the street it stands on:

* **Beaverton** 60.05.15.6.A: 60 percent of the Primary Frontage between the
  minimum and the maximum setback, 35 of a secondary one, the driveway's
  width off the frontage (CM-CS under B: 50 / 35, no band, so unmeasured).
* **Beaverton Downtown** Table 70.20.05.4.A S1-S2: 50 to 90 percent by a
  street type FLATS does not hold. Below 50 the pod fails on any street;
  between, the street type decides and the lot is held out of GREEN.
* **Washington County** 392-8 / 392-9.5: 50 percent within the 20-foot
  maximum setback, on every frontage of a corner lot and one of a through
  lot.

And **King City** 16.114.060 C.4: each dwelling's entrance within eight feet
of the longest street-facing wall, facing the street -- held as
``orientation_constraint: axis_required``, as Gresham 7.0420(J)(1) is.

One pod fills at most its own width of a street, so on a wide lot the share
is a measured standard the pod fails: RED (Steph 2026-10-14) -- unless
enough pods to fill it could stand side by side along that street, which is
YELLOW with FRONTAGE-MORE-BUILDINGS (Steph 2026-10-21, rulings.yaml
2026-10-21-wide-lot-frontage-more-pods). Unmeasured is never GREEN.

Each share is measured on what the code measures it on (rulings.yaml
2026-10-21-frontage-share-measured-as-coded): every code here says site or
development, so both forms are measured on the original lot
(``building_frontage_basis: site``); a code that measured each lot would
hold the townhouse form out of GREEN.
"""

from __future__ import annotations

import pytest
from shapely.geometry import box

from flats.designs.model import Plat
from flats.fit.frontage import building_runs
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.score.paper import drive_at_street
from flats.score.screen import (
    BUILDING_FRONTAGE,
    BUILDING_OTHER_SHARE,
    BUILDING_SHARE,
    CHECK_FIELD,
    DEFAULT_BUILDING_SEPARATION_FT,
    FRONTAGE_STREET,
    MORE_BUILDINGS,
    screen,
)
from flats.score.slack import Verdict
from flats.tests.test_frontage_caps import quoted
from flats.tests.test_round2_rulings import (
    DESIGN,
    LOT,
    SS,
    F,
    R,
    S,
    _edges,
    check,
    facts,
    fit,
    rules,
    run,
)

pytestmark = pytest.mark.unit

BEAVERTON = "or/washington/beaverton"
GRESHAM = "or/multnomah/gresham"
WASHCO = "or/washington/_unincorporated"
KING_CITY = "or/washington/king-city"
BEAVERTON_605 = ("CM-HDR", "NS", "CS", "CC", "GC", "RC-E", "TC-MU", "TC-HDR", "SC-MU", "SC-HDR", "SC-S")
DOWNTOWN = ("RC-BC", "RC-OT", "RC-MU", "RC-DT")

#: A 60 percent share in a 16-foot band, Beaverton's 60.05 shape.
SHARE = {"building_frontage_min_pct": 60, "setback_front_max_ft": 16}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- the measure ------------------------------------------------------------


def test_the_building_fills_the_feet_it_stands_in_front_of_within_the_band() -> None:
    interior = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0])
    near = box(4, 10, 60, 46)
    ((pct, net),) = building_runs(LOT, interior, near, 16.0)
    assert net == pytest.approx(80.0)
    assert pct == pytest.approx(100.0 * 56 / 80, abs=2.0)
    # Set back past the band, it fills nothing.
    far = box(4, 20, 60, 56)
    assert building_runs(LOT, interior, far, 16.0)[0][0] == pytest.approx(0.0)


def test_the_driveway_comes_off_the_frontage_where_the_code_takes_it() -> None:
    interior = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0])
    near = box(4, 10, 60, 46)
    lane = box(62, 0, 76, 120)
    ((pct, net),) = building_runs(LOT, interior, near, 16.0, lane=lane)
    assert net == pytest.approx(66.0, abs=2.0)
    assert pct == pytest.approx(100.0 * 56 / 66, abs=2.0)


# --- the check --------------------------------------------------------------


def test_the_check_is_named_for_its_field() -> None:
    assert CHECK_FIELD[BUILDING_SHARE] == "building_frontage_min_pct"
    assert CHECK_FIELD[BUILDING_OTHER_SHARE] == "building_frontage_other_pct"


def test_a_frontage_one_pod_cannot_fill_and_two_cannot_stand_on_is_red() -> None:
    # 56 ft of pod over 100 ft of street is 56 percent, under 60; even two
    # pods end-on need 36 + 10 + 36 ft and a 2 ft wider drive than the gap,
    # 84 ft, and 10 ft side yards leave 80.
    got = run(facts(street_lines_ft=(100.0,)), rules(**SHARE, setback_side_ft=10))
    assert check(got, BUILDING_SHARE).verdict is not Verdict.passes
    assert got.colour is Colour.red
    assert "FRONTAGE-MORE-BUILDINGS" not in codes(got)


def test_a_street_more_pods_could_fill_is_yellow_with_the_flag() -> None:
    # 200 ft: one pod is 28 percent; three side by side (168 ft built, two
    # 10 ft gaps) are 84 and stand in 188 ft. Steph 2026-10-21: yellow.
    got = run(facts(street_lines_ft=(200.0,)), rules(**SHARE))
    assert check(got, BUILDING_SHARE) is None
    assert BUILDING_SHARE in got.unchecked
    assert got.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(got)
    # The yards and the zone's own separation count: with 10 ft side yards
    # and 30 ft between buildings, a 140 ft street less its yards (120)
    # holds two pods end-on (36 + 30 + 36) but they fill 51 percent, and one
    # side-on beside one end-on (56 + 30 + 36 = 122) does not stand. RED.
    tight = rules(**SHARE, setback_side_ft=10, min_building_separation_ft=30)
    assert run(facts(street_lines_ft=(140.0,)), tight).colour is Colour.red
    # With the default gap, 130 less its yards (110) holds one side-on and
    # one end-on (56 + 10 + 36 + 2 = 104), 71 percent: YELLOW.
    yards = rules(**SHARE, setback_side_ft=10)
    assert run(facts(street_lines_ft=(130.0,)), yards).colour is Colour.yellow
    assert DEFAULT_BUILDING_SEPARATION_FT == 10.0
    assert MORE_BUILDINGS != BUILDING_FRONTAGE


def test_pods_may_stand_end_on_where_side_on_they_do_not() -> None:
    # Gresham's shape, 50 percent of a 126 ft street inside 5 ft side yards
    # (116 ft). Two pods side-on (56 + 10 + 56 + 2 = 124) do not stand, but
    # one side-on beside one end-on (104) does and fills 73 percent: YELLOW.
    half = {"building_frontage_min_pct": 50, "setback_front_max_ft": 16, "setback_side_ft": 5}
    got = run(facts(street_lines_ft=(126.0,)), rules(**half))
    assert got.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(got)
    # With 30 ft between buildings only two end-on stand (36 + 30 + 36 =
    # 102): 57 percent, still past 50.
    wide_gap = run(facts(street_lines_ft=(126.0,)), rules(**half, min_building_separation_ft=30))
    assert wide_gap.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(wide_gap)
    # And at 50 ft between them (122) none do: RED.
    no_room = run(facts(street_lines_ft=(126.0,)), rules(**half, min_building_separation_ft=50))
    assert no_room.colour is Colour.red


def test_a_drawn_share_that_clears_is_green_and_unmeasured_is_not() -> None:
    passed = run(facts(street_lines_ft=(80.0,), building_frontage_pct=(70.0,)), rules(**SHARE))
    assert check(passed, BUILDING_SHARE).verdict is Verdict.passes
    assert passed.colour is Colour.green
    unmeasured = run(facts(street_lines_ft=(80.0,)), rules(**SHARE))
    assert check(unmeasured, BUILDING_SHARE) is None
    assert BUILDING_SHARE in unmeasured.unchecked
    assert unmeasured.colour is not Colour.green
    assert "MEASURE-BUILDING-FRONTAGE" in codes(unmeasured)
    # Drawn short where turning the pod would clear: held, not failed.
    short = run(facts(street_lines_ft=(80.0,), building_frontage_pct=(45.0,)), rules(**SHARE))
    assert short.colour is Colour.yellow
    assert "MEASURE-BUILDING-FRONTAGE" in codes(short)


def test_no_band_and_no_street_are_unmeasured() -> None:
    no_band = run(facts(street_lines_ft=(80.0,), building_frontage_pct=(70.0,)), rules(building_frontage_min_pct=50))
    assert BUILDING_SHARE in no_band.unchecked
    assert no_band.colour is not Colour.green
    no_street = run(facts(), rules(**SHARE))
    assert BUILDING_SHARE in no_street.unchecked
    assert no_street.colour is not Colour.green


def test_the_driveway_off_the_frontage_saves_a_lot_it_would_fail() -> None:
    lane = drive_at_street(DESIGN, rules(**SHARE))
    assert lane and lane > 0
    # Just wide enough that the pod's 56 ft misses 60 percent of the whole
    # street but clears it once the drive is taken off; 10 ft side yards
    # leave no room for a second pod.
    line = 56 / 0.6 + lane / 2
    plain = run(facts(street_lines_ft=(line,)), rules(**SHARE, setback_side_ft=10))
    assert plain.colour is Colour.red
    less = run(
        facts(street_lines_ft=(line,)), rules(**SHARE, setback_side_ft=10, building_frontage_less_drive=True)
    )
    assert less.colour is not Colour.red
    assert check(less, BUILDING_SHARE) is None


def test_a_plaza_the_plan_does_not_draw_saves_a_lot_from_red_never_to_green() -> None:
    # 56 ft over 100 ft is 56 percent, and 20 ft side yards leave no room
    # for a second pod; with a fifth of the frontage off as a plaza (80 ft
    # left) it is 70: the pod might meet it, so not RED.
    plain = run(facts(street_lines_ft=(100.0,)), rules(**SHARE, setback_side_ft=20))
    assert plain.colour is Colour.red
    plaza = {**SHARE, "building_frontage_plaza_pct": 20, "setback_side_ft": 20}
    saved = run(facts(street_lines_ft=(100.0,), building_frontage_pct=(56.0,)), rules(**plaza))
    assert saved.colour is Colour.yellow
    assert check(saved, BUILDING_SHARE) is None
    # Past what a plaza can take off (120 less 24: 58 percent) and too short
    # for a second pod (80 ft inside the yards), RED.
    assert run(facts(street_lines_ft=(120.0,)), rules(**plaza)).colour is Colour.red


def test_a_share_by_street_type_fails_below_the_least_and_holds_between() -> None:
    banded = {"building_frontage_min_pct": 90, "building_frontage_min_pct_least": 50, "setback_front_max_ft": 20}
    # 56 over 115 is 49 percent: under 50, whatever the street, and inside
    # 20 ft side yards (75 ft) not even two pods end-on (84) stand.
    assert run(facts(street_lines_ft=(115.0,)), rules(**banded, setback_side_ft=20)).colour is Colour.red
    # 130: two pods fill 86 percent of it, past even the 50; a second
    # building, not a miss.
    two = run(facts(street_lines_ft=(130.0,)), rules(**banded))
    assert two.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(two)
    # 56 over 100 is 56 percent: a Major Street's 50 passes, a Local's 75 not.
    between = run(facts(street_lines_ft=(100.0,), building_frontage_pct=(56.0,)), rules(**banded))
    assert between.colour is Colour.yellow
    assert "MEASURE-FRONTAGE-STREET" in codes(between)
    assert FRONTAGE_STREET != BUILDING_FRONTAGE


def test_a_corner_lot_owes_the_other_street_and_a_through_lot_one() -> None:
    corner = {**SHARE, "building_frontage_other_pct": 35}
    # The width on the 80-ft street (70 percent) leaves the 36-ft depth on a
    # 110-ft one (33 percent); the depth on the 80 (45) misses 60 itself.
    # Even a second pod end-on along the 110 (36 + 10 + 36 + 2 = 84 ft)
    # cannot stand inside 15 ft yards (80 ft): RED.
    got = run(facts(street_lines_ft=(80.0, 110.0), corner=True), rules(**corner, setback_side_ft=15))
    assert got.colour is Colour.red
    # On a 200-ft side street it can: a second building, YELLOW.
    more = run(facts(street_lines_ft=(80.0, 200.0), corner=True), rules(**corner))
    assert more.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(more)
    # A through lot that owes one street: the near street alone decides.
    through = {**corner, "building_frontage_through_one": True}
    one = run(facts(street_lines_ft=(80.0, 200.0)), rules(**through))
    assert one.colour is not Colour.red
    assert one.colour is not Colour.green  # GREEN would need both drawn
    # A street-type share states no floor on the other street: never RED on it.
    banded = {**SHARE, "building_frontage_min_pct": 90, "building_frontage_min_pct_least": 50,
              "building_frontage_other_pct": 70}
    held = run(facts(street_lines_ft=(80.0, 200.0), corner=True), rules(**banded))
    assert held.colour is not Colour.red


def test_a_share_measured_per_lot_holds_the_townhouse_form_and_not_the_plex() -> None:
    # Measured on each lot, the townhouse form's end lots carry the long
    # street line: nothing measures that, so it is held, never passed on the
    # original lot's share. The one-lot form is measured as before.
    split = DESIGN.model_copy(update={"plat": Plat.unit_lots})
    per_lot = rules(**SHARE, building_frontage_basis="lot")
    lot = facts(street_lines_ft=(80.0,), building_frontage_pct=(70.0,))

    def under(design):
        return screen(
            per_lot, lot, design, fit(),
            policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}), relief=relief.load_policy(),
        )

    town = under(split)
    assert BUILDING_SHARE in town.unchecked
    assert "MEASURE-BUILDING-FRONTAGE" in codes(town)
    assert town.colour is not Colour.green
    plex = under(DESIGN)
    assert check(plex, BUILDING_SHARE).verdict is Verdict.passes
    # `site` is today's reading for both forms.
    site = rules(**SHARE, building_frontage_basis="site")
    got = screen(
        site, lot, split, fit(),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}), relief=relief.load_policy(),
    )
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes


# --- the main street of a corner lot (Steph 2026-10-22, GDC 3.0100) ---------

#: Gresham's shape: half the frontage inside a 20 ft maximum setback, the
#: primary street the one with the highest class.
MAIN = {"building_frontage_min_pct": 50, "setback_front_max_ft": 20, "building_frontage_corner": "highest_class"}


def test_the_main_street_filled_passes_whatever_the_side_street_holds() -> None:
    # 56 ft on the 80 ft arterial is 70 percent; the 150 ft local holds 24.
    lot = facts(street_lines_ft=(80.0, 150.0), building_frontage_pct=(70.0, 24.0), corner=True,
                street_line_ranks=(4, 0))
    got = run(lot, rules(**MAIN))
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    assert "MEASURE-FRONTAGE-STREET" not in codes(got)
    # Before the ruling every street owed the share: held on which street.
    every = run(lot, rules(building_frontage_min_pct=50, setback_front_max_ft=20))
    assert check(every, BUILDING_SHARE) is None
    assert "MEASURE-FRONTAGE-STREET" in codes(every)


def test_only_the_quieter_street_filled_is_red() -> None:
    # The arterial is 120 ft: one pod fills 47 percent, and inside 20 ft
    # side yards (80 ft) not even two end-on (84) stand. The 80 ft local
    # the pod fills does not count.
    lot = facts(street_lines_ft=(120.0, 80.0), building_frontage_pct=(30.0, 70.0), corner=True,
                street_line_ranks=(5, 0))
    got = run(lot, rules(**MAIN, setback_side_ft=20))
    assert check(got, BUILDING_SHARE).verdict is not Verdict.passes
    assert got.colour is Colour.red
    # Read on every street, the local saved it from RED.
    every = run(lot, rules(building_frontage_min_pct=50, setback_front_max_ft=20, setback_side_ft=20))
    assert every.colour is not Colour.red
    # Where more pods would fill the arterial: YELLOW on more buildings.
    long = facts(street_lines_ft=(200.0, 80.0), corner=True, street_line_ranks=(5, 0))
    more = run(long, rules(**MAIN))
    assert more.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(more)
    # The drawn plan short on the arterial the pod could fill turned: held.
    turned = facts(street_lines_ft=(80.0, 150.0), building_frontage_pct=(45.0, 37.0), corner=True,
                   street_line_ranks=(4, 0))
    held = run(turned, rules(**MAIN))
    assert check(held, BUILDING_SHARE) is None
    assert "MEASURE-BUILDING-FRONTAGE" in codes(held)


def test_two_streets_of_one_measured_class_leave_the_pick_to_the_applicant() -> None:
    # 3.0100: "When two streets have the same classification, the applicant
    # shall identify the primary street frontage." Either street filled.
    for lines, drawn in (((80.0, 150.0), (70.0, 24.0)), ((150.0, 80.0), (24.0, 70.0))):
        lot = facts(street_lines_ft=lines, building_frontage_pct=drawn, corner=True, street_line_ranks=(2, 2))
        got = run(lot, rules(**MAIN))
        assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    # Neither filled: held, the pod could fill the 80 ft street turned.
    short = facts(street_lines_ft=(80.0, 150.0), building_frontage_pct=(45.0, 24.0), corner=True,
                  street_line_ranks=(2, 2))
    assert check(run(short, rules(**MAIN)), BUILDING_SHARE) is None


def test_an_unread_street_class_holds_the_lot_on_which_street() -> None:
    lot = dict(street_lines_ft=(80.0, 150.0), building_frontage_pct=(70.0, 24.0), corner=True)
    for ranks in ((4, None), (None, None), (), (4,)):
        got = run(facts(**lot, street_line_ranks=ranks), rules(**MAIN))
        assert check(got, BUILDING_SHARE) is None, ranks
        assert got.colour is not Colour.green
        assert "MEASURE-FRONTAGE-STREET" in codes(got)
    # A primary named by street type (Gresham Downtown, Map 4.1140) is not
    # held, ranks or no.
    typed = run(facts(**lot, street_line_ranks=(4, 0)), rules(**{**MAIN, "building_frontage_corner": "street_type"}))
    assert "MEASURE-FRONTAGE-STREET" in codes(typed)
    # Only on a corner or a through lot: two streets the lot is not read as
    # either (a bend, three streets unread) are not named by class.
    neither = run(facts(street_lines_ft=(80.0, 80.0), building_frontage_pct=(70.0, 24.0),
                        street_line_ranks=(4, 0)), rules(**MAIN))
    assert check(neither, BUILDING_SHARE) is None


def test_a_through_lot_owes_the_share_on_its_main_street_alone() -> None:
    """front-max-l8, Steph 2026-12-10 (first a coordinator call), 2026-12-10-gresham-through-frontage-main-street:
    GDC 3.0100's Primary Street is not a corner rule, so a through lot owes
    7.0420(J)(1)(a)'s half on its highest-classed end, as Steph's "main
    street only" has a corner owe it."""
    lot = dict(street_lines_ft=(80.0, 80.0), through_lot=True)
    main = run(facts(**lot, building_frontage_pct=(70.0, 24.0), street_line_ranks=(4, 0)), rules(**MAIN))
    assert check(main, BUILDING_SHARE).verdict is Verdict.passes
    assert "MEASURE-FRONTAGE-STREET" not in codes(main)
    # Filled only on the quieter end: not the primary, so no pass.
    quiet = run(facts(**lot, building_frontage_pct=(24.0, 70.0), street_line_ranks=(4, 0)), rules(**MAIN))
    assert quiet.colour is not Colour.green
    # A tie leaves the pick to the applicant: either end filled passes.
    tie = run(facts(**lot, building_frontage_pct=(24.0, 70.0), street_line_ranks=(2, 2)), rules(**MAIN))
    assert check(tie, BUILDING_SHARE).verdict is Verdict.passes
    # An unranked end keeps the lot held, as on a corner.
    unread = run(facts(**lot, building_frontage_pct=(70.0, 24.0), street_line_ranks=(4, None)), rules(**MAIN))
    assert check(unread, BUILDING_SHARE) is None
    assert "MEASURE-FRONTAGE-STREET" in codes(unread)


def _ranked(lot, *ranks):
    import dataclasses

    it = iter(ranks)
    return dataclasses.replace(lot, edges=tuple(
        dataclasses.replace(e, street_rank=next(it)) if e.cls in (F, SS) else e for e in lot.edges
    ))


def test_a_street_carries_a_class_only_where_its_lines_agree_on_most_of_it() -> None:
    from flats.ingest.quadfit import street_line_ranks, street_lines_ft

    corner = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0, 90.0])
    assert street_line_ranks(None) == ()
    got = _ranked(corner, 4, 0)
    assert len(street_line_ranks(got)) == len(street_lines_ft(got)) == 2
    # The rank rides with its own street, chain for chain.
    assert dict(zip(street_lines_ft(got), street_line_ranks(got))) == {80.0: 4, 120.0: 0}
    assert set(street_line_ranks(_ranked(corner, 4, None))) == {4, None}
    assert street_line_ranks(corner) == (None, None)
    # The front in two pieces read 4 and 2: no one class.
    pieces = _edges([(0, 0, 40, 0, F), (40, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R),
                     (0, 120, 0, 0, S)], [0.0, 90.0])
    split = dict(zip(street_lines_ft(pieces), street_line_ranks(_ranked(pieces, 4, 2, 0))))
    assert split == {80.0: None, 120.0: 0}
    # A short chord unread (an eighth of the street) does not unseat it.
    chord = _edges([(0, 0, 70, 0, F), (70, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R),
                    (0, 120, 0, 0, S)], [0.0, 90.0])
    assert dict(zip(street_lines_ft(chord), street_line_ranks(_ranked(chord, 4, None, 0)))) == {80.0: 4, 120.0: 0}
    # Half of it unread does.
    assert dict(zip(street_lines_ft(pieces), street_line_ranks(_ranked(pieces, 4, None, 0))))[80.0] is None




# --- the corpus -------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


@pytest.mark.parametrize("zone", BEAVERTON_605)
def test_beavertons_mixed_use_zones_ask_sixty_and_thirty_five(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(BEAVERTON, zone).values
    assert got["building_frontage_min_pct"].value == 60
    assert got["building_frontage_other_pct"].value == 35
    assert got["building_frontage_less_drive"].value is True
    assert got["building_frontage_plaza_pct"].value == 20
    assert "Plazas up to 20 percent" in quoted(got["building_frontage_plaza_pct"].prov.quote)
    assert got["setback_front_max_ft"].value is not None
    text = quoted(got["building_frontage_min_pct"].prov.quote)
    assert "60 percent" in text and "Primary Frontage" in text


def test_cm_cs_asks_fifty_with_no_band(corpus: RuleSet) -> None:
    got = corpus.resolve(BEAVERTON, "CM-CS").values
    assert got["building_frontage_min_pct"].value == 50
    assert got["building_frontage_plaza_pct"].value == 20
    assert "CM-CS" in quoted(got["building_frontage_min_pct"].prov.quote)


@pytest.mark.parametrize("zone", DOWNTOWN)
def test_downtown_asks_fifty_to_ninety_by_street_type(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(BEAVERTON, zone).values
    assert got["building_frontage_min_pct"].value == 90
    assert got["building_frontage_min_pct_least"].value == 50
    assert got["building_frontage_other_pct"].value == 70
    assert "building_frontage_other_pct_least" not in got
    assert "building_frontage_plaza_pct" not in got
    assert got["building_frontage_less_drive"].value is True
    text = quoted(got["building_frontage_min_pct"].prov.quote)
    assert "90 percent" in text and "50 percent" in text


@pytest.mark.parametrize("zone", ("NMU", "CCMU"))
def test_washington_county_asks_half_of_every_corner_frontage(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(WASHCO, zone).values
    assert got["building_frontage_min_pct"].value == 50
    assert got["building_frontage_other_pct"].value == 50
    assert got["building_frontage_through_one"].value is True
    assert got["setback_front_max_ft"].value == 20
    assert "building_frontage_less_drive" not in got
    assert "50%" in quoted(got["building_frontage_min_pct"].prov.quote)


@pytest.mark.parametrize(
    ("layer", "zone"),
    [(BEAVERTON, z) for z in (*BEAVERTON_605, "CM-CS", *DOWNTOWN)]
    + [(WASHCO, "NMU"), (WASHCO, "CCMU")]
    + [(GRESHAM, z) for z in ("MDR-12", "MDR-24", "OFR", "CMF", "CMU", "SC", "SC-RJ", "DRL-1", "DRL-2")],
)
def test_every_share_is_measured_on_the_site(corpus: RuleSet, layer: str, zone: str) -> None:
    # Steph 2026-10-21, measured as coded: every code here says site (or
    # development, or parcel) -- the original lot -- and quotes the
    # definition that makes the townhouse form's four lots one site.
    got = corpus.resolve(layer, zone).values["building_frontage_basis"]
    assert got.value == "site"
    text = quoted(got.prov.quote)
    assert "Site" in text or "Lot" in text


@pytest.mark.parametrize("zone", ("MDR-12", "MDR-24", "OFR", "CMF", "CMU"))
def test_gresham_measures_the_plex_share_and_only_rockwood_asks_it_of_townhouses(
    corpus: RuleSet, zone: str
) -> None:
    plex = corpus.resolve(GRESHAM, zone)
    assert plex.get("building_frontage_min_pct") == 50
    assert plex.get("building_frontage_less_drive") is False
    assert plex.get("orientation_constraint") == "axis_required"
    assert "plexes" in quoted(plex.values["building_frontage_min_pct"].prov.quote)
    # 7.0420(J)(1) names plexes; 7.0431, the townhouse chapter, no share.
    town = corpus.resolve(GRESHAM, zone, ("unit_lots",))
    assert town.get("building_frontage_min_pct") is None
    assert "building_frontage_min_pct" in town.exempted
    assert town.get("orientation_constraint") == "entrance_only"
    # Inside Rockwood 7.0512(A)(2) S2 names townhouses, and takes the drive off.
    rock = corpus.resolve(GRESHAM, zone, ("unit_lots", "rockwood_design_district"))
    assert rock.get("building_frontage_min_pct") == 50
    assert rock.get("building_frontage_less_drive") is True
    assert rock.get("orientation_constraint") == "axis_required"
    assert "townhouse" in quoted(rock.values["building_frontage_min_pct"].prov.quote)


# RTC joined 2026-11-09: its townhouse exemption rested on 7.0431, which
# does not list it either (FOLLOWUPS 112 page-check finding).
@pytest.mark.parametrize("zone", ("SC", "SC-RJ", "RTC"))
def test_gresham_station_centers_keep_the_share_on_both_forms(corpus: RuleSet, zone: str) -> None:
    # Not in 7.0431's list: the townhouse form keeps the share everywhere.
    town = corpus.resolve(GRESHAM, zone, ("unit_lots",))
    assert town.get("building_frontage_min_pct") == 50
    assert town.get("orientation_constraint") == "axis_required"


@pytest.mark.parametrize("zone", ("DRL-1", "DRL-2"))
def test_gresham_downtown_townhouses_owe_no_share(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(GRESHAM, zone).get("building_frontage_min_pct") == 50
    town = corpus.resolve(GRESHAM, zone, ("unit_lots",))
    assert town.get("building_frontage_min_pct") is None
    assert town.get("orientation_constraint") == "entrance_only"


@pytest.mark.parametrize("zone", ("DRL-1", "DRL-2"))
@pytest.mark.parametrize("levers", ((), ("unit_lots",)))
def test_gresham_downtown_houses_stand_within_20_ft_of_the_street(corpus: RuleSet, zone: str, levers) -> None:
    """FOLLOWUPS 523: the row naming the plex, and the townhouse in these two
    districts, prints a front maximum on Downtown Local streets."""
    got = corpus.resolve(GRESHAM, zone, levers)
    assert got.get("setback_front_max_ft") == 20
    assert got.get("setback_front_max_streets") == "front"
    text = quoted(got.values["setback_front_max_ft"].prov.quote)
    assert "Downtown" in text and "quadplex" in text and "Maximum" in text


@pytest.mark.parametrize("zone", ("MDR-12", "MDR-24", "OFR", "CMF", "CMU", "SC", "SC-RJ"))
def test_gresham_names_the_corner_primary_by_class_on_both_forms(corpus: RuleSet, zone: str) -> None:
    for levers in ((), ("unit_lots",), ("rockwood_design_district",), ("unit_lots", "rockwood_design_district")):
        got = corpus.resolve(GRESHAM, zone, levers)
        assert got.get("building_frontage_corner") == "highest_class", levers
        text = quoted(got.values["building_frontage_corner"].prov.quote)
        assert "highest classification" in text
        assert "same classification" in text


@pytest.mark.parametrize("zone", ("DRL-1", "DRL-2"))
def test_gresham_downtown_names_its_primary_by_street_type(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(GRESHAM, zone).get("building_frontage_corner") == "street_type"


@pytest.mark.parametrize("zone", ("KTTC", "KTBB", "KTC", "KTRC"))
def test_king_city_turns_the_entrances_to_the_street(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(KING_CITY, zone).values
    assert got["orientation_constraint"].value == "axis_required"
    assert "eight feet" in quoted(got["orientation_constraint"].prov.quote).lower()


# --- the bridge -------------------------------------------------------------


def _beaverton_lot(corpus: RuleSet, width: float):
    import json

    import shapely

    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.tests.test_fire import X0, Y0, bridge_row

    depth = 120.0
    edges = [
        [X0, Y0, X0 + width, Y0, "F"],
        [X0 + width, Y0, X0 + width, Y0 + depth, "S"],
        [X0 + width, Y0 + depth, X0, Y0 + depth, "R"],
        [X0, Y0 + depth, X0, Y0, "S"],
    ]
    row = bridge_row(
        jurisdiction="beaverton",
        zone="NS",
        edges_json=json.dumps(edges),
        frontage_ft=width,
        lot_width_ft=width,
        area_sqft=width * depth,
        wkb=shapely.to_wkb(box(X0 + 5, Y0 + 10, X0 + width - 5, Y0 + depth - 5)),
        lot_wkb=shapely.to_wkb(box(X0, Y0, X0 + width, Y0 + depth)),
    )
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        lot, [DESIGN], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0
    )
    return s


def test_the_bridge_measures_the_drawn_share_and_holds_a_wide_lot(corpus: RuleSet) -> None:
    narrow = _beaverton_lot(corpus, 80.0)
    assert narrow.facts.street_lines_ft == pytest.approx((80.0,))
    drawn = narrow.facts.building_frontage_pct
    assert drawn is not None and drawn[0] >= 60.0
    assert check(narrow.screening, BUILDING_SHARE).verdict is Verdict.passes
    # 160 ft: one pod cannot fill 60 percent of it, two side by side can.
    wide = _beaverton_lot(corpus, 160.0)
    assert check(wide.screening, BUILDING_SHARE) is None
    assert "FRONTAGE-MORE-BUILDINGS" in codes(wide.screening)
    assert wide.screening.colour is not Colour.green


# --- the grid: a share counted at the minimum is unanswered (FOLLOWUPS 195) --


def test_the_least_takes_a_look_off_where_the_building_starts_or_stops() -> None:
    from flats.fit.frontage import building_runs_bounded

    interior = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0])
    near = box(4, 10, 60, 46)
    ((pct, net, least),) = building_runs_bounded(LOT, interior, near, 16.0)
    assert (pct, net) == building_runs(LOT, interior, near, 16.0)[0]
    # The building starts and stops along the 80 ft line (80 looks): two
    # looks of doubt, never more than the count.
    assert least == pytest.approx(pct - 2 * 100.0 / 80)
    # Seen along the whole line: no edge, no doubt.
    whole = box(0, 10, 80, 46)
    ((all_pct, _, all_least),) = building_runs_bounded(LOT, interior, whole, 16.0)
    assert all_least == all_pct == pytest.approx(100.0)
    # The driveway crossing's ends widen the net frontage the least is read on.
    lane = box(62, 0, 76, 120)
    ((lane_pct, _, lane_least),) = building_runs_bounded(LOT, interior, near, 16.0, lane=lane)
    assert lane_least < lane_pct


def test_a_share_counted_at_the_minimum_is_held_not_passed() -> None:
    # Gresham 1S3E17BA -02700 / 1S3E06AD -08700: 50.0 counted against 50.
    half = {"building_frontage_min_pct": 50, "setback_front_max_ft": 16, "setback_side_ft": 30}
    at = run(
        facts(street_lines_ft=(90.0,), building_frontage_pct=(62.0,), building_frontage_least_pct=(48.9,)),
        rules(**{**half, "building_frontage_min_pct": 62}),
    )
    share = check(at, BUILDING_SHARE)
    assert share.verdict is Verdict.tolerated
    assert share.tolerance == pytest.approx(62.0 - 48.9)
    assert at.colour is Colour.yellow
    assert "MEASURE-TOLERANCE" in codes(at)
    # The least clears too: GREEN as before.
    clear = run(
        facts(street_lines_ft=(90.0,), building_frontage_pct=(64.0,), building_frontage_least_pct=(62.5,)),
        rules(**{**half, "building_frontage_min_pct": 62}),
    )
    assert check(clear, BUILDING_SHARE).verdict is Verdict.passes
    assert clear.colour is Colour.green
    # Nobody measured the least: the count alone, as before the fix.
    old = run(
        facts(street_lines_ft=(90.0,), building_frontage_pct=(62.0,)),
        rules(**{**half, "building_frontage_min_pct": 62}),
    )
    assert check(old, BUILDING_SHARE).verdict is Verdict.passes


# --- a main street cut in two by a neighbour's notch (rel19-fix) ------------


def test_a_street_cut_by_a_notch_lot_is_measured_whole() -> None:
    """rel19 false GREEN, Gresham 1N3E31DD01800: Burnside meets the lot in
    two pieces (128.7 and 91.3 ft) either side of a notch lot, and the
    building's share was read on one piece (62.8%) where GDC 7.0420(J)(1)(a)
    counts "the site's frontage" (about 36% of 220 ft). On a corner lot
    :func:`street_chains` keeps the two runs apart; the building's share is
    summed over both."""
    from shapely.geometry import Polygon

    from flats.fit.frontage import building_runs_bounded, same_street_groups, street_chains

    ring = [
        (0, 0, 90, 0, F), (90, 0, 90, 40, S), (90, 40, 130, 40, R), (130, 40, 130, 0, S),
        (130, 0, 220, 0, F), (220, 0, 220, 150, SS), (220, 150, 0, 150, R), (0, 150, 0, 0, S),
    ]
    edges = _edges(ring, [0.0, 90.0])
    lot = Polygon([(x1, y1) for x1, y1, *_ in ring])
    chains = street_chains(edges)
    assert len(chains) == 3  # two pieces of the front street, and the side street
    groups = same_street_groups(chains)
    front = [k for k, c in enumerate(chains) if c[0].cls is F]
    assert sorted(groups[front[0]]) == sorted(front)
    # The building fills 80 of the second piece's 90 ft: 89% of that piece,
    # 80 of 180 ft of the street.
    building = box(135, 6, 215, 31)
    shares = building_runs_bounded(lot, edges, building, 16.0)
    for k in front:
        assert shares[k][0] == pytest.approx(100.0 * 80 / 180, abs=1.5)
    # The side street stays its own street.
    (side,) = [k for k in range(len(chains)) if k not in front]
    assert groups[side] == [side]


def test_a_through_lots_two_ends_stay_two_streets() -> None:
    from flats.fit.frontage import same_street_groups, street_chains

    through = _edges(
        [(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, F), (0, 120, 0, 0, S)], [0.0]
    )
    chains = street_chains(through)
    assert len(chains) == 2
    assert same_street_groups(chains) == [[0], [1]]


# --- the line the widened street leaves (FOLLOWUPS 337) -----------------------


def _with_strip(edges, strips):
    import dataclasses

    return dataclasses.replace(
        edges,
        edges=tuple(
            dataclasses.replace(e, dedication_ft=strips.get(i, 0.0)) for i, e in enumerate(edges.edges)
        ),
    )


INTERIOR = [(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, R), (0, 120, 0, 0, S)]


def test_the_band_runs_from_the_line_the_widened_street_leaves() -> None:
    street = _edges(INTERIOR, [0.0])
    # Milwaukie's band is 30 ft and the widened yard starts 32 ft back.
    building = box(4, 34, 60, 70)
    assert building_runs(LOT, street, building, 30.0)[0][0] == 0.0
    widened = _with_strip(street, {0: 12.0})
    assert building_runs(LOT, widened, building, 30.0)[0][0] == pytest.approx(70.0, abs=2.0)
    # Exactly the strip: a building past band and strip together is not counted.
    assert building_runs(LOT, widened, box(4, 43, 60, 79), 30.0)[0][0] == 0.0


def test_a_street_reaches_no_further_for_another_streets_strip() -> None:
    corner = _edges(
        [(0, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0, 90.0]
    )
    building = box(10, 25, 50, 105)  # 25 ft off the front, 30 ft off the side street
    front, side = building_runs(LOT, _with_strip(corner, {0: 12.0}), building, 16.0)
    assert front[0] == pytest.approx(50.0, abs=2.0)
    assert side[0] == 0.0


def test_a_lot_that_widens_behind_the_strip_counts_the_longer_line() -> None:
    from shapely.geometry import Polygon

    # 60 ft at the street, a foot wider each side for each two feet back: the
    # line 20 ft in is 80 ft long, so 36 ft of building is 45 percent, not 60.
    ring = [(0, 0, 60, 0, F), (60, 0, 110, 100, S), (110, 100, -50, 100, R), (-50, 100, 0, 0, S)]
    lot = Polygon([(x1, y1) for x1, y1, *_ in ring])
    street = _edges(ring, [0.0])
    building = box(12, 30, 48, 90)
    assert building_runs(lot, street, building, 35.0)[0][0] == pytest.approx(60.0, abs=2.0)
    assert building_runs(lot, _with_strip(street, {0: 20.0}), building, 16.0)[0][0] == pytest.approx(45.0, abs=2.0)


def test_only_a_line_the_yards_cut_carries_a_strip() -> None:
    from flats.fit.frontage import with_strips

    own = _edges(INTERIOR, [0.0])
    # The far line is a street only in the streets the plan is read against.
    named = _edges([INTERIOR[0], INTERIOR[1], (80, 120, 0, 120, F), INTERIOR[3]], [0.0])
    got = with_strips(named, _with_strip(own, {0: 12.0}))
    assert [e.dedication_ft for e in got.edges] == [12.0, 0.0, 0.0, 0.0]
    assert [e.cls for e in got.edges] == [e.cls for e in named.edges]


def test_the_share_takes_the_strip_only_off_yards_flats_cut(corpus: RuleSet) -> None:
    import dataclasses

    from flats.ingest.quadfit import _share_streets

    s = _beaverton_lot(corpus, 80.0)
    assert s.envelope is not None and s.lot.edges is not None
    lines = s.lot.edges
    ours = dataclasses.replace(s.envelope, source="flats")
    quadfits = dataclasses.replace(s.envelope, source="quadfit")
    widened = corpus.resolve("or/clackamas/milwaukie", "R-MD", ())
    # A line nobody measured gives up the whole distance to the centre line.
    front = next(i for i, e in enumerate(lines.edges) if e.cls is F)
    assert _share_streets(lines, s.lot, widened, ours).edges[front].dedication_ft > 0
    assert _share_streets(lines, s.lot, widened, quadfits) is lines
    assert _share_streets(lines, s.lot, widened, None) is lines
    # A code that states no widening takes no strip.
    kept = _share_streets(lines, s.lot, s.rules, ours)
    assert all(not e.dedication_ft for e in kept.edges)


def test_a_lot_that_bulges_past_its_street_line_is_looked_at_inward() -> None:
    from shapely.geometry import Polygon

    # A curved street: the lot goes 3 ft past the straight line at its middle,
    # so half a foot either side of the line is lot. In either ring direction
    # the building 20 ft in is seen, 23 ft from the true lot line.
    lot = Polygon([(0, 0), (20, -3), (60, -3), (80, 0), (80, 120), (0, 120)])
    building = box(10, 20, 70, 60)
    ways = [INTERIOR, [(x2, y2, x1, y1, c) for x1, y1, x2, y2, c in reversed(INTERIOR)]]
    for ring in ways:
        street = _edges(ring, [0.0])
        assert building_runs(lot, street, building, 25.0)[0][0] == pytest.approx(75.0, abs=2.0)
        # The bulge is lot: measured from the true line, 20 ft of band falls short.
        assert building_runs(lot, street, building, 21.0)[0][0] < 30.0


def test_a_lot_that_stops_short_of_its_street_line_is_looked_at_inward() -> None:
    from shapely.geometry import Polygon

    lot = Polygon([(0, 0), (20, 3), (60, 3), (80, 0), (80, 120), (0, 120)])
    building = box(10, 20, 70, 60)
    for ring in (INTERIOR, [(x2, y2, x1, y1, c) for x1, y1, x2, y2, c in reversed(INTERIOR)]):
        assert building_runs(lot, _edges(ring, [0.0]), building, 21.0)[0][0] == pytest.approx(75.0, abs=2.0)


def test_the_share_is_read_on_the_drawing_kept_even_where_no_step_moved_it(corpus: RuleSet) -> None:
    import dataclasses

    from flats.ingest.quadfit import moved_checked

    s = _beaverton_lot(corpus, 80.0)
    assert check(s.screening, BUILDING_SHARE).verdict is Verdict.passes
    # The share was measured on another drawing: the one kept stands a third
    # of its length along, off the end of the street line.
    ring = [[x + 40.0, y] for x, y in s.drawing["building"]]
    off = dataclasses.replace(s, drawing={**s.drawing, "building": ring})
    policies = {"policy": slack.load_policy(), "relief": relief.load_policy()}
    read = moved_checked(off, off.drawing, **policies)
    assert read.facts.building_frontage_pct[0] < 60.0
    held = check(read.screening, BUILDING_SHARE)
    assert held is None or held.verdict is not Verdict.passes
    # The drawing the share was measured on keeps its answer.
    assert moved_checked(s, s.drawing, **policies).facts.building_frontage_pct == s.facts.building_frontage_pct
