"""Cars along the drive, or across its end, outside Portland (FOLLOWUPS 665).

Each place's parking text says which car park stands and at what size
(``flats/config/drive_parking_places.yaml``). A place not read is offered none.
"""

from __future__ import annotations

import dataclasses
import json
from functools import lru_cache
from types import SimpleNamespace

import pytest
import shapely
import yaml

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import drive_court as dc
from flats.ingest import drive_parking as dp
from flats.ingest import quadfit as q
from flats.provenance.store import ProvenanceStore
from flats.score import drive_parking as courts
from flats.score import paper, relief, slack
from flats.score.flags import Colour
from flats.tests.test_fire import bridge_row

pytestmark = pytest.mark.unit

RULES = load_trusted(strict=False).rules
POD = load_catalog().latest("pod80x25")
X0, Y0 = 7645000.0, 680000.0
READ = {k: v for k, v in courts.places().items() if k != courts.PORTLAND}
NAME = {
    "or/washington/_unincorporated": "washington_unincorporated",
    "or/washington/beaverton": "beaverton",
    "or/washington/forest-grove": "forest_grove",
    "or/washington/cornelius": "cornelius",
    "or/clackamas/oregon-city": "oregon_city",
    "or/clackamas/west-linn": "west_linn",
    "or/clackamas/gladstone": "gladstone",
    "or/clackamas/_unincorporated": "clackamas_unincorporated",
    "or/multnomah/troutdale": "troutdale",
}


OFF = {k: v["not_asked"] for k, v in READ.items() if "not_asked" in v}


@pytest.fixture(autouse=True)
def every_place_on(monkeypatch):
    """What was read of a place switched off is held to the text all the same."""
    for place in OFF:
        monkeypatch.delitem(READ[place], "not_asked")


def _again(here, design, step_deg=2.0):
    return q.screen_lot(here, [design], rules=RULES, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=step_deg)[0]


def _lot(place: str, zone: str, width: float, depth: float, yards=(5.0, 5.0, 5.0), **over):
    front, side, rear = yards
    at = [(X0, Y0), (X0 + width, Y0), (X0 + width, Y0 + depth), (X0, Y0 + depth)]
    edges = [[*at[i], *at[(i + 1) % 4], kind] for i, kind in enumerate("FSRS")]
    lot = shapely.Polygon(at)
    row = dict(
        TLID="1S2E20AA  -99999", jurisdiction=NAME[place], zone=zone, edges_json=json.dumps(edges), area_sqft=lot.area,
        frontage_ft=width, lot_width_ft=width, lot_depth_ft=depth, front_bearings_json="[0]",
        wkb=shapely.to_wkb(shapely.box(X0 + side, Y0 + front, X0 + width - side, Y0 + depth - rear)), lot_wkb=shapely.to_wkb(lot),
    )
    return q.lot_from_row(bridge_row(**{**row, **over}), RULES.layers)


@lru_cache(maxsize=None)
def _rules(place: str, zone: str):
    return _again(_lot(place, zone, 90.0, 200.0), POD, 45.0).rules


@lru_cache(maxsize=None)
def _asked(place: str, zone: str, frontage_ft: float = 100.0):
    return tuple(courts.asked(POD, _rules(place, zone), frontage_ft))


def test_every_place_read_is_named_and_quotes_what_it_read():
    assert set(READ) == set(NAME)
    store = ProvenanceStore()
    for name, body in READ.items():
        for one in [body, body.get("side", {})]:
            if one:
                assert one["cite"] and store.quote(" ".join(one["quote"].split())).strip(), name


def test_no_place_whose_street_end_door_is_held_is_offered_them():
    """An end-on building there is YELLOW whatever its parking."""
    doors = yaml.safe_load((courts.TEXT.parent / "end_door.yaml").read_text("utf-8"))["places"]
    accepted = {row["layer"] for row in doors}
    for name, body in READ.items():
        for zone in body["zones"]:
            rules = _rules(name, zone)
            assert rules.get("entrance_faces_street") != "required" or name in accepted, (name, zone)


