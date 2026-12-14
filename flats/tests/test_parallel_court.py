"""The parallel court: the pod's stalls along the back of the court like
street parking (FOLLOWUPS 92; Steph 2026-12-13, rulings.yaml
``2026-12-13-parallel-stalls-along-back-wall``: "Yes, build it").

These hold that the court is a second screen that only ever rescues a lot
today's court misses, never a weaker one: a lot short of today's court and
deep enough for the parallel one is no longer RED; where the place's
parallel stall and aisle are unread it is YELLOW at best; every stall is
driven with every other stall taken (each car on its own, rulings.yaml
``2026-12-13-tandem-not-sellable``); and a parallel court the car was never
searched in is never kept.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

shapely = pytest.importorskip("shapely")

from flats.designs.model import load_catalog  # noqa: E402
from flats.fit.parallel import is_parallel  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    PARALLEL_READ,
    PARALLEL_UNREAD,
    lot_from_row,
    parallel_court_drawn,
    parallel_court_flagged,
    screen_lot,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score import parallel_court as pc  # noqa: E402
from flats.score import turns  # noqa: E402
from flats.score.paper import Across  # noqa: E402
from flats.score.screen import CLOSER_LOOK_PARALLEL_UNREAD, Triage  # noqa: E402
from flats.score.turns import AS_DRAWN, UNSEARCHED, Fix, parse  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
    row,
)

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
WASHCO = "or/washington/_unincorporated"
OREGON_CITY = "or/clackamas/oregon_city"  # the lot row's jurisdiction (_lot)
OREGON_CITY_LAYER = "or/clackamas/oregon-city"  # the rule layer it resolves to


def _pod():
    return load_catalog().active()[0]


def _lot(corpus, jurisdiction: str, zone: str, w: float, d: float):  # noqa: F811
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + d, "S"],
        [X0 + w, Y0 + d, X0, Y0 + d, "R"],
        [X0, Y0 + d, X0, Y0, "S"],
    ]
    r = row(
        jurisdiction=jurisdiction.rsplit("/", 1)[-1],
        zone=zone,
        area_sqft=w * d,
        frontage_ft=w,
        lot_width_ft=w,
        lot_depth_ft=d,
        edges_json=json.dumps(edges),
        lot_wkb=shapely.to_wkb(shapely.box(X0, Y0, X0 + w, Y0 + d)),
    )
    return lot_from_row(r, corpus.layers)


def _screen(corpus, policies, jurisdiction, zone, w, d, *, on: bool, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quadfit, "PARALLEL_COURT", on)
    (s,) = screen_lot(
        _lot(corpus, jurisdiction, zone, w, d),
        [_pod()],
        rules=corpus,
        policy=policies[0],
        relief=policies[1],
        step_deg=30.0,
    )
    return s


def _codes(s) -> set[str]:
    return {f.code for x in (s.screening, s.signed) for f in x.flags}


# --- the rules the court reads ----------------------------------------------


def test_a_read_place_sizes_the_row_to_its_parallel_stall_and_aisle(corpus) -> None:  # noqa: F811
    # Portland 33.266.120.D.1, 9 by 18 laid along the aisle, on Table 266-4's
    # 20 ft two-way aisle; raised to the 26 ft stall the car needs.
    got = pc.parallel_rules(corpus.resolve(PORTLAND, "RM1"))
    assert pc.unread(got) == ()
    assert got.values["parking_stall_width_ft"].value == pc.CURB_FT
    assert got.values["parking_stall_depth_ft"].value == 9
    assert got.values["parking_aisle_two_way_ft"].value == 20
    # A row backing straight out into the alley is a 90-degree reading.
    assert "parking_alley_backout_ft" not in got.values
    # Washington County 413-3.4: 9 by 22 on a 24 ft two-way aisle.
    got = pc.parallel_rules(corpus.resolve(WASHCO, "R-15"))
    assert pc.unread(got) == ()
    assert got.values["parking_stall_width_ft"].value == pc.CURB_FT
    assert got.values["parking_stall_depth_ft"].value == 9
    assert got.values["parking_aisle_two_way_ft"].value == 24
    # Read 2026-12-13 (parallel-read-92): Beaverton's RM zones, the
    # middle-housing 8 by 20 on note 8(c)'s 22 ft aisle; elsewhere in the city
    # 60.30.10.7's 8 1/2 by 18 1/2 on note 5's 24.
    got = pc.parallel_rules(corpus.resolve("or/washington/beaverton", "RMA"))
    assert pc.unread(got) == ()
    assert got.values["parking_aisle_two_way_ft"].value == 22
    got = pc.parallel_rules(corpus.resolve("or/washington/beaverton", "CM-MR"))
    assert pc.unread(got) == ()
    assert got.values["parking_aisle_two_way_ft"].value == 24
    # Unincorporated Multnomah's 39.6565: 23 ft long on a 12 ft aisle, drawn
    # as printed (narrower than the car's 24; the turns ledger deepens it).
    got = pc.parallel_rules(corpus.resolve("or/multnomah/_unincorporated", "MUA20"))
    assert pc.unread(got) == ()
    assert got.values["parking_aisle_two_way_ft"].value == 12
    # Its RF pocket takes Title 33, which states no aisle: the parallel aisle
    # is held exempt, so the county's 12 ft does not reach it.
    got = pc.parallel_rules(corpus.resolve("or/multnomah/_unincorporated", "RF"))
    assert pc.unread(got) == ("parking_parallel_aisle_two_way_ft",)


def test_an_unread_place_takes_the_design_figures_and_is_named_unread(corpus) -> None:  # noqa: F811
    # Resolved by its layer id: "oregon_city" names no layer, and resolved
    # nothing at all (parallel-read-92, 2026-12-13).
    got = pc.parallel_rules(corpus.resolve(OREGON_CITY_LAYER, "R-6"))
    assert set(pc.unread(got)) == set(pc.PARALLEL_FIELDS)
    for name in ("parking_stall_width_ft", "parking_stall_depth_ft"):
        assert name not in got.values


def test_the_design_is_the_same_pod_with_its_row_turned() -> None:
    pod = _pod()
    par = pc.parallel_design(pod)
    assert par.id == pod.id and par.footprint == pod.footprint and par.units == pod.units
    assert (par.parking.stall_width_ft, par.parking.stall_depth_ft, par.parking.aisle_ft) == (26.0, 9.0, 24.0)
    assert is_parallel(par.parking.stall_width_ft, par.parking.stall_depth_ft)
    assert not is_parallel(pod.parking.stall_width_ft, pod.parking.stall_depth_ft)


# --- the car ------------------------------------------------------------------


def test_every_other_stall_is_taken_while_one_is_used() -> None:
    # Each car on its own: the ground a car may use for stall i holds no
    # other stall, so a stall reached only by moving another car fails.
    court = parse("4|26|9|20|12|5").court()
    for i in range(4):
        ground = court.ground(i)
        for j in range(4):
            if j != i:
                assert ground.intersection(court.stall(j)).area < 1e-6


def test_the_far_stall_on_a_20_ft_aisle_needs_more_room() -> None:
    # Measured (the FOLLOWUPS 219 trial, flats/fit/turning.py unchanged): on
    # Portland's 20 ft aisle the row's far stall cannot be left in four moves
    # with its neighbour parked. parallel-rungs-92 (2026-12-14, 137): the
    # aisle 2 ft deeper lets every stall go (1 ft does not), or each stall
    # 3 ft longer on the aisle as drawn (2 ft does not); no dead end up to
    # 24 ft does.
    found = pc.fixes(parse("4|26|9|20|12|5"))
    assert found != UNSEARCHED
    assert AS_DRAWN not in found
    assert set(found) == {Fix(aisle_ft=2.0), Fix(stall_ft=3.0)}
    assert pc.fixes(parse("4|26|9|24|12|5")) == (AS_DRAWN,)


def test_a_deeper_aisle_already_held_bounds_the_search() -> None:
    # Portland's 20 ft aisle given 2 ft more IS the held 22 ft court, which
    # the car uses as drawn: the search never asks more than that.
    assert pc.known_aisle(parse("4|26|9|20|12|5")) == 2.0
    assert pc.known_aisle(parse("4|26|9|12|0|0")) == 10.0
    # And no held answer asks more of the aisle than a held court shows works.
    for key, row in pc._LEDGER.items():
        bound = pc.known_aisle(parse(key))
        if bound is not None and row.get("aisle_ft"):
            assert row["aisle_ft"] <= bound, key


def test_the_narrower_drive_rung_is_searched() -> None:
    # Portland's 9 ft drive (rulings.yaml 2026-11-10-portland-driveway-9ft):
    # the parallel court off it needs the aisle 5 ft deeper (2026-12-14).
    assert pc.fixes(parse("4|26|9|20|9|5")) == (Fix(aisle_ft=5.0),)
    assert Fix(aisle_ft=5.0) in pc.fixes(parse("2|26|9|20|9|5"))


def test_a_12_ft_aisle_is_saved_only_by_a_deeper_aisle() -> None:
    # The stalls 6 ft longer or a 24 ft dead end leave the near stall
    # unusable on a 12 ft aisle (2026-12-14, 137): only the aisle lever saves it.
    assert pc.fixes(parse("4|26|9|12|0|0")) == (Fix(aisle_ft=10.0),)
    assert pc.fixes(parse("4|26|9|12|20|5")) == (Fix(aisle_ft=5.0),)


def test_a_six_stall_row_is_searched_and_longer_rows_never_are() -> None:
    # Estacada charges six stalls (the only place charging five or six): its
    # 156 ft parallel row is usable as drawn. Canby's and Sandy's eight and
    # Molalla's ten are never searched, so never kept.
    assert pc.MAX_STALLS == 6
    assert pc.fixes(parse("6|26|9|24|12|5")) == (AS_DRAWN,)
    assert pc.fixes(parse("6|26|9|24|0|0")) == (AS_DRAWN,)
    assert pc.fixes(parse("8|26|9|12|12|5")) is UNSEARCHED
    assert all(s.stalls <= pc.MAX_STALLS for s in pc.corpus_shapes(rungs=False))


def test_the_90_degree_ledger_hands_a_parallel_row_to_its_own() -> None:
    shape = parse("4|26|9|24|12|5")
    assert turns.fixes(shape) == pc.fixes(shape)
    assert pc.fixes(parse("4|26|9|19|12|5")) is UNSEARCHED


# 2026-12-13: these courts are left for the 137 pool. Each passing court took
# 30-70 minutes on one core here and each failing try about 50, past the
# lane's six-hour budget. Unsearched, the pass never keeps them
# (parallel_court_drawn), so they hold their lots at today's colour.
# 2026-12-13: the pool solved the rest on 137 (one core each, nice 19); these two
# the parallel-read-92 readings no longer draw, so they are not searched.
# 2026-12-14 (parallel-rungs-92): the narrower drives' rungs are solved too.
LEFT_FOR_THE_POOL = {
    "4|26|9|24|22|5",  # not drawn after parallel-read-92
    "4|26|9|25|20|5",  # not drawn after parallel-read-92
}


def test_the_ledger_holds_every_court_the_corpus_draws() -> None:
    # The narrower drives' courts (Portland's 9 ft rung) included: unsearched,
    # the pass would never keep them (parallel_court_drawn).
    missing = {s.key for s in pc.corpus_shapes(rungs=True) if pc.fixes(s) is UNSEARCHED}
    new = sorted(missing - LEFT_FOR_THE_POOL)
    assert not new, f"parallel courts the ledger lacks (python -m flats.score.parallel_court): {new}"


# --- the screen ---------------------------------------------------------------


def test_a_lot_short_of_todays_court_fits_the_parallel_one(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # 120 x 74 ft in Portland RM1: 59 ft behind the building, where today's
    # court asks 63 and the parallel one (a 9 ft row on a 24 ft aisle) 58.
    today = _screen(corpus, policies, PORTLAND, "RM1", 120, 74, on=False, monkeypatch=monkeypatch)
    assert today.signed.colour is flag_plan.Colour.red
    assert quadfit.court_short(today)
    got = _screen(corpus, policies, PORTLAND, "RM1", 120, 74, on=True, monkeypatch=monkeypatch)
    assert got.signed.colour is not flag_plan.Colour.red
    assert got.design.parking.stall_width_ft == pc.CURB_FT
    assert (got.drawing or {}).get("court_kind") == "parallel"
    assert PARALLEL_READ in _codes(got) and PARALLEL_UNREAD not in _codes(got)
    assert not any(c.check == "fit_ft" and c.verdict.value == "fails" for c in got.signed.checks)


def test_an_unread_place_is_yellow_at_best(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # 120 x 137 ft in Oregon City R-6, which states no parallel stall.
    today = _screen(corpus, policies, OREGON_CITY, "R-6", 120, 137, on=False, monkeypatch=monkeypatch)
    assert today.signed.colour is flag_plan.Colour.red
    got = _screen(corpus, policies, OREGON_CITY, "R-6", 120, 137, on=True, monkeypatch=monkeypatch)
    assert got.signed.colour is flag_plan.Colour.yellow
    assert PARALLEL_UNREAD in _codes(got)
    assert CLOSER_LOOK_PARALLEL_UNREAD in got.signed.reasons


def test_the_unread_flag_holds_a_green_plan_yellow(corpus, policies, monkeypatch) -> None:  # noqa: F811
    got = _screen(corpus, policies, OREGON_CITY, "R-6", 120, 137, on=True, monkeypatch=monkeypatch)

    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    s = dataclasses.replace(got, screening=green(got.screening), signed=green(got.signed))
    held = parallel_court_flagged(s)
    for x in (held.screening, held.signed):
        assert x.colour is flag_plan.Colour.yellow
        assert x.triage is Triage.yellow


def test_a_lot_today_s_court_answers_is_never_screened_again(corpus, policies, monkeypatch) -> None:  # noqa: F811
    asked: list[object] = []
    real = quadfit.parallel_design

    def spy(d):
        asked.append(d)
        return real(d)

    monkeypatch.setattr(quadfit, "parallel_design", spy)
    s = _screen(corpus, policies, OREGON_CITY, "R-6", 120, 145, on=True, monkeypatch=monkeypatch)
    assert not quadfit.court_short(s)
    assert not asked
    assert (s.drawing or {}).get("court_kind") is None


def test_a_court_the_car_was_never_searched_in_is_never_kept(corpus, policies, monkeypatch) -> None:  # noqa: F811
    got = _screen(corpus, policies, OREGON_CITY, "R-6", 120, 137, on=True, monkeypatch=monkeypatch)
    assert parallel_court_drawn(got)
    shape = parse("4|26|9|24|12|5")
    for across in (Across(turn_shape=shape, turns=None), Across(turn_shape=shape, turns=False), Across()):
        monkeypatch.setattr(quadfit, "court_across", lambda *a, _x=across, **k: _x)
        assert not parallel_court_drawn(got)
        assert quadfit.parallel_court_kept(got, got) is got  # the plan itself, never the alt
    monkeypatch.undo()
    for drawing in (None, {"fits": False, "court": got.drawing["court"]}, {"fits": True, "court": []}):
        assert not parallel_court_drawn(dataclasses.replace(got, drawing=drawing))
