"""The building endwise to a REAR alley, its stalls in a column along it
(second read of 5a6cd0709, 2026-12-16).

A building facing a corner lot's side street stands with its end to the rear
alley. The row behind it cannot back into that alley, and a court with its
own aisle is too deep for most such lots -- but four stalls side by side
along the alley, nosed in and backing straight out, need only their own
depth and what the alley is short of the code's back-out. 85 of the 95
Portland lots 5a6cd0709 took from GREEN to RED had that plan.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit.rectangle import Fit
from flats.ingest import quadfit as q
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.score.paper import Alley, endwise_turned_only, endwise_yard_ft, paved, side_column
from flats.tests.test_quadfit_bridge import X0, Y0, row

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _as_searched(monkeypatch):
    """The plan as the search leaves it: it is later stood at the alley's line
    (FOLLOWUPS 597, test_alley_row.py)."""
    monkeypatch.setattr(q.alley_row, "moved", lambda s, lot, terrain, **how: s)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def design():
    """The live design: 80 x 25 ft."""
    return next(d for d in load_catalog().active() if d.footprint.width_ft == 80.0)


def _lot(corpus, width, depth, *, zone="R5", alley_ft=14.0, cover=None, **over):
    """A corner lot: the front street south, the side street east, the alley
    along the north (rear) line, its cover read west from the east corner."""
    x, y = X0 + width, Y0 + depth
    edges = [[X0, Y0, x, Y0, "F"], [x, Y0, x, y, "F"], [x, y, X0, y, "A"], [X0, y, X0, Y0, "S"]]
    fields = dict(
        zone=zone,
        area_sqft=width * depth,
        lot_wkb=shapely.to_wkb(shapely.box(X0, Y0, x, y)),
        edges_json=json.dumps(edges),
        alley_width_ft=alley_ft,
        alley_cover_json=json.dumps([None, None, cover or "1" * int(width // 5), None]),
    )
    return q.lot_from_row(row(**(fields | over)), corpus.layers)


def _screen(corpus, design, lot):
    (s,) = q.screen_lot(
        lot, [design], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0
    )
    return s


def _box(ring):
    a = shapely.Polygon(ring).bounds
    return tuple(round(v - o, 1) for v, o in zip(a, (X0, Y0, X0, Y0)))


@pytest.mark.parametrize("width", [80, 76, 74])
def test_the_stalls_stand_along_the_rear_alley_beside_an_endwise_building(corpus, design, width) -> None:
    """1S2E08CB19300's shape: R5, 80 x 100, a 14 ft alley. The building faces
    the side street; the four stalls stand side by side along the alley, 18
    ft deep with 6 ft of the lot's own behind them (20 ft less the alley's
    14), and the court may stand in the side yard (PCC 33.266.120.C.1)."""
    s = _screen(corpus, design, _lot(corpus, width, 100))
    assert s.signed.colour is not Colour.red and not s.signed.binds
    assert q._alley_kind(s) == q.ALLEY_ENDWISE and s.fit.column
    building, court = _box(s.drawing["building"]), _box(s.drawing["court"])
    assert building[2] - building[0] == 25.0 and building[3] - building[1] == 80.0
    assert court[3] - court[1] == 24.0  # 18 ft of stall, 6 ft of back-out
    assert court[3] == building[3] and court[2] == building[0]  # at the alley end, behind the wall
    assert court[0] >= 0.0  # on the lot
    assert not q.court_off_stretch(s, s.drawing)


@pytest.mark.parametrize("zone", ["R5", "RM1"])
def test_a_ten_foot_alley_takes_more_of_the_lot_behind_the_stalls(corpus, design, zone) -> None:
    """1N1E13CB09400's shape: on a 10 ft alley the stalls need 10 ft of the
    lot's own to back out, 28 ft with their depth -- longer than the
    building's 25 ft end, and run back along its 80 ft side. In RM1, whose
    code lets the building turn, it is not turned for this plan."""
    s = _screen(corpus, design, _lot(corpus, 82, 100, zone=zone, alley_ft=10.0))
    assert s.signed.colour is not Colour.red and q._alley_kind(s) == q.ALLEY_ENDWISE
    building, court = _box(s.drawing["building"]), _box(s.drawing["court"])
    assert building[3] - building[1] == 80.0 and court[3] - court[1] == 28.0
    assert court[0] >= 0.0 and court[2] == building[0] and court[3] == building[3]


def test_a_lot_without_the_room_stays_red(corpus, design) -> None:
    """72 ft across: the column runs off the lot in either stall width."""
    s = _screen(corpus, design, _lot(corpus, 72, 100))
    assert s.signed.colour is Colour.red and "fit_ft" in {b.check for b in s.signed.binds}
    assert q._alley_kind(s) != q.ALLEY_ENDWISE


def test_the_alley_has_to_cover_the_whole_column(corpus, design) -> None:
    """Steph 2026-09-28 (rulings.yaml 2026-09-28-partial-alley): the stalls
    stand west of the building, so the alley has to run behind THEM."""
    short = _screen(corpus, design, _lot(corpus, 80, 100, cover="1" * 9 + "0" * 7))
    assert short.signed.colour is Colour.red and q._alley_kind(short) != q.ALLEY_ENDWISE
    behind = _screen(corpus, design, _lot(corpus, 80, 100, cover="0" * 7 + "1" * 9))
    assert behind.signed.colour is not Colour.red and q._alley_kind(behind) == q.ALLEY_ENDWISE


def test_a_lot_the_row_fits_keeps_the_row(corpus, design) -> None:
    s = _screen(corpus, design, _lot(corpus, 100, 100))
    assert q._alley_kind(s) == q.ALLEY_ROW and not s.fit.column


# --- the numbers are each city's --------------------------------------------------


def _rules(corpus, jurisdiction, zone, *facts):
    return corpus.resolve(f"or/multnomah/{jurisdiction}", zone, facts, lot={"lot_sqft": 8_000.0})


def test_the_column_takes_its_stall_and_back_out_from_the_zone(corpus, design) -> None:
    """Portland: 9 x 18 ft stalls, 20 ft of back-out, the side yard shared.
    Another code's figures move the column with them. Gresham keeps parking
    out of every required yard, so no stall backs across one to the alley."""
    pdx, gre = _rules(corpus, "portland", "R5"), _rules(corpus, "gresham", "LDR-5")
    alley = Alley(width_ft=14.0, at_rear=True, at_side=False, rear_whole=True, endwise=True)
    assert side_column(design, pdx, alley)[0] == design.parking.building_gap_ft + 4 * 9.0
    assert q.side_column_across(design, pdx, alley) == 18.0 + 20.0 - 14.0
    assert endwise_yard_ft(pdx, alley) == 5.0
    plain = dataclasses.replace(alley, endwise=False)
    assert side_column(design, pdx, plain) is None and endwise_yard_ft(pdx, plain) is None

    def stating(**fields):
        held = {k: SimpleNamespace(value=v, when=()) for k, v in fields.items()}
        return dataclasses.replace(pdx, values={**pdx.values, **held})

    other = stating(
        parking_stall_width_ft=10.0, parking_stall_depth_ft=18.5, parking_alley_backout_ft=23.0,
        parking_side_yard_allowed="lane",
    )
    wide = dataclasses.replace(alley, width_ft=20.0)
    assert q.side_column_across(design, other, wide) == 18.5 + 23.0 - 20.0
    assert side_column(design, other, wide)[0] == design.parking.building_gap_ft + 4 * 10.0
    assert endwise_yard_ft(other, wide) == 0.0  # the lane may use the side yard, the court not
    # Longer than the building's 25 ft end: only with its doors side along
    # the front, where the crossing has 80 ft to run back along. A SIDE
    # alley's column is searched both ways round, and is not offered there.
    assert q.side_column_across(design, other, alley) == 18.5 + 23.0 - 14.0
    assert endwise_turned_only(design, other, alley) and not endwise_turned_only(design, other, wide)
    beside = Alley(width_ft=14.0, at_rear=False, at_side=True)
    assert side_column(design, other, beside) is None and not endwise_turned_only(design, other, beside)
    assert gre.get("parking_alley_backout_ft") == 23.0 and side_column(design, gre, wide) is None


def test_the_ground_the_cars_cross_is_paved(corpus, design) -> None:
    pdx = _rules(corpus, "portland", "R5")
    alley = Alley(width_ft=14.0, at_rear=True, at_side=False, rear_whole=True, endwise=True)
    yard = float(pdx.get("setback_rear_ft") or 0.0)
    assert paved(design, pdx, alley=alley, column=True, deep_ft=80.0) == 4 * 9.0 * (18.0 + 6.0 + yard)


def test_a_capped_rear_yard_is_not_offered_the_column(corpus, design) -> None:
    """PCC 33.120.220.B.2.a caps the vehicle share of the rear yard the cars
    would cross; the plan is not charged there, so it is not offered."""
    pdx = _rules(corpus, "portland", "R5")
    capped = dataclasses.replace(
        pdx, values={**pdx.values, "parking_rear_yard_max_pct": SimpleNamespace(value=50.0, when=())}
    )
    alley = Alley(width_ft=14.0, at_rear=True, at_side=False, rear_whole=True, endwise=True)
    assert side_column(design, pdx, alley) is not None
    assert side_column(design, capped, alley) is None


def test_the_way_out_is_no_garden(corpus, design) -> None:
    """The ground between the column and the alley is driven over."""
    s = _screen(corpus, design, _lot(corpus, 76, 112))
    assert q._alley_kind(s) == q.ALLEY_ENDWISE
    court = shapely.Polygon(s.drawing["court"])
    way = q._column_way(s.lot, s.fit, court)
    x1, _, x2, top = court.bounds
    assert way.covers(shapely.box(x1, top, x2, Y0 + 112))
    assert q._column_way(s.lot, dataclasses.replace(s.fit, column=False), court) is None


# --- on to the next plan when a later check fails -----------------------------------


def _answer(colour: Colour, checks=(), fit=None):
    view = SimpleNamespace(
        colour=colour,
        triage={"red": q.Triage.red, "yellow": q.Triage.yellow, "green": q.Triage.green}[colour.value],
        binds=tuple(SimpleNamespace(check=c) for c in checks),
    )
    return SimpleNamespace(signed=view, screening=view, fit=fit)


def _next(monkeypatch, answers, taken, got):
    """``alley_next_checked`` with the screen answered from ``answers`` by
    the kinds held back; the sets asked for, in order."""
    asked = []

    def again(designs):
        held = q._ALLEY_HELD.get()
        asked.append(set(held))
        alt, kind = answers.get(frozenset(held), (_answer(Colour.red, ["fit_ft"]), None))
        if kind is not None:
            q._ALLEY_TAKEN.get().append(kind)
        return [alt]

    monkeypatch.setattr(q, "_front_rank", lambda s: ({"green": 0, "yellow": 1, "red": 2}[s.signed.colour.value], 0, 0))
    (out,) = q.alley_next_checked([object()], [got], taken, again=again)
    assert q._ALLEY_HELD.get() == frozenset() and q._ALLEY_TAKEN.get() is None
    return out, asked


def test_a_plan_red_on_a_later_check_gives_way_to_the_next(monkeypatch) -> None:
    green = _answer(Colour.green)
    red = _answer(Colour.red, ["foundation_steps"] if "foundation_steps" in q.STRIP_PLACED else [q.foundation_cap.CHECK])
    out, asked = _next(monkeypatch, {frozenset({"row"}): (green, "own")}, ["row"], red)
    assert out is green and asked == [{"row"}]
    # The next one fails too: the one after it, with both held back.
    out, asked = _next(
        monkeypatch,
        {frozenset({"row"}): (red, "own"), frozenset({"row", "own"}): (green, "endwise")},
        ["row"],
        red,
    )
    assert out is green and {"row", "own"} in asked


def test_no_plan_is_tried_where_none_could_help(monkeypatch) -> None:
    red = _answer(Colour.red, [q.foundation_cap.CHECK])
    # Nothing stood: there is no next plan.
    assert _next(monkeypatch, {}, [], red) == (red, [])
    # Red on something no placement moves.
    use = _answer(Colour.red, ["min_lot_sqft"])
    assert _next(monkeypatch, {}, ["row"], use) == (use, [])
    # Not red at all.
    ok = _answer(Colour.yellow)
    assert _next(monkeypatch, {}, ["row"], ok) == (ok, [])
    # Every other plan red: the first answer stands.
    out, _ = _next(monkeypatch, {}, ["row"], red)
    assert out is red


def test_the_steps_room_is_looked_for_in_the_townhouse_form_too(corpus, design) -> None:
    """1N1E24BC21300: 3.5 ft to spare as apartments, 5.5 as townhouses, whose
    stalls Portland lets be 8.5 ft wide; the steps want 3.7."""
    s = _screen(corpus, design, _lot(corpus, 80, 100, alley_ft=10.0))
    assert s.forms["kept"] == q.APARTMENT and s.forms["townhomes"]["colour"] != "red"
    asked = []

    def again(designs):
        asked.append(designs[0].plat)
        return [s]

    assert q._other_form(design, s, again) is None and not asked  # its steps have room
    hit = {"door": "front door 2", "risers": 4, "run_ft": 6.25, "hits": "yard", "by_ft": 3.7}
    failed = q.foundation_cap.no_room(
        dataclasses.replace(s, foundation={"stair_room": {"hits": [hit], "need": {}}})
    )
    assert q._red(failed) and q._stair_red(failed)
    got = q._other_form(design, failed, again)
    assert asked == [q.Plat.unit_lots]
    assert got is not None and got.forms["kept"] == q.TOWNHOMES
    assert q.LAND_DIVISION in {f.code for f in got.signed.flags}
    # RED as townhouses as well, or never in question: the answer stands.
    assert q._other_form(design, failed, lambda d: [failed]) is None
    shut = dataclasses.replace(failed, forms={**failed.forms, "townhomes": {"colour": "red"}})
    assert q._other_form(design, shut, again) is None


def test_a_column_the_alley_does_not_reach_is_read_off_it(corpus, design) -> None:
    """The same drawing, on a lot whose alley stops short of the stalls."""
    s = _screen(corpus, design, _lot(corpus, 80, 100))
    assert isinstance(s.fit, Fit) and not q.court_off_stretch(s, s.drawing)
    stub = _lot(corpus, 80, 100, cover="1" * 9 + "0" * 7)
    stub = dataclasses.replace(
        stub, facts=dataclasses.replace(stub.facts, alley_endwise=True, alley_rear_run_ft=0.0)
    )
    assert q.court_off_stretch(dataclasses.replace(s, lot=stub), s.drawing)


@pytest.mark.parametrize("zone", ["CE", "CM2"])
def test_the_long_wall_stands_off_the_side_line_where_the_lot_has_the_room(
    corpus, design, monkeypatch, zone
) -> None:
    """1S2E16CC12600's shape: a lot between two others, no side setback, just
    too narrow for the 80 ft face to the street, a 10 ft alley. The plan was drawn with the doors' wall on the side
    line, nearer than a wall with openings may stand, and 13 ft to spare, so
    the lot was RED."""
    x, y = X0 + 79, Y0 + 100
    edges = [[X0, Y0, x, Y0, "F"], [x, Y0, x, y, "S"], [x, y, X0, y, "A"], [X0, y, X0, Y0, "S"]]
    beside = {"z": [["portland", zone]], "split": 0, "none": 0}
    lot = _lot(
        corpus, 79, 100, zone=zone, alley_ft=10.0, edges_json=json.dumps(edges),
        neighbour_zones_json=json.dumps([None, beside, beside, beside]),
    )
    s = _screen(corpus, design, lot)
    floor = q.screen_mod.wall_opening_floor(s.rules)
    assert floor is not None
    assert s.signed.colour is Colour.yellow and not s.signed.binds  # a side door: a person looks
    assert q._alley_kind(s) == q.ALLEY_ENDWISE
    assert q.wall_opening_gap(s) >= floor
    monkeypatch.setattr(q, "_off_the_line", lambda got, *_: got)
    before = _screen(corpus, design, lot)
    assert before.signed.colour is Colour.red


@pytest.mark.parametrize("side_cover", ["1" * 20, "1" * 12 + "0" * 8])
def test_a_row_may_back_into_the_side_alley_of_a_lot_with_two(corpus, design, side_cover) -> None:
    """1N1E08AC 06100's shape: R5, 60 x 100, an alley along the rear AND the
    whole east side. The row backs straight into the side alley; read against
    the rear alley alone it was off every alley, and RED. Where the side
    alley runs only part of its line it is not relied on."""
    x, y = X0 + 62, Y0 + 100
    edges = [[X0, Y0, x, Y0, "F"], [x, Y0, x, y, "A"], [x, y, X0, y, "A"], [X0, y, X0, Y0, "S"]]
    lot = _lot(
        corpus, 62, 100, alley_ft=15.0, edges_json=json.dumps(edges),
        alley_cover_json=json.dumps([None, side_cover, "1" * 12, None]),
    )
    s = _screen(corpus, design, lot)
    if "0" in side_cover:
        assert s.signed.colour is Colour.red
        return
    assert s.signed.colour is Colour.yellow and not s.signed.binds  # doors to the side: a person looks
    building, court = _box(s.drawing["building"]), _box(s.drawing["court"])
    assert building[3] - building[1] == 80.0 and court[0] == building[2]  # the row on the alley's side


# --- the steps at its doors, on real ground readings (rel20) --------------------------


def _on_ground(corpus, design, tmp_path, width, pct):
    """The 100 ft deep lot on ground rising ``pct`` percent eastward, toward
    the side street, through the whole screen and the foundation."""
    pytest.importorskip("rasterio")
    from flats.fit.slope import Terrain
    from flats.tests.dem import plane, write_dem

    lot = _lot(corpus, width, 100)
    dem = write_dem(tmp_path / "dem" / "tile.tif", lot.lot_geom.bounds, plane(pct))
    terrain = Terrain(dem.parent, None)
    (s,) = q.screen_lot(
        q.with_steep(lot, terrain), [design], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0, terrain=terrain,
    )
    assert q._alley_kind(s) == q.ALLEY_ENDWISE and s.foundation["state"] == "fits"
    return s, s.foundation["stair_room"]


def test_each_home_s_front_steps_may_stand_in_the_side_street_yard(corpus, design, tmp_path) -> None:
    """Portland, Steph 2026-12-14 (2026-12-14-pdx-stairs-each-entrance): the
    endwise building's doors face the side street, so each one's 4-riser unit
    takes that street's 10 ft yard."""
    s, room = _on_ground(corpus, design, tmp_path, 80, -7.0)
    assert s.signed.colour is not Colour.red and room["hits"] == []
    units = room[q.foundation_cap.STREET_ENTRANCE]
    assert [h["door"] for h in units] == [f"front door {n}" for n in (1, 2, 3, 4)]
    assert {h["risers"] for h in units} == {4}


