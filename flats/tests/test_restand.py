"""A plan held on its drawn building alone is stood again before the hold
stands (lane holds-drawn, 2026-12-05; flats.ingest.restand).

MEASURE-BUILDING-FRONTAGE: a zone asking a share of the street frontage
filled with building (``building_frontage_min_pct``: Beaverton 60.05.15.6.A,
Gresham 7.0420(J)(1)(a), the Clackamas and Washington County tables) holds a
plan drawn end-on to the street. The lot is screened a second time with the
building facing the street, and that reading replaces the first only when the
whole chain finds it better, or the hold lifted with nothing worse.

ENTRANCE-DRAWN: a zone making the doors face a street
(``entrance_faces_street``) holds a plan whose drawn door face turns away; the
fit's other placements are searched for one that faces it.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from flats.ingest import restand
from flats.score.flags import Colour
from flats.score.screen import Triage

pytestmark = pytest.mark.unit

HOLD = restand.SHARE_HOLD


def _reading(colour: Colour, triage: Triage, flags=(), binds=()) -> SimpleNamespace:
    return SimpleNamespace(
        colour=colour,
        triage=triage,
        flags=[SimpleNamespace(code=c) for c in flags],
        binds=[SimpleNamespace(check=c) for c in binds],
    )


def _screened(colour=Colour.yellow, triage=Triage.yellow, flags=(HOLD,), binds=(), share=(0.0,)):
    r = _reading(colour, triage, flags, binds)
    return SimpleNamespace(
        facts=SimpleNamespace(building_frontage_pct=share), screening=r, signed=r, lot=None,
    )


def test_the_hold_counts_only_with_a_share_measured() -> None:
    assert restand.share_held(_screened())
    # Nothing measured: no drawing to stand again (the hold is about the
    # measurement, not the placement).
    assert not restand.share_held(_screened(share=None))
    assert not restand.share_held(_screened(flags=("ENTRANCE-DRAWN",)))
    assert not restand.share_held(SimpleNamespace(facts=None))


def test_a_red_reading_never_replaces_a_held_yellow() -> None:
    # 1S110DD02800 (Beaverton GC): the facing plan lifts the hold but reads
    # RED on its end wall 0.8 ft off the side line. The yellow and its hold stay.
    base = _screened()
    cand = _screened(Colour.red, Triage.red, flags=(), binds=("wall_opening_gap",))
    assert not restand.better_share(base, cand)


def test_the_hold_lifted_with_nothing_new_replaces_it() -> None:
    base = _screened(flags=(HOLD, "OTHER"))
    cand = _screened(flags=("OTHER",))
    assert restand.better_share(base, cand)


def test_a_new_flag_or_fail_keeps_the_first_reading() -> None:
    base = _screened(flags=(HOLD,))
    assert not restand.better_share(base, _screened(flags=("ENTRANCE-DRAWN",)))
    assert not restand.better_share(base, _screened(flags=(), binds=("front_setback",)))
    # The hold still there: nothing gained.
    assert not restand.better_share(base, _screened(flags=(HOLD,)))


def test_a_reading_the_map_shows_better_replaces_it() -> None:
    assert restand.better_share(_screened(), _screened(Colour.green, Triage.green, flags=()))


def test_doors_turned_from_every_street_are_held_and_lifted_the_same_way() -> None:
    doors = restand.DOORS_HOLD
    assert restand.held(_screened(flags=(doors,), share=None))
    assert not restand.held(_screened(flags=("OTHER",)))
    assert restand.better_share(_screened(flags=(doors,)), _screened(flags=()))
    # 1S116BD01101 (A/B replay): a placement found that fills 64 percent of
    # the frontage, but stands the building in the driveway's clear-vision
    # area. A hold traded for another flag is not taken.
    assert not restand.better_share(_screened(flags=(HOLD,)), _screened(flags=("SIGHT-DRIVEWAY",)))


def test_a_lot_past_the_search_cap_keeps_its_doors_hold_unsearched() -> None:
    big = _screened(flags=(restand.DOORS_HOLD,), share=None)
    big.lot = SimpleNamespace(facts=SimpleNamespace(lot_sqft=restand.SEARCH_MAX_ACRES * 43_560 + 1))
    assert not restand.held(big)
    big.lot.facts.lot_sqft = 20_000.0
    assert restand.held(big)
    # No recorded area: the polygon's is read.
    from shapely.geometry import box

    big.lot = SimpleNamespace(facts=SimpleNamespace(lot_sqft=0.0), lot_geom=box(0, 0, 400, 400))
    assert not restand.held(big)


def test_the_facing_screen_is_scoped_to_its_block() -> None:
    assert not restand.facing_forced()
    with restand.facing_for_share():
        assert restand.facing_forced()
    assert not restand.facing_forced()


def test_the_searches_leave_a_plan_with_no_fitter_or_no_hold_alone() -> None:
    s = _screened(flags=())
    kw = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    assert restand.share_stood(s, None, object(), None, **kw) is s
    held = _screened()
    assert restand.share_stood(held, None, None, None, **kw) is held
    # Outside the second screen nothing is searched, held or not: the first
    # screen stands untouched, to be weighed against the second at the end.
    assert restand.share_stood(held, None, object(), None, **kw) is held
    unfit = SimpleNamespace(facts=SimpleNamespace(), fit=SimpleNamespace(fits=False))
    assert restand.doors_stood(unfit, None, object(), None, **kw) is unfit


@pytest.fixture(scope="module")
def corpus():
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet

    return RuleSet(load_rules(strict=True))


def _beaverton(corpus, wide: float, deep: float, zone: str = "GC"):
    import shapely
    from shapely.geometry import box

    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import X0, Y0, bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    edges = [
        [X0, Y0, X0 + wide, Y0, "F"],
        [X0 + wide, Y0, X0 + wide, Y0 + deep, "S"],
        [X0 + wide, Y0 + deep, X0, Y0 + deep, "R"],
        [X0, Y0 + deep, X0, Y0, "S"],
    ]
    whole = shapely.to_wkb(box(X0, Y0, X0 + wide, Y0 + deep))
    row = bridge_row(
        TLID="1S199AA  -99999", jurisdiction="beaverton", zone=zone, area_sqft=wide * deep,
        lot_depth_ft=deep, frontage_ft=wide, lot_width_ft=wide, edges_json=json.dumps(edges),
        wkb=whole, lot_wkb=whole, driveway_spacing="clear", road_widths_json=wide_streets(edges),
        front_bearings_json=json.dumps([0.0]),
    )
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        lot, load_catalog().active(), rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0,
    )
    return s


def test_a_lot_too_narrow_to_face_the_street_keeps_the_hold(corpus) -> None:
    # Beaverton GC asks 50 percent of the frontage in building (60.05.15.6.A).
    # 90 ft: the 80 ft pod facing the street and its 12 ft lane do not fit,
    # so the end-on plan stands, held, never passed.
    s = _beaverton(corpus, 90.0, 230.0)
    assert s.signed.colour is not Colour.green
    assert HOLD in {f.code for f in s.signed.flags}


def test_a_lot_wide_enough_faces_the_street_and_measures_its_share(corpus) -> None:
    s = _beaverton(corpus, 96.0, 230.0)
    assert HOLD not in {f.code for f in s.signed.flags}
    assert s.facts.building_frontage_pct and max(s.facts.building_frontage_pct) >= 50.0