@pytest.mark.parametrize(("place", "zone"), [(p, z) for p, b in READ.items() for z in b["zones"]])
def test_each_zone_read_is_a_zone_and_gets_a_court_at_its_own_sizes(place, zone):
    rules = _rules(place, zone)
    assert rules is not None and courts.read_for(rules) is READ[place]
    got = _asked(place, zone)
    assert got
    for design, court in got:
        assert court.kind in READ[place]["kinds"]
        if court.kind == dc.END:
            assert court.stall_ft >= (rules.get("parking_stall_width_ft") or 0)
            assert court.stall_deep_ft >= (rules.get("parking_stall_depth_ft") or 0)
            assert court.turn_ft >= (rules.get("parking_aisle_two_way_ft") or 0)
        else:
            assert court.strip_ft - court.stall_deep_ft >= court.drive_ft
        assert court.drive_ft >= (rules.get("driveway_min_width_two_way_ft") or 0)
        beside = paper.side_courts(design, rules, frontage_ft=100.0)
        assert [b.drive_court for b in beside] == [court]


@pytest.mark.parametrize(("place", "zone", "stall", "aisle"), [
    ("or/washington/_unincorporated", "R-5", (22, 9), 24),
    ("or/washington/beaverton", "RMC", (20, 8), 22),
    ("or/washington/forest-grove", "R-7", (23, 9), 24),
    ("or/washington/cornelius", "R-7", (20, 9), 0),
    ("or/clackamas/_unincorporated", "R10", (22, 8.5), 18),
    ("or/clackamas/oregon-city", "R-8", (20, 9), 12),
    ("or/clackamas/west-linn", "R-7", (18, 9), 0),
    ("or/multnomah/troutdale", "LDR-2", (0, 0), 0),
])
def test_the_cars_in_line_have_the_space_the_code_prints(place, zone, stall, aisle):
    court = next(c for _, c in _asked(place, zone, 200.0) if c.kind == dc.ALONG)
    assert court.stall_ft >= stall[0] and court.stall_deep_ft >= stall[1]
    assert court.strip_ft - court.stall_deep_ft >= aisle


def test_the_raised_walk_is_not_offered_where_the_strip_is_planted():
    def walks(place, zone):
        return any(d.parking.drive_walk for d, _ in _asked(place, zone))

    assert not walks("or/washington/_unincorporated", "R-5") and not walks("or/washington/cornelius", "A-2")
    assert walks("or/washington/cornelius", "R-7") and walks("or/clackamas/_unincorporated", "R7")


def test_beaverton_keeps_a_foot_more_off_the_side_line_and_the_cars_off_the_street():
    rules = _rules("or/washington/beaverton", "RMC")
    assert courts.edge_ft(rules, dc.ALONG) == courts.edge_ft(rules, dc.END) == 1.0
    design, court = next(x for x in _asked("or/washington/beaverton", "RMC") if x[1].kind == dc.ALONG)
    assert paper.side_courts(design, rules, frontage_ft=100.0)[0].band_ft == court.across_ft + 1.0
    assert court.start_ft + rules.get("setback_front_ft") >= 20.0


@pytest.mark.parametrize("place, zone, off_ft", [("or/clackamas/oregon-city", "R-8", 5.0), ("or/clackamas/_unincorporated", "R7", 2.0)])
def test_a_drive_down_the_side_line_stands_off_it_what_the_code_asks(place, zone, off_ft):
    """``driveway_lot_line.yaml``: the cars across the end have their drive on
    the outer edge, the cars in line have theirs beside the building."""
    rules = _rules(place, zone)
    assert (courts.edge_ft(rules, dc.END), courts.edge_ft(rules, dc.ALONG)) == (off_ft, 0.0)
    for design, court in _asked(place, zone):
        extra = off_ft if court.kind == dc.END else 0.0
        assert paper.side_courts(design, rules, frontage_ft=100.0)[0].band_ft == court.across_ft + extra
    end, around = next(c for _, c in _asked(place, zone) if c.kind == dc.END), courts.yards(rules)
    least = around.side_ft + 25.0 + end.across_ft + off_ft
    assert courts.worth(end, least, 150.0, around) and not courts.worth(end, least - 2.0, 150.0, around)


def test_a_paved_share_of_the_street_caps_the_court():
    """Beaverton 60.05.60: no more than half the frontage."""
    wide = {c.kind for _, c in _asked("or/washington/beaverton", "RMC", 100.0)}
    assert wide == {dc.END, dc.ALONG}
    assert not _asked("or/washington/beaverton", "RMC", 50.0)