@pytest.mark.parametrize("width, shared", [(74, False), (73.7, True)])
def test_the_row_and_the_steps_share_one_half_foot(corpus, design, tmp_path, width, shared) -> None:
    """Coordinator 2026-12-15 (steps-and-fit-share-the-half-foot): back steps
    0.21 ft onto the stalls pass alone as tight; where the row already stands
    0.3 ft past the lot line and is let fit, the two together are held
    YELLOW, never GREEN and never RED."""
    s, room = _on_ground(corpus, design, tmp_path, width, 4.0)
    cap = q.foundation_cap
    codes = {f.code for f in s.signed.flags}
    landed = room["hits"] if shared else room["tight"]
    assert [h["hits"] for h in landed] == [cap.COURT] and landed[0]["by_ft"] <= cap.STAIR_TIGHT_FT
    assert s.signed.colour is Colour.yellow and not s.signed.binds
    assert ("shared_ft" in room) is shared
    assert (cap.STAIR_SHARED_FLAG in codes) is shared and (cap.STAIR_TIGHT_FLAG in codes) is not shared


# --- the rear yard's vehicle share is charged the same everywhere ----------------


def _eastern(corpus, width, depth, *, alley, alley_ft=14.0):
    """A midblock RM2 lot in Portland's Eastern Pattern Area: a rear yard a
    quarter of the depth, half of it open to vehicles (PCC 33.120.220.B.2.a)."""
    x, y = X0 + width, Y0 + depth
    edges = [[X0, Y0, x, Y0, "F"], [x, Y0, x, y, "S"], [x, y, X0, y, "A" if alley else "R"], [X0, y, X0, Y0, "S"]]
    over = dict(frontage_ft=float(width), lot_width_ft=float(width), lot_depth_ft=float(depth))
    over |= dict(edges_json=json.dumps(edges))
    if not alley:
        over |= dict(alley_width_ft=None, alley_cover_json=None)
    lot = _lot(corpus, width, depth, zone="RM2", **({"alley_ft": alley_ft} | over))
    return dataclasses.replace(lot, observed={**lot.observed, q.EASTERN_PATTERN_AREA: True})


