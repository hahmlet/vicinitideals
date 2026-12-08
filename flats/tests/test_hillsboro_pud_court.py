"""Hillsboro: a parking court only in a PUD (``parking_court_prohibited``).

South Hillsboro 12.65.520.G and Witch Hazel Village South 12.68.520.E:
"Alternative access for residential development, such as court yards and
parking courts, may be approved as part of a PUD application". Steph
2026-11-28, a quadplex on an ordinary lot there: "Red". Encoded in the nine
South Hillsboro base zones under the drawn plan-district condition, and in
the seven WHVS base zones under the drawn ``whvs_plan_district`` (Figure
12.68.020-A: Metro's 2018 Witch Hazel Village South UGB addition plus the
figure's north-east square), the two districts joined by ``only_when``'s
any-of and the WHVS lot carrying its own citation through a variant.
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely
import yaml
from shapely.geometry import box

from flats.designs.model import Design
from flats.encode.load import load_trusted
from flats.geom.drawn import load_area, observed_drawn
from flats.rules.conditions import CONDITIONS, DRAWN_CONDITIONS
from flats.rules.resolver import Verdict as RuleVerdict
from flats.score import relief
from flats.score.configure import configure
from flats.score.screen import screen
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import OPTIONAL_FIELDS, field
from flats.rules.loader import load_rules
from flats.score.court_ban import PARKING_COURT, PARKING_COURT_FIELD, parking_court_check
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import CHECK_FIELD
from flats.score.slack import SlackPolicy, Verdict
from flats.tests.test_round2_rulings import DESIGN, check, facts, fit, rules, run

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
INSIDE = ("south_hillsboro_plan_district",)
SOUTH_HILLSBORO_ZONES = ("R-10", "R-8.5", "R-7", "R-6", "R-4.5", "MR-1", "MR-2", "MR-3", "MU-VTC")
WHVS = "whvs_plan_district"
SOUTH = "south_hillsboro_plan_district"
#: Table 12.68.020-1, 12.68.020.txt#L7-L12.
WHVS_ZONES = ("R-10", "R-8.5", "R-7", "R-6", "R-4.5", "MR-1", "MR-2")
WHVS_FILE = "or/washington/hillsboro/whvs-plan-district.geojson"

POD = """
version: 1
label: Four-plex pod
typology: townhome_rear_court
footprint: {width_ft: 56, depth_ft: 36}
units: 4
stories: 2
height_ft: 26
parking: {stalls_per_unit: 1.0, config: rear_court}
delivery: {method: modular, crane_required: true, crane_reach_ft: 60}
"""


def pod(config: str = "rear_court") -> Design:
    body = yaml.safe_load(POD)
    body["parking"]["config"] = config
    return Design(**{**body, "id": "pod"})


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


# --- the rule ------------------------------------------------------------------


def test_the_field_is_an_optional_bool_read_by_a_check_no_relief_reaches() -> None:
    assert PARKING_COURT_FIELD in OPTIONAL_FIELDS
    assert field(PARKING_COURT_FIELD).kind == "bool"
    assert CHECK_FIELD[PARKING_COURT] == PARKING_COURT_FIELD
    assert PARKING_COURT in NO_ZONING_RELIEF


def test_silence_runs_nothing_and_a_court_fails_the_ban() -> None:
    policy = SlackPolicy()
    assert parking_court_check(rules(), pod(), policy) is None
    got = parking_court_check(rules(**{PARKING_COURT_FIELD: True}), pod(), policy)
    assert got is not None and got.verdict is Verdict.fails
    assert (got.observed, got.threshold) == (4.0, 0.0)


@pytest.mark.parametrize("config", ["tuck_under", "street_only"])
def test_a_design_with_no_court_on_the_lot_passes(config: str) -> None:
    got = parking_court_check(rules(**{PARKING_COURT_FIELD: True}), pod(config), SlackPolicy())
    assert got is not None and got.verdict is Verdict.passes


def test_a_green_court_lot_turns_red_under_the_ban() -> None:
    lot = facts()
    assert run(lot, rules()).colour is Colour.green
    got = run(lot, rules(**{PARKING_COURT_FIELD: True}))
    assert check(got, PARKING_COURT).verdict is Verdict.fails
    assert got.colour is Colour.red


# --- Hillsboro -------------------------------------------------------------------


@pytest.mark.parametrize("zone", SOUTH_HILLSBORO_ZONES)
def test_south_hillsboro_bans_the_court_inside_the_plan_district_only(corpus, zone) -> None:
    assert corpus.resolve(HILLSBORO, zone, INSIDE).get(PARKING_COURT_FIELD) is True
    assert corpus.resolve(HILLSBORO, zone).get(PARKING_COURT_FIELD) is None
    held = load_rules()[HILLSBORO].zones[zone].values[PARKING_COURT_FIELD]
    text = " ".join(ProvenanceStore().quote(held.prov.quote).split())
    assert "parking courts, may be approved as part of a PUD application" in text


@pytest.mark.parametrize("zone", SOUTH_HILLSBORO_ZONES)
def test_the_court_fails_inside_and_is_not_asked_outside(corpus, zone) -> None:
    where = f"{HILLSBORO}"
    inside = parking_court_check(corpus.resolve(HILLSBORO, zone, INSIDE), pod(), SlackPolicy(), where)
    assert inside is not None and inside.verdict is Verdict.fails
    outside = parking_court_check(corpus.resolve(HILLSBORO, zone), pod(), SlackPolicy(), where)
    assert outside is None


@pytest.mark.parametrize("zone", WHVS_ZONES)
def test_whvs_bans_the_court_inside_its_plan_district_and_cites_12_68(corpus, zone) -> None:
    inside = corpus.resolve(HILLSBORO, zone, (WHVS,))
    assert inside.get(PARKING_COURT_FIELD) is True
    quote = inside.values[PARKING_COURT_FIELD].prov.quote
    assert quote.startswith("or/washington/hillsboro/12.68/12.68.520.txt")
    text = " ".join(ProvenanceStore().quote(quote).split())
    assert "parking courts, may be approved as part of a PUD application" in text
    # South Hillsboro keeps its own citation; outside both, silence -- and
    # both districts are named, so a lot either line cuts leans on it.
    south = corpus.resolve(HILLSBORO, zone, (SOUTH,))
    assert south.values[PARKING_COURT_FIELD].prov.quote.startswith(
        "or/washington/hillsboro/12.65/12.65.520.txt"
    )
    outside = corpus.resolve(HILLSBORO, zone)
    assert outside.get(PARKING_COURT_FIELD) is None
    assert {SOUTH, WHVS} <= outside.gate_levers


@pytest.mark.parametrize("zone", ("MR-3", "MU-VTC"))
def test_whvs_does_not_reach_the_south_hillsboro_only_zones(corpus, zone) -> None:
    assert corpus.resolve(HILLSBORO, zone, (WHVS,)).get(PARKING_COURT_FIELD) is None
    assert WHVS not in corpus.resolve(HILLSBORO, zone).gate_levers


def test_only_when_is_any_one_of_its_districts(corpus) -> None:
    # The two districts never meet, so "all of them" would never hold.
    held = load_rules()[HILLSBORO].zones["MR-2"].values[PARKING_COURT_FIELD]
    assert set(held.only_when) == {SOUTH, WHVS}
    for one in ((SOUTH,), (WHVS,)):
        assert corpus.resolve(HILLSBORO, "MR-2", one).get(PARKING_COURT_FIELD) is True


# --- the WHVS boundary -------------------------------------------------------------


def test_the_whvs_area_is_a_drawn_site_fact_on_its_seven_base_zones(corpus) -> None:
    assert WHVS in DRAWN_CONDITIONS
    assert CONDITIONS[WHVS].kind == "site_fact" and CONDITIONS[WHVS].assume is None
    (area,) = [a for a in corpus.layers[HILLSBORO].drawn_areas.values() if a.condition == WHVS]
    assert area.file == WHVS_FILE
    assert set(area.zones) == set(WHVS_ZONES)
    # The 2018 UGB addition (150.7 acres) and the north-east square: about
    # 151.4 acres, one piece.
    traced = load_area(area.file)
    assert traced.geom_type == "Polygon"
    assert 151.0 < traced.area / 43560 < 151.8


def _probe(dx: float, dy: float, half: float = 40.0):
    c = load_area(WHVS_FILE).representative_point()
    return box(c.x + dx - half, c.y + dy - half, c.x + dx + half, c.y + dy + half)


def test_a_lot_inside_is_in_one_far_off_is_out_and_one_on_the_line_is_cut() -> None:
    area = load_area(WHVS_FILE)
    assert observed_drawn(_probe(0, 0), area) is True
    assert observed_drawn(_probe(0, 10_000), area) is False
    # A lot astride the straight east edge (the golf course line), half in.
    xmin, ymin, xmax, ymax = area.bounds
    mid_y = (ymin + ymax) / 2
    ray = shapely.LineString([(xmin - 10, mid_y), (xmax + 10, mid_y)])
    east_x = max(x for x, _ in shapely.get_coordinates(ray.intersection(area.boundary)))
    straddle = box(east_x - 40, mid_y - 40, east_x + 40, mid_y + 40)
    assert observed_drawn(straddle, area) is None


# --- the screen ----------------------------------------------------------------------

#: Off Hillsboro's Active Use streets, not a flag lot, outside South
#: Hillsboro; the driveway read clear of the spacing standards (FOLLOWUPS 205).
PLAIN = {
    "hillsboro_active_use_1": False,
    "hillsboro_active_use_2": False,
    "flag_lot": False,
    SOUTH: False,
    # rel12's Hillsboro 12.50.110 D.4 street-end fact (t3-hillsboro-stub2): the
    # plain lot is no stub street end (rel13 merge, 2026-11-28).
    "street_end_frontage_unread": False,
}


def _screen(corpus, observed: dict, zone: str = "MR-2"):
    # A measured depth (112.5 ft = 9,000 sq ft over the 80 ft frontage): since rel14-e
    # (FOLLOWUPS 234) an unmeasured depth the zone states holds the lot YELLOW.
    lot = facts(street_lines_ft=(80.0,), lot_sqft=9000, inside_ugb=True, driveway_spacing="clear",
                lot_depth_ft=112.5)
    cfg = configure(lot, DESIGN, observed={**PLAIN, **observed})
    got = corpus.resolve(HILLSBORO, zone, cfg.conditions)
    # The colour once the corpus is signed (flats.ingest.quadfit._if_signed).
    got = dataclasses.replace(got, verdict=RuleVerdict.trusted, untrusted=())
    return screen(
        got, lot, DESIGN, fit(), policy=SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(), config=cfg,
    )


def test_a_whvs_lot_with_a_court_is_red(corpus) -> None:
    got = _screen(corpus, {WHVS: True})
    assert check(got, PARKING_COURT).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_the_same_lot_outside_whvs_is_not_asked_and_stays_green(corpus) -> None:
    got = _screen(corpus, {WHVS: False})
    assert all(c.check != PARKING_COURT for c in got.checks)
    # 2026-12-08 (lane state-gaps, FOLLOWUPS 249): MR-2 allows no new detached
    # house (12.22.220), so OAR 660-046-0010(2)(b) keeps the state density
    # exemption out and the zone's 21.25 per net acre stands; the net area is
    # not measured, so the lot is held YELLOW on that fact alone, not the court.
    assert got.colour is Colour.yellow
    assert {f.code for f in got.flags} >= {"FACT-NET-DEVELOPABLE-AREA"}
    assert all(c.verdict is not Verdict.fails for c in got.checks)


def test_a_lot_the_whvs_line_cuts_is_held_never_green(corpus) -> None:
    got = _screen(corpus, {})
    assert got.colour is Colour.yellow
    assert "FACT-WHVS-PLAN-DISTRICT" in {f.code for f in got.flags}


def test_no_other_zone_or_city_bans_the_court() -> None:
    for jurisdiction, layer in load_rules().items():
        for name, zone in layer.zones.items():
            if PARKING_COURT_FIELD in zone.values:
                assert jurisdiction == HILLSBORO and name in SOUTH_HILLSBORO_ZONES, (
                    jurisdiction,
                    name,
                )
