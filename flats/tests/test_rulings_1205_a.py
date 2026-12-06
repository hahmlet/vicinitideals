"""Three of Steph's 2026-12-05 rulings, built (lane rulings-1205-a).

* ``2026-12-05-washco-parking-lot-definition``: Washington County's CDC
  defines no "parking lot", and its own uses make the pod's four-car court
  one, so CDC 408-2.1 C's "construction of new parking lots" owes the
  street connection inside the connectivity lands: RED there
  (``parking_lot_street``), a lot the lands' line cuts still held.
* ``2026-12-05-private-road-right-assumed``: a lot whose only street line is
  a doubtful private road is read on it, the right of use assumed, where the
  city counts private drives as streets; a severity-1 note, never a hold.
* ``2026-12-05-gateway-side-drive-is-between``: in Gateway a drive or lane
  past the building's side is between it and the street; on a lot with one
  frontage, no alley and no private road the lot is RED. East Corridor and
  Hollywood read the same words by analogy (coordinator calls), YELLOW only.
"""

from __future__ import annotations

import dataclasses
import json
import re

import pytest
from shapely.geometry import box

from flats.encode.load import load_trusted
from flats.geom import pdx_plan_parking as pp
from flats.geom import pdx_plan_rules as pr
from flats.ingest import quadfit
from flats.ingest.quadfit import PLAN_PARKING, lot_from_row, plan_parking_checked
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import OPTIONAL_FIELDS, field
from flats.rules.loader import load_rules
from flats.score.court_ban import (
    PARKING_LOT_STREET,
    PARKING_LOT_STREET_FIELD,
    parking_lot_street_check,
)
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import (
    CHECK_FIELD,
    PDX_PLAN_VEHICLE_AREA,
    ROAD_RIGHT_ASSUMED,
    STREET_UNCONFIRMED,
    Triage,
)
from flats.score.slack import SlackPolicy, Verdict
from flats.tests.test_hillsboro_pud_court import pod
from flats.tests.test_pdx_plan_parking import (  # noqa: F401  (fixtures)
    BUILDING,
    COURT_BEHIND,
    FAR_RAIL,
    FRONT,
    LANE_BESIDE,
    LOT,
    corpus,
    ended,
    policies,
)
from flats.tests.test_quadfit_bridge import _sans, behind
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

DOCS = "flats/provenance/docs/or/washington/_unincorporated"


@pytest.fixture(scope="module")
def register():
    import yaml

    return {r["id"]: r for r in yaml.safe_load(open("flats/config/rulings.yaml", encoding="utf-8"))}


@pytest.mark.parametrize(
    "rid",
    [
        "2026-12-05-gateway-side-drive-is-between",
        "2026-12-05-private-road-right-assumed",
        "2026-12-05-washco-parking-lot-definition",
        pp.EC_CALL,
        "2026-12-05-hollywood-side-between-coordinator-call",
        pp.SAME_AS_GATEWAY,
        "2026-12-06-private-road-green-without-paving",
    ],
)
def test_each_ruling_names_where_it_is_built(register, rid) -> None:
    entry = register[rid]
    assert entry.get("encoded_in")
    if rid.endswith("coordinator-call"):
        # Steph answered both on 2026-12-06: "Same as Gateway (red)".
        assert "COORDINATOR CALL" in entry["ruling"]
        assert entry["superseded_by"] == pp.SAME_AS_GATEWAY
    if rid.startswith("2026-12-06"):
        assert entry["source"] == "Steph 2026-12-06 (chat, question tool)"


# --- 1. Washington County: the court is a parking lot ------------------------

WASHCO = "or/washington/_unincorporated"
INSIDE = ("washington_local_street_connectivity",)
WASHCO_ZONES = ("R-5", "R-6", "R-9", "R-15", "R-24", "R-25+")


def _doc(name: str) -> list[str]:
    from pathlib import Path

    return (Path(DOCS) / name).read_text(encoding="utf-8").splitlines()


def test_the_field_is_an_optional_bool_read_by_a_check_no_relief_reaches() -> None:
    assert PARKING_LOT_STREET_FIELD in OPTIONAL_FIELDS
    assert field(PARKING_LOT_STREET_FIELD).kind == "bool"
    assert CHECK_FIELD[PARKING_LOT_STREET] == PARKING_LOT_STREET_FIELD
    assert PARKING_LOT_STREET in NO_ZONING_RELIEF