@pytest.mark.parametrize(("place", "zone"), [("or/washington/forest-grove", "R-7"), ("or/multnomah/troutdale", "LDR-2")])
def test_ground_to_turn_on_behind_the_building_counts_in_the_share_of_the_street(place, zone):
    """Forest Grove 17.8.710 F.5.c, Troutdale 8.120 C.4.d: parking and
    maneuvering areas, wherever they stand. The cars in line turn behind the
    building, so what is paved is wider than the strip beside it."""
    court = next(c for _, c in _asked(place, zone, 200.0) if c.kind == dc.ALONG)
    left, _, right, _ = court.paving().bounds
    assert right - left == court.strip_ft + court.gap_ft + court.behind_ft
    enough = 2 * min(c.paving().bounds[2] - c.paving().bounds[0] for _, c in _asked(place, zone, 200.0) if c.kind == dc.ALONG)
    assert dc.ALONG in {c.kind for _, c in _asked(place, zone, enough)}
    assert dc.ALONG not in {c.kind for _, c in _asked(place, zone, enough - 1.0)}
    for frontage in (70.0, 80.0, 95.0):
        for _, c in _asked(place, zone, frontage):
            assert c.paving().bounds[2] - c.paving().bounds[0] <= frontage / 2


@pytest.mark.parametrize("zone", ["R7.2", "R5"])
def test_gladstones_drive_to_the_cars_across_the_back_runs_beside_the_building(zone):
    """PWDS 5.0070(D)(5) holds a curb cut 5 ft and its wing off the side line
    (GREEN needs 11 ft), so the drive stands at the building's side of the strip
    and owes that line nothing more. No figure is printed for a parallel space,
    so the cars in line are not offered (17.48.040(2)(f), Figure 1)."""
    place = "or/clackamas/gladstone"
    got, rules = _asked(place, zone), _rules(place, zone)
    assert [(d.parking.building_gap_ft, c.kind, c.near) for d, c in got] == [(g, dc.END, True) for g, _ in courts.STRIPS]
    assert courts.edge_ft(rules, dc.END) == 0.0
    for design, court in got:
        lane = court.drawn()[1].bounds
        assert lane[0] == court.gap_ft and lane[2] == court.gap_ft + court.drive_ft and lane[1] == 0.0
        assert court.across_ft - lane[2] + 5.0 >= 11.0
        assert court.approach().bounds[0] == court.gap_ft
        assert court.stall_ft >= 9.5 and court.stall_deep_ft >= 18 and court.turn_ft >= 24
        assert paper.side_courts(design, rules, frontage_ft=100.0)[0].band_ft == court.across_ft
    assert not any(c.near for p in READ if p != place for z in READ[p]["zones"][:1] for _, c in _asked(p, z))


def test_a_cap_on_the_front_alone_counts_the_strip_beside_the_building():
    for place, zone in (("or/clackamas/oregon-city", "R-8"), ("or/clackamas/_unincorporated", "R7")):
        assert READ[place]["cap_on_front"] and dc.ALONG in {c.kind for _, c in _asked(place, zone, 80.0)}


def test_oregon_city_r2_keeps_the_planted_strip_outside_the_paving():
    """17.52.060.C is waived for a quadplex in the lower zones (rulings.yaml
    2026-12-05-oar-strip-same-as-house) and held in R-2, where the 5 ft side
    yard is as wide and no paving may reach into it."""
    rules = _rules("or/clackamas/oregon-city", "R-2")
    assert rules.get("parking_lot_line_buffer_ft") == 5 and rules.get("setback_side_ft") >= 5
    assert paper.side_yard_court_overlap_ft(rules, rules.get("setback_side_ft")) == 0
    assert "parking_lot_line_buffer_ft" in _rules("or/clackamas/oregon-city", "R-8").exempted


def test_a_zone_or_a_place_not_read_is_offered_none():
    rules = _rules("or/clackamas/_unincorporated", "R7")
    assert not list(courts.asked(POD, dataclasses.replace(rules, zone="MR1"), 100.0))
    assert not list(courts.asked(POD, dataclasses.replace(rules, jurisdiction="or/clackamas/milwaukie"), 100.0))


def test_a_place_switched_off_is_offered_none(monkeypatch):
    rules = _rules("or/washington/beaverton", "RMC")
    assert set(OFF) == {"or/washington/beaverton"} and list(courts.asked(POD, rules, 100.0))
    monkeypatch.setitem(READ["or/washington/beaverton"], "not_asked", OFF["or/washington/beaverton"])
    assert courts.read_for(rules) is None and not list(courts.asked(POD, rules, 100.0))


# --- which lots are asked ---------------------------------------------------------