def _charges(monkeypatch, name):
    """Every building and court past the envelope :mod:`flats.ingest.quadfit`
    hands ``name`` for a plan: what the fit check asks, the court let out."""
    asked, real = [], getattr(q, name)

    def spy(*a, **k):
        if "court_beyond_ft" in k:
            asked.append(round(k["depth_ft"] + k["court_beyond_ft"], 3))
        return real(*a, **k)

    monkeypatch.setattr(q, name, spy)
    return asked


def _fit_charge(s):
    return round(next(c.threshold for c in s.screening.checks if c.check == "fit_ft"), 3)


def test_the_drawing_charges_the_court_by_the_lot_s_width_as_the_fit_does(corpus, design, monkeypatch) -> None:
    """1S1E29BB12300 (red-leftovers 2026-12-16): a court narrower than the lot
    takes its half of the yard's AREA in fewer feet of depth. The fit charged
    that; the drawing, the alley test and the room did not."""
    drawn = _charges(monkeypatch, "draw")
    s = _screen(corpus, design, _eastern(corpus, 95, 112, alley=False))
    assert "parking_rear_yard_max_pct" in s.rules.values
    assert s.drawing["fits"] and _fit_charge(s) in drawn
    assert s.room.depth_ft == pytest.approx(s.screening.fit_slack_ft, abs=0.5)