def test_silence_runs_nothing_and_a_court_owes_the_street() -> None:
    policy = SlackPolicy()
    assert parking_lot_street_check(rules(), pod(), policy) is None
    got = parking_lot_street_check(rules(**{PARKING_LOT_STREET_FIELD: True}), pod(), policy)
    assert got is not None and got.verdict is Verdict.fails
    off = parking_lot_street_check(rules(**{PARKING_LOT_STREET_FIELD: True}), pod("tuck_under"), policy)
    assert off is not None and off.verdict is Verdict.passes


def test_a_green_court_lot_turns_red_when_the_court_owes_a_street() -> None:
    lot = facts()
    assert run(lot, rules()).colour is Colour.green
    got = run(lot, rules(**{PARKING_LOT_STREET_FIELD: True}))
    assert check(got, PARKING_LOT_STREET).verdict is Verdict.fails
    assert got.colour is Colour.red


#: North Bethany: R-6 NB and R-15 NB take the row through `like`, R-9 NB and
#: R-24 NB state it (nb-connectivity, FOLLOWUPS 246, Map 19).
NB_ZONES = ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB")


@pytest.mark.parametrize("zone", (*WASHCO_ZONES, *NB_ZONES))
def test_washco_owes_the_street_inside_the_lands_only(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(WASHCO, zone, INSIDE).get(PARKING_LOT_STREET_FIELD) is True
    assert corpus.resolve(WASHCO, zone).get(PARKING_LOT_STREET_FIELD) is None


@pytest.mark.parametrize("zone", (*WASHCO_ZONES, "R-9 NB", "R-24 NB"))
def test_the_value_quotes_408s_parking_lot_clause_and_on_site_streets(zone) -> None:
    held = load_rules()[WASHCO].zones[zone].values[PARKING_LOT_STREET_FIELD]
    text = " ".join(ProvenanceStore().quote(held.prov.quote).split()).lower()
    assert "parking lot" in text and "on-site streets shall be provided" in text


def test_the_cdc_defines_no_parking_lot_and_uses_the_words_of_the_court() -> None:
    """106-1.3 sends an undefined word to the dictionary; the whole CDC is
    searched for a definition of "parking lot" and none is found; its own
    uses call a drive serving four or fewer homes a parking lot driveway."""
    from pathlib import Path

    defined = re.compile(r"^\s*(106-\d+\s+)?parking lot\b[^.]*\.\s*(a|an|the|any)\b", re.I)
    for doc in Path(DOCS).glob("cdc.*.txt"):
        for line in doc.read_text(encoding="utf-8").splitlines():
            assert not defined.match(line), (doc.name, line)
    bethany = " ".join(_doc("cdc.390.north-bethany.txt")[3559:3567]).lower()
    assert "parking lot driveway" in bethany and "four or less residential units" in bethany
    c408 = " ".join(_doc("cdc.408.neighborhood-circulation.txt")[62:66]).lower()
    assert "parking lot" in c408
    streets = " ".join(_doc("cdc.408.neighborhood-circulation.txt")[341:344]).lower()
    assert "on-site streets shall be provided" in streets


# --- 2. The right to use a private road is assumed ----------------------------

ONLY_DRIVE = dict(
    street_kind_json=json.dumps([None, None, "drive_off_lot", None]),
    sans_drive_json=_sans(tier="D", edges=[]),
)


def test_a_lot_on_only_a_private_road_is_read_on_it_where_the_city_counts_drives(corpus) -> None:  # noqa: F811
    lot = lot_from_row(behind(**ONLY_DRIVE), corpus.layers)
    assert lot.facts.road_right_assumed and not lot.facts.street_unconfirmed


@pytest.mark.parametrize("city", ["gresham", "canby", "tualatin"])
def test_a_city_that_does_not_count_drives_keeps_the_hold(corpus, city) -> None:  # noqa: F811
    lot = lot_from_row(behind(jurisdiction=city, **ONLY_DRIVE), corpus.layers)
    assert lot.facts.street_unconfirmed and not lot.facts.road_right_assumed


def test_without_the_corpus_nothing_is_assumed() -> None:
    lot = lot_from_row(behind(**ONLY_DRIVE))
    assert lot.facts.street_unconfirmed and not lot.facts.road_right_assumed


def test_the_assumed_right_is_a_note_that_holds_no_green() -> None:
    plain = run(facts(), rules())
    assert plain.triage is Triage.green
    got = run(facts(road_right_assumed=True), rules())
    assert got.triage is Triage.green and STREET_UNCONFIRMED not in got.reasons
    flag = next(f for f in got.flags if f.code == "ACCESS-ROAD-RIGHT-ASSUMED")
    assert "title report" in flag.source and "not assumed paved" in flag.source
    # Steph 2026-12-06 "Green anyway": no paving record, still GREEN.
    assert "site visit" in flag.source
    assert ROAD_RIGHT_ASSUMED == "ROAD_RIGHT_ASSUMED"


def test_the_note_is_registered_below_the_yellow_line() -> None:
    import yaml

    flags = yaml.safe_load(open("flats/config/flags.yaml", encoding="utf-8"))
    types = flags.get("types", flags)
    entry = types["ACCESS-ROAD-RIGHT-ASSUMED"]
    assert entry["severity"] < flags.get("yellow_at_severity", 3)
    assert ROAD_RIGHT_ASSUMED in entry["raised_from"]


# --- 3. Gateway: beside the building is between --------------------------------


def test_a_lane_beside_the_building_is_between_and_a_court_behind_is_not() -> None:
    assert pp.beside_between(BUILDING, LANE_BESIDE, FRONT)
    assert not pp.beside_between(BUILDING, COURT_BEHIND, FRONT)
    # A court reaching less than 3 ft past the building's far face is not.
    assert not pp.beside_between(BUILDING, box(35, 98, 55, 150), FRONT)
    assert pp.beside_between(BUILDING, box(35, 90, 55, 150), FRONT)


def test_one_frontage_is_one_street_line_however_it_is_drawn() -> None:
    assert pp.one_frontage(FRONT)
    assert pp.one_frontage(((0.0, 0.0, 30.0, 0.0), (30.0, 0.0, 60.0, 3.0)))
    assert not pp.one_frontage(())
    corner = (*FRONT, (60.0, 0.0, 60.0, 200.0))
    assert not pp.one_frontage(corner)
    through = (*FRONT, (0.0, 200.0, 60.0, 200.0))
    assert not pp.one_frontage(through)


def test_gateway_reads_the_side_lane_between_east_corridor_takes_a_straight_one() -> None:
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    got = pp.misses(pp.GATEWAY, LOT, BUILDING, parts, FRONT, rail=FAR_RAIL)
    assert got and pp.STEPH_RULING in got[0] and "lane" in got[0]
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, FRONT, rail=FAR_RAIL) == []