def test_a_lot_whose_width_nobody_measured_is_asked_by_its_street_line():
    court = next(c for _, c in _asked("or/clackamas/_unincorporated", "R7") if c.kind == dc.ALONG)
    narrow = next(c for d, c in _asked("or/clackamas/_unincorporated", "R7") if c.kind == dc.ALONG and d.parking.drive_walk)
    around = courts.yards(_rules("or/clackamas/_unincorporated", "R7"))
    assert courts.worth(court, None, 150.0, around, 70.0) and courts.worth(court, None, 150.0, around, 40.0)
    assert courts.worth(narrow, None, 150.0, around, 62.5) and not courts.worth(narrow, None, 150.0, around, 80.0)
    assert not courts.worth(narrow, None, 150.0, around)


def test_a_lot_too_shallow_for_the_zones_own_yards_is_not_asked():
    rules = _rules("or/washington/_unincorporated", "R-5")
    around = courts.yards(rules)
    assert around.rear_ft == rules.get("setback_rear_ft") == 15.0
    court = next(c for _, c in _asked("or/washington/_unincorporated", "R-5") if c.kind == dc.END)
    least = rules.get("setback_front_ft") + court.deep_ft + 15.0
    assert courts.worth(court, 77.0, least, around) and not courts.worth(court, 77.0, least - 5.0, around)
    # Where parking is kept out of the rear yard, the paving stops short of it.
    assert courts.yards(_rules("or/washington/cornelius", "R-7")).back_ft == _rules("or/washington/cornelius", "R-7").get("setback_rear_ft")


def _red(place, zone, *checks, **facts):
    from flats.score import flags

    lot = SimpleNamespace(facts=SimpleNamespace(**{"corner": False, "landlocked": False, **facts}))
    signed = SimpleNamespace(colour=flags.Colour.red, binds=[SimpleNamespace(check=c) for c in checks])
    return lot, SimpleNamespace(signed=signed, design=POD, rules=_rules(place, zone))


def test_a_lot_red_for_itself_too_is_not_screened_again():
    at = ("or/washington/_unincorporated", "R-5")
    assert dp.asks(*_red(*at, "fit_ft")) and dp.asks(*_red(*at, "fit_ft", "coverage_pct"))
    assert not dp.asks(*_red(*at, "fit_ft", "min_lot_area_sqft")) and not dp.asks(*_red(*at, "coverage_pct"))
    assert not dp.asks(*_red(*at, "fit_ft", corner=True))


def test_a_lot_nobody_measured_the_depth_of_is_read_by_its_area():
    place, zone = "or/clackamas/_unincorporated", "R10"
    seen = []

    def tried(depth):
        seen.clear()
        lot = _lot(place, zone, 78.0, depth, (15.0, 5.0, 20.0), lot_width_ft=None, lot_depth_ft=None)
        red = _red(place, zone, "fit_ft")[1]
        dp.checked(red, lot, POD, again=lambda here, asked: seen.append(asked.parking.drive_court) or None)
        return seen

    assert tried(140.0) and not tried(100.0)


# --- the screen -------------------------------------------------------------------


@pytest.mark.parametrize(("zone", "width", "depth", "yards", "word"), [
    ("R-7", 77.0, 105.0, (10.0, 5.0, 10.0), "drive_end"), ("R-7", 70.0, 130.0, (10.0, 5.0, 10.0), "drive_along"),
])
def test_a_cornelius_lot_gets_the_plan_green(zone, width, depth, yards, word):
    lot = _lot("or/washington/cornelius", zone, width, depth, yards)
    before = _again(lot, POD)
    assert before.signed.colour is Colour.red
    got = dp.checked(before, lot, POD, again=_again)
    assert got.signed.colour is Colour.green and got.drawing[dp.KEY] == word and dp.stands(got)
    # Parking is barred from the side yards: no car within 5 ft of a side line.
    x0, _, x1, _ = shapely.Polygon(got.drawing["court"]).bounds
    assert x0 >= X0 + 4.9 and x1 <= X0 + width - 4.9


def test_a_cornelius_lot_between_two_streets_is_not_asked_the_cars_in_line():
    lot = _lot("or/washington/cornelius", "R-7", 70.0, 130.0, (10.0, 5.0, 10.0))
    before = _again(lot, POD)
    lot = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, through_lot=True))
    seen = []
    dp.checked(before, lot, POD, again=lambda here, asked: seen.append(asked.parking.drive_court) or None)
    assert dc.ALONG not in seen
