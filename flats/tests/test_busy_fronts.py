"""Washington County's townhouses on a site fronting busy streets alone keep
parking out of their front yards and driveways off the ground before their
doors (CDC 430-84.4 B(5)(b); FOLLOWUPS 507, :mod:`flats.geom.busy_fronts`)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely
from shapely import affinity

from flats.designs.model import Plat
from flats.geom import busy_fronts as bf
from flats.geom import driveway_spacing as ds
from flats.geom.corner_rank import Classed
from flats.ingest import all_holds
from flats.ingest.quadfit import court_yard_lines, lot_from_row, townhouse, with_driveway_spacing
from flats.provenance.store import ProvenanceStore
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.screen import Triage
from flats.tests.test_court_front_yard import CORNER, _green_plan, _plan
from flats.tests.test_quadfit_bridge import X0, Y0, row

pytestmark = pytest.mark.unit

WASHCO = "or/washington/_unincorporated"
SOUTH = (0.0, 0.0, 150.0, 0.0)
EAST = (150.0, 0.0, 150.0, 200.0)


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def rule() -> bf.TownhouseFront:
    got = ds.rules_for(WASHCO).townhouse_front
    assert got is not None
    return got


# --- the rule as stored ---------------------------------------------------------


def test_the_code_says_it_and_only_washington_county_holds_it(rule) -> None:
    store = ProvenanceStore()
    said = " ".join(store.quote(rule.quote).split())
    assert "Where a site has frontage(s) only on collector and/or arterial road(s)" in said
    assert "No off-street parking shall be allowed in the front yard of a Townhouse" in said
    drive = " ".join(store.quote(rule.drive_quote).split())
    assert "not allowed in the area directly between the front façade and front lot line" in drive
    assert ds.rules_for("or/washington/beaverton").townhouse_front is None
    # The rule's words are the spacing map's own: a typo would read no street busy.
    assert rule.busy < set(ds.rules_for(WASHCO).classes.values())


# --- the reading ----------------------------------------------------------------


def _front(cls, line=SOUTH, **kw) -> Classed:
    return Classed((line,), cls, **kw)


def test_busy_streets_alone_bring_the_rule_in(rule) -> None:
    got = bf.reading([_front("arterial"), _front("collector", EAST)], rule)
    assert got is not None and got.answer == bf.ONLY and got.lines == (SOUTH, EAST)
    assert got.quote == rule.quote and got.drive_quote == rule.drive_quote


@pytest.mark.parametrize("quiet", ["local", "neighborhood_route"])
def test_one_quieter_street_lets_the_site_out(rule, quiet) -> None:
    """1N128CD04600 (Burton St), 1S107DC03900 (173rd Ave)."""
    assert bf.reading([_front("collector"), _front(quiet, EAST)], rule) is None


def test_a_private_road_neither_lets_it_out_nor_brings_it_in(rule) -> None:
    """1S119AC07500: SW 170th Ave, an arterial, and Sumac Ct, a private drive
    the spacing check reads as a local street."""
    road = _front("local", EAST, private_road=True)
    got = bf.reading([_front("arterial"), road], rule)
    assert got is not None and got.answer == bf.ONLY and got.lines == (SOUTH,)
    assert bf.reading([road], rule) is None


def test_an_unread_street_is_held_as_busy(rule) -> None:
    got = bf.reading([_front("arterial"), _front(None, EAST)], rule)
    assert got is not None and got.answer == bf.UNREAD and got.lines == (SOUTH, EAST)
    assert bf.reading([_front(None), _front("local", EAST)], rule) is None


def test_the_zones_are_the_sections_own(rule) -> None:
    rules, held = ds.rules_for(WASHCO), bf.BusyFronts(bf.ONLY, (SOUTH,))
    assert bf.of_row({bf.ROW_KEY: held}, "R-5", rules) is held
    assert bf.of_row({bf.ROW_KEY: held}, "CBD", rules) is None
    assert bf.of_row({}, "R-5", rules) is None
    assert bf.of_row({bf.ROW_KEY: held}, "R-5", None) is None


def test_the_bridge_hands_the_reading_on(tmp_path, monkeypatch) -> None:
    def fake(edges, bearings, network, cmap, rules, *a, classed=None, **k):
        if classed is not None:
            classed.append(_front("arterial"))
        return ds.CLEAR, "stub"

    monkeypatch.setattr(ds, "read_lot", fake)
    here = row(jurisdiction="washington_unincorporated", zone="R-5")
    assert with_driveway_spacing([here], None, tmp_path / "none.parquet") == 1
    assert here[bf.ROW_KEY].answer == bf.ONLY


# --- the court ------------------------------------------------------------------


def test_the_townhouses_yards_and_not_the_apartments() -> None:
    held = bf.BusyFronts(bf.ONLY, ((50, 0, 50, 100),))
    plan = _plan(CORNER)
    plan.lot.busy_fronts = held
    plan.design = SimpleNamespace(plat=Plat.one_lot)
    assert court_yard_lines(plan) == ((0, 0, 50, 0),)
    plan.design = SimpleNamespace(plat=Plat.unit_lots)
    assert court_yard_lines(plan) == ((0, 0, 50, 0), (50, 0, 50, 100))


# --- the drive ------------------------------------------------------------------

HOMES = shapely.box(20, 40, 100, 65)


def test_a_drive_past_the_end_of_the_row_is_not_before_it() -> None:
    assert bf.ahead_ft(HOMES, shapely.box(101, 0, 113, 70), (SOUTH,)) == 0.0
    # Behind the homes, or before a wall that looks at no busy street.
    assert bf.ahead_ft(HOMES, shapely.box(20, 70, 100, 82), (SOUTH,)) == 0.0
    assert bf.ahead_ft(HOMES, shapely.box(20, 0, 32, 40), ()) == 0.0
    # Before the end wall alone: a home's side, not its front.
    assert bf.ahead_ft(HOMES, shapely.box(101, 45, 150, 57), (EAST,)) == 0.0


@pytest.mark.parametrize("turn", [0.0, 37.0, 90.0, 201.0])
def test_a_drive_before_the_doors_is_measured_square_to_them(turn) -> None:
    def turned(g):
        return affinity.rotate(g, turn, origin=(0, 0))

    street = tuple(v for p in turned(shapely.LineString((SOUTH[:2], SOUTH[2:]))).coords for v in p)
    drive = shapely.Polygon([(94, 0), (106, 0), (113, 45), (101, 45)])
    got = bf.ahead_ft(turned(HOMES), turned(drive), (street,))
    assert got == pytest.approx(6.0, abs=0.01)


def _held(corpus, drive, *, court=None):
    s, policy = _green_plan(corpus, court or shapely.box(X0 + 5, Y0 + 55, X0 + 41, Y0 + 80))
    lot = dataclasses.replace(
        s.lot, busy_fronts=bf.BusyFronts(bf.ONLY, ((X0, Y0, X0 + 100, Y0),), "or/q.txt#L1", "or/d.txt#L2")
    )
    ring = [list(p) for p in shapely.box(*drive).exterior.coords]
    s = dataclasses.replace(s, lot=lot, design=townhouse(s.design), drawing={**s.drawing, "drive": ring})
    return s, policy


def test_a_drive_before_the_doors_holds_a_green_out(corpus) -> None:
    past = (X0 + 45, Y0, X0 + 57, Y0 + 55)
    clear, _ = _held(corpus, past)
    assert bf.checked(clear, clear.drawing) is clear
    across, _ = _held(corpus, (X0 + 10, Y0, X0 + 22, Y0 + 15))
    out = bf.checked(across, across.drawing)
    assert out.screening.triage is Triage.yellow and bf.DRIVE_REASON in out.screening.reasons
    (flag,) = (f for f in out.signed.flags if f.code == bf.DRIVE_FLAG)
    assert "12 ft" in flag.source and "or/d.txt#L2" in flag.source
    assert bf.checked(out, out.drawing).signed.flags == out.signed.flags
    # One building on one lot is not a townhouse.
    one = _green_plan(corpus, shapely.box(X0 + 5, Y0 + 55, X0 + 41, Y0 + 80))[0]
    one = dataclasses.replace(one, lot=across.lot, drawing=across.drawing)
    assert bf.checked(one, one.drawing) is one


def test_a_court_before_the_doors_is_held_on_this_rules_own_words(corpus) -> None:
    from flats.ingest.quadfit import court_yard_checked

    s, policy = _held(
        corpus, (X0 + 45, Y0, X0 + 57, Y0 + 10), court=shapely.box(X0 + 5, Y0 + 2, X0 + 41, Y0 + 12)
    )
    out = court_yard_checked(s, policy=policy, relief=None)
    out = bf.checked(out, out.drawing)
    (flag,) = (f for f in out.signed.flags if f.code == bf.COURT_FLAG)
    assert out.screening.triage is not Triage.green
    assert "or/q.txt#L1" in flag.source and bf.RULING in flag.source


def test_the_hold_is_searched_and_registered() -> None:
    from flats.score import cites

    assert bf.DRIVE_FLAG in all_holds.UNSEARCHED and bf.DRIVE_FLAG in all_holds.SPOT_FLAGS
    assert bf.DRIVE_FLAG in flag_plan.registry().types and bf.RULING in cites.ruling_ids()


def test_the_reason_has_words() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert bf.DRIVE_REASON in _REASON_WORDS


# --- the whole screen -----------------------------------------------------------


def test_no_townhouse_plan_is_green_with_its_court_before_the_doors(corpus) -> None:
    """A row whose doors look at the one busy street: whatever is drawn GREEN
    as townhouses stands its parking clear of it."""
    from flats.ingest.quadfit import court_in_front_yard, screen_lot
    from flats.tests.test_quadfit_bridge import pod

    wide, deep = 150.0, 130.0
    here = row(
        jurisdiction="washington_unincorporated", zone="R-6", frontage_ft=wide, lot_width_ft=wide, lot_depth_ft=deep,
        area_sqft=wide * deep,
        edges_json=json.dumps(
            [
                [X0, Y0, X0 + wide, Y0, "F"],
                [X0 + wide, Y0, X0 + wide, Y0 + deep, "S"],
                [X0 + wide, Y0 + deep, X0, Y0 + deep, "R"],
                [X0, Y0 + deep, X0, Y0, "S"],
            ]
        ),
        front_bearings_json="[0.0]",
        wkb=shapely.to_wkb(shapely.box(X0 + 10, Y0 + 20, X0 + wide - 10, Y0 + deep - 20)),
        lot_wkb=shapely.to_wkb(shapely.box(X0, Y0, X0 + wide, Y0 + deep)),
    )
    here[bf.ROW_KEY] = bf.BusyFronts(bf.ONLY, ((X0, Y0, X0 + wide, Y0),))
    lot = lot_from_row(here, corpus.layers)
    assert lot.busy_fronts is not None
    (s,) = screen_lot(
        lot, [townhouse(pod())], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0
    )
    assert bf.townhouse_lines(s) and s.drawing
    assert s.signed.colour is not flag_plan.Colour.green or not court_in_front_yard(s)


def test_the_drive_shown_round_the_steps_is_asked_too(corpus) -> None:
    """Unincorporated Washington 2S108AB01602: the lane passed the row's end,
    and the drive drawn round the back steps in its place bent in front of the
    homes on a busy street, asked of nothing (FOLLOWUPS 521)."""
    from flats.ingest import foundation_cap, quadfit

    s, _ = _held(corpus, (X0 + 45, Y0, X0 + 57, Y0 + 55))
    round_steps = [list(p) for p in shapely.box(X0 + 10, Y0, X0 + 22, Y0 + 15).exterior.coords]
    s = dataclasses.replace(s, foundation={"stair_room": {foundation_cap.DRIVE_RING: round_steps}})
    out = quadfit._steps_route_shown(s)
    assert any(f.code == bf.DRIVE_FLAG for f in out.signed.flags)
    assert out.screening.triage is Triage.yellow