def test_east_corridor_holds_a_side_court_and_a_bent_lane() -> None:
    side_court = box(35, 30, 58, 90)
    got = pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, [("court", side_court)], FRONT, rail=FAR_RAIL)
    assert got and pp.SAME_AS_GATEWAY in got[0]
    # An L-shaped lane to the court behind: not a straight line connection.
    bent = box(40, 0, 52, 120).union(box(0, 100, 52, 108))
    assert not pp.straight_enough(bent, COURT_BEHIND, FRONT)
    got = pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, [("court", COURT_BEHIND), ("lane", bent)], FRONT, rail=FAR_RAIL)
    assert got and pp.SAME_AS_GATEWAY in got[0]


def test_the_lane_and_drive_are_judged_straight_together() -> None:
    lane, drive = box(40, 20, 52, 110), box(40, 0, 52, 20)
    joined = pp.connection([("court", COURT_BEHIND), ("lane", lane), ("drive", drive)])
    assert pp.straight_enough(joined, COURT_BEHIND, FRONT)
    assert not pp.straight_enough(lane, COURT_BEHIND, FRONT)
    assert pp.connection([("court", COURT_BEHIND)]) is None
    kw = dict(alley=False, private_road=False)
    parts = [("court", COURT_BEHIND), ("lane", lane), ("drive", drive)]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, parts, FRONT, **kw) == []
    assert pp.barred(pp.GATEWAY, BUILDING, parts, FRONT, **kw)