def test_the_alley_test_charges_the_court_by_the_lot_s_width_too(corpus, design, monkeypatch) -> None:
    asked = _charges(monkeypatch, "stretch_window")
    s = _screen(corpus, design, _eastern(corpus, 95, 112, alley=True))
    assert s.signed.colour is not Colour.red and q._alley_kind(s) == q.ALLEY_ROW
    assert _fit_charge(s) in asked


@pytest.mark.parametrize("alley_ft, backs_out", [(14.0, True), (10.0, False)])
def test_cars_backing_out_stay_within_the_rear_yard_s_vehicle_share(corpus, design, alley_ft, backs_out) -> None:
    """PCC 33.120.220.B.2.a gives cars half the rear yard: 875 sq ft on a 50 x
    140 ft lot. Four stalls and their way out to a 14 ft alley take 864; to a
    10 ft one, 1,008, so the row may not back into it, and the court with an
    aisle of its own has not the depth."""
    s = _screen(corpus, design, _eastern(corpus, 50, 140, alley=True, alley_ft=alley_ft))
    assert (s.signed.colour is not Colour.red) is backs_out
    if backs_out:
        assert q._alley_kind(s) == q.ALLEY_ROW and not q._over_yard_share(s)


def test_a_court_s_drive_from_the_rear_alley_is_in_the_vehicle_share() -> None:
    """A court with its own aisle, fed from the rear alley, stands deep into
    the yard only as far as the court AND its drive across the rest leave
    half of it clear."""
    from flats.score.paper import rear_kept_clear_ft

    rules = SimpleNamespace(get=lambda k: 50 if k == "parking_rear_yard_max_pct" else None)
    kept = rear_kept_clear_ft(32.5, rules, court_width_ft=36, lot_width_ft=60, crossing_ft=12)
    assert 36 * (32.5 - kept) + 12 * kept == pytest.approx(0.5 * 32.5 * 60)
    assert kept > rear_kept_clear_ft(32.5, rules, court_width_ft=36, lot_width_ft=60)