def test_a_straight_lane_too_long_for_the_court_is_not_straight_enough() -> None:
    # 110 ft lane, court 50 ft from the street: past 120 percent of 50.
    assert pp.straight_enough(LANE_BESIDE, COURT_BEHIND, FRONT)
    near_court = box(5, 50, 38, 190)
    assert not pp.straight_enough(LANE_BESIDE, near_court, FRONT)
    # A lane touching no street line is never read straight.
    assert not pp.straight_enough(box(40, 10, 52, 110), COURT_BEHIND, FRONT)


def test_barred_only_on_one_gateway_frontage_with_no_other_way_in() -> None:
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    kw = dict(alley=False, private_road=False)
    assert pp.barred(pp.GATEWAY, BUILDING, parts, FRONT, **kw)
    # East Corridor (Steph 2026-12-06, same as Gateway): C.3.b's straight
    # lane to the court behind is granted; a side court or a bent lane fails.
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, parts, FRONT, **kw) == []
    side = [("court", box(35, 30, 58, 90))]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, side, FRONT, **kw)
    bent = box(40, 0, 52, 120).union(box(0, 100, 52, 108))
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, [("court", COURT_BEHIND), ("lane", bent)], FRONT, **kw)
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, side, FRONT, alley=True, private_road=False) == []
    assert pp.barred(pp.GATEWAY, BUILDING, parts, FRONT, alley=True, private_road=False) == []
    assert pp.barred(pp.GATEWAY, BUILDING, parts, FRONT, alley=False, private_road=True) == []
    corner = (*FRONT, (60.0, 0.0, 60.0, 200.0))
    assert pp.barred(pp.GATEWAY, BUILDING, parts, corner, **kw) == []
    # Nothing between: nothing barred.
    assert pp.barred(pp.GATEWAY, BUILDING, [("court", COURT_BEHIND)], FRONT, **kw) == []


def test_a_barred_gateway_plan_is_red_with_the_bind(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: ())
    monkeypatch.setattr(pp, "max_lines", lambda file=pp.MAX_LINES: FAR_RAIL)
    seen: list[dict] = []

    def fake(district, building, parts, lines, **kw):
        seen.append(kw)
        return ["the lane stands between the building and the lot's only street"]

    monkeypatch.setattr(pp, "barred", fake)
    got = plan_parking_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.red
        assert PDX_PLAN_VEHICLE_AREA in x.reasons
        bind = next(b for b in x.binds if b.check == PDX_PLAN_VEHICLE_AREA)
        assert pp.STEPH_RULING in bind.source and "33.526.txt#L714-L726" in bind.source
    assert seen and seen[0]["private_road"] is False
    assert plan_parking_checked(got, lot) == got
    road = dataclasses.replace(lot, access=((0.0, 0.0, 1.0, 1.0),))
    plan_parking_checked(s, road)
    assert seen[-1]["private_road"] is True


def test_the_drawn_plan_on_one_frontage_is_barred_for_real(ended, monkeypatch) -> None:  # noqa: F811
    """No stand-in for the geometry: the corpus lot's own drawn plan (one
    street, no alley, no private road) read in Gateway parks or drives
    between the building and its only street, so it is RED."""
    lot, s = ended
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: ())
    monkeypatch.setattr(pp, "max_lines", lambda file=pp.MAX_LINES: FAR_RAIL)
    got = plan_parking_checked(s, lot)
    assert got.signed.triage is Triage.red and PDX_PLAN_VEHICLE_AREA in got.signed.reasons
    # Without the drive out to the street the lane reaches no street, so
    # East Corridor reads no straight connection and fails, saying why.
    ec = plan_parking_checked(s, dataclasses.replace(lot, plan_parking=pp.EAST_CORRIDOR))
    bind = next(b for b in ec.signed.binds if b.check == PDX_PLAN_VEHICLE_AREA)
    assert "33.521.txt#L332-L336" in bind.source and pp.SAME_AS_GATEWAY in bind.source


def test_east_corridor_takes_the_real_plans_straight_drive_and_lane(ended, monkeypatch) -> None:  # noqa: F811
    """With its real drive, the corpus plan's lane runs straight from the
    street past the building to the court behind: C.3.b grants it in East
    Corridor (33.521.txt#L332-L336), while Gateway still fails it."""
    lot, s = ended
    monkeypatch.setattr(pp, "max_lines", lambda file=pp.MAX_LINES: FAR_RAIL)
    ec = plan_parking_checked(s, dataclasses.replace(lot, plan_parking=pp.EAST_CORRIDOR))
    assert PDX_PLAN_VEHICLE_AREA not in ec.signed.reasons
    assert ec.signed.triage is Triage.green
    ga = plan_parking_checked(s, lot)
    assert ga.signed.triage is Triage.red and PDX_PLAN_VEHICLE_AREA in ga.signed.reasons


def test_an_unbarred_miss_stays_the_yellow_hold(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    monkeypatch.setattr(pp, "barred", lambda *a, **k: [])
    monkeypatch.setattr(pp, "misses", lambda *a, **k: ["the lane stands beside the building"])
    got = plan_parking_checked(s, lot)
    assert got.signed.triage is Triage.yellow
    assert any(f.code == PLAN_PARKING for f in got.signed.flags)
    assert PDX_PLAN_VEHICLE_AREA not in got.signed.reasons


def test_hollywood_holds_a_side_lane_on_a_sandy_site(monkeypatch) -> None:
    monkeypatch.setattr(pr, "line_on", lambda ln, named: "on")
    monkeypatch.setattr(pr, "access_misses", lambda *a, **k: [])
    monkeypatch.setattr(pr, "sandy_blvd", lambda: None)
    monkeypatch.setattr(pr, "named_streets", lambda d: None)
    got = pr.misses(
        pr.HOLLYWOOD, LOT, BUILDING, [("court", COURT_BEHIND), ("lane", LANE_BESIDE)], FRONT, (), 3000.0
    )
    assert any(pp.SAME_AS_GATEWAY in m and "lane" in m for m in got)
    assert not any("court" in m for m in got)


def test_hollywood_fails_on_one_sandy_frontage_with_no_other_way_in(monkeypatch) -> None:
    """Steph 2026-12-06, "Same as Gateway (red)": 33.536.300.C prohibits
    vehicle areas between the building and Sandy Boulevard."""
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    monkeypatch.setattr(pr, "sandy_blvd", lambda: None)
    monkeypatch.setattr(pr, "line_on", lambda ln, named: pr.ON)
    assert pr.barred(pr.HOLLYWOOD, BUILDING, parts, FRONT)
    assert pr.barred(pr.HOLLYWOOD, BUILDING, [("court", COURT_BEHIND)], FRONT) == []
    assert pr.barred(pr.HOLLYWOOD, BUILDING, parts, FRONT, ((0.0, 200.0, 60.0, 200.0),)) == []
    assert pr.barred(pr.HOLLYWOOD, BUILDING, parts, (*FRONT, (60.0, 0.0, 60.0, 200.0))) == []
    assert pr.barred(pr.SANDY, BUILDING, parts, FRONT) == []
    monkeypatch.setattr(pr, "line_on", lambda ln, named: pr.MAYBE)
    assert pr.barred(pr.HOLLYWOOD, BUILDING, parts, FRONT) == []


def test_a_barred_hollywood_plan_is_red_citing_its_section(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    hw = dataclasses.replace(lot, plan_parking=pr.HOLLYWOOD)
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: ())
    monkeypatch.setattr(pr, "misses", lambda *a, **k: [])
    monkeypatch.setattr(pr, "barred", lambda *a, **k: ["the lane stands between the building and Sandy Boulevard"])
    got = plan_parking_checked(s, hw)
    assert got.signed.triage is Triage.red and got.screening.triage is Triage.red
    bind = next(b for b in got.signed.binds if b.check == PDX_PLAN_VEHICLE_AREA)
    assert "33.536.txt" in bind.source and pp.SAME_AS_GATEWAY in bind.source


def test_the_reason_words_cover_the_new_codes() -> None:
    from app.api.routers.ui_flats import _CHECK_WORDS, _REASON_WORDS

    assert "Gateway" in _REASON_WORDS[PDX_PLAN_VEHICLE_AREA]
    assert "title" in _REASON_WORDS[ROAD_RIGHT_ASSUMED] or "right" in _REASON_WORDS[ROAD_RIGHT_ASSUMED]
    assert PARKING_LOT_STREET in _CHECK_WORDS

