"""Mapped stream, wetland, habitat and flood areas before placement
(FOLLOWUPS 42(b)/(c)).

quadfit reads every overlay's code and gives it an action: ``carve`` takes the
ground off the envelope, ``kill`` makes the lot a hearing, ``flag`` lets a
house go up with a permit. Until 2026-10-05 FLATS read the carves only, so a
lot touching a ``flag`` area passed GREEN with nothing said, and Milwaukie's
Willamette Greenway -- a hearing for every building -- did not stop a lot at
all. These hold each overlay to one reading in FLATS and keep any overlay
added to quadfit from going unread here.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from flats.ingest.sources import load_pipeline
from flats.ingest.quadfit import (
    GREENWAY_ANSWERS,
    GREENWAY_COLUMN,
    GREENWAY_COLUMNS,
    S5O_COLUMNS,
    lot_from_row,
    observed_facts,
)
from flats.provenance.store import ProvenanceStore
from flats.rules.conditions import CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.rules.resource_overlays import AREAS, BY_KEY, CLEARED, COLUMNS, EXEMPT, PERMITS, TRACED, permits_on, red_on
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_RESOURCE, MAPPED_OPEN_SPACE, Triage
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_screen import LOT, run

OVERLAYS = Path(__file__).resolve().parents[2] / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml"

#: quadfit's kills FLATS reads as use rules rather than as a permit flag.
#: Portland's three environmental zones are both: a lot the z covers is RED
#: on 33.418 (``constrained_sites_overlay``), and one the z map leaves out
#: is a permit flag.
#: Milwaukie's and Oregon City's greenways were the two until Steph ruled a
#: lot needing either greenway permit YELLOW (2026-12-12, rulings.yaml
#: 2026-12-12-greenway-permit-yellow-*): both are flags now (PERMITS), and
#: Milwaukie's use rule on ``willamette_greenway_zone`` stays beside its flag.
KILLS_AS_FACTS: dict[str, str] = {}

MILWAUKIE = "or/clackamas/milwaukie"
OREGON_CITY = "or/clackamas/oregon-city"
#: Every Oregon City zone that opens the fourplex, each closed in the WRG.
OREGON_CITY_OPEN = ("R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2", "MUC-1", "MUC-2", "MUD", "C", "WFDD")
GREENWAY = "willamette_greenway_zone"


@pytest.fixture(scope="module")
def quadfit_specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


@pytest.fixture(scope="module")
def quadfit_overlays(quadfit_specs) -> dict[str, str]:
    return {k: o["action"] for k, o in quadfit_specs.items()}


@pytest.fixture(scope="module")
def layers():
    return load_rules()


@pytest.fixture(scope="module")
def rules(layers):
    return RuleSet(layers)


# --- every overlay quadfit reads has one reading here ---------------------


def test_every_quadfit_flag_overlay_is_a_permit_here(quadfit_overlays) -> None:
    flags = {k for k, action in quadfit_overlays.items() if action == "flag"}
    assert flags <= set(BY_KEY) | set(EXEMPT), sorted(flags - set(BY_KEY) - set(EXEMPT))


def test_an_exempt_overlay_is_measured_and_never_a_permit(quadfit_overlays) -> None:
    """West Linn's piped streams: on the map, in the net area, and released.

    WLCDC 32.040(F)(2) exempts "existing enclosed or piped sections of
    streams" from the chapter, so a lot touching one is not a closer look.
    quadfit still measures it, for the net-area deduction.
    """
    assert set(EXEMPT) <= {k for k, action in quadfit_overlays.items() if action == "flag"}
    assert not set(EXEMPT) & set(BY_KEY)
    assert "32.040(F)" in EXEMPT["west_linn_wra_piped"]
    assert permits_on({"ovl_west_linn_wra_piped": True}) == ()


def test_each_no_build_carve_keeps_its_permit_flag(quadfit_overlays) -> None:
    """Phase 2: the carve takes the ground; the flag keeps the paperwork.

    A lot whose pod clears a Clean Water Services corridor still owes the
    Service Provider Letter and the corridor planting, so the flag on the same
    map stays a closer look while the ``*_core`` twin takes the ground off.
    """
    twins = {
        "washington_cws_corridor_core": "washington_cws_corridor",
        "clackamas_hca_core": "clackamas_hca",
        "wilsonville_sroz_core": "wilsonville_sroz",
        "milwaukie_hca_core": "milwaukie_hca",
        "milwaukie_wqr_core": "milwaukie_wqr",
        "gladstone_hca_core": "gladstone_hca",
        "gladstone_wq_core": "gladstone_wq",
        "west_linn_rci_resource": "west_linn_rci",
        "metro_title3": "wood_village_wqr",
        "metro_title13": "wood_village_hca",
        "hillsboro_snro_core": "hillsboro_snro",
        "clackamas_landslide_core": "clackamas_landslide",
        "clackamas_landslide_scarp_core": "clackamas_landslide_scarp",
    }
    for carve, flag in twins.items():
        assert quadfit_overlays[carve] == "carve", carve
        assert quadfit_overlays[flag] == "flag", flag
        assert flag in BY_KEY and carve not in BY_KEY
    # Portland's zones are quadfit kills read here as permits (a lot the z map
    # leaves out); the resource areas inside them carve under their own keys.
    for zone in ("p", "c", "v"):
        carve, permit = f"pdx_ezone_{zone}_core", f"pdx_ezone_{zone}"
        assert quadfit_overlays[carve] == "carve" and quadfit_overlays[permit] == "kill"
        assert permit in BY_KEY and carve not in BY_KEY


#: The carves quadfit held before 2026-10-05, each with the flag on the same
#: map that keeps the lot a closer look once the pod clears it (FOLLOWUPS 50).
SITE_TWINS = {
    "gresham_hcra": "gresham_hcra_site",
    "gresham_wetlands": "gresham_wetlands_site",
    "troutdale_veco": "troutdale_veco_site",
    "fairview_nrl": "fairview_nrl_site",
    "west_linn_wra_stream": "west_linn_wra_stream_site",
    "west_linn_wra_ephemeral": "west_linn_wra_ephemeral_site",
    "west_linn_wra_riparian": "west_linn_wra_riparian_site",
    "west_linn_wetlands": "west_linn_wetlands_site",
    "tualatin_nrpo": "tualatin_nrpo_site",
    "tualatin_stream_buffer": "tualatin_stream_buffer_site",
}

#: What decides whether two specs touch the same lots, with OverlaySpec's defaults.
_GEOMETRY = {
    "buffer_ft": 0,
    "keep_where": {},
    "within": None,
    "within_inset_ft": 0,
    "fill_holes": False,
    "holes_only": False,
    "jurisdictions": "all",
}


def _layer(spec: dict) -> str:
    return spec.get("source") or spec["key"]


def test_a_site_twin_draws_exactly_its_carve(quadfit_specs) -> None:
    """The flag must touch the lots the carve touches -- no more, no fewer.

    47 greens in the 2026-10-07 weekly sat on one of these carves with no
    flag, because nothing but the carve read the map. A twin that read a
    narrower buffer than its carve would let some of them through again.
    """
    for carve, twin in SITE_TWINS.items():
        c, t = quadfit_specs[carve], quadfit_specs[twin]
        assert c["action"] == "carve" and t["action"] == "flag", carve
        assert _layer(c) == _layer(t), carve
        for field, default in _GEOMETRY.items():
            assert c.get(field, default) == t.get(field, default), (carve, field)
        assert twin in BY_KEY and carve not in BY_KEY


def test_every_carve_is_either_flagged_on_the_site_or_cleared(quadfit_specs) -> None:
    """Each no-build map is read for what it asks of a site the pod clears.

    Either a flag reads the same layer (the paperwork is still owed: a
    Service Provider Letter, an NRO exemption form, a surveyed boundary), or
    CLEARED quotes the sentence confining the chapter to the area itself.
    """
    flagged_layers = {_layer(o) for o in quadfit_specs.values() if o["action"] in ("flag", "kill")}
    unread = [
        k for k, o in quadfit_specs.items()
        if o["action"] == "carve"
        and _layer(o) not in flagged_layers
        and not {w for w in ([o["within"]] if isinstance(o.get("within"), str) else o.get("within") or [])}
        & flagged_layers
        and k not in CLEARED
    ]
    assert unread == []
    assert all(quadfit_specs[k]["action"] == "carve" for k in CLEARED)
    assert not set(CLEARED) & set(BY_KEY)
    # a cleared carve with a flag on its own layer would be read twice, two ways
    assert not {_layer(quadfit_specs[k]) for k in CLEARED} & flagged_layers


def test_the_river_environmental_overlay_is_carved_and_asks_nothing_else(quadfit_specs) -> None:
    """PCC 33.475 (FOLLOWUPS 202, 2026-11-18): "e" takes the ground and no flag.

    Its only by-right path for a house caps disturbance inside it (440.O); a
    pod clear of it owes nothing under the chapter, and it is no z trigger
    (33.418.030.A names c, p and Pleasant Valley only).
    """
    spec = quadfit_specs["pdx_river_e"]
    assert spec["action"] == "carve" and spec["jurisdictions"] == ["portland"]
    assert spec.get("buffer_ft", 0) == 0 and "within" not in spec
    assert "pdx_river_e" in CLEARED and "pdx_river_e" not in BY_KEY
    assert "in the River Environmental overlay zone" in CLEARED["pdx_river_e"]
    assert permits_on({"ovl_pdx_river_e": True}) == ()
    held = load_pipeline().datasets["overlay_pdx_river_e"]
    assert held.url.endswith("/BPS_Zoning_Code_Layers/MapServer/110")


@pytest.mark.parametrize("carve", sorted(SITE_TWINS))
def test_a_lot_beside_an_older_carve_is_a_closer_look(carve) -> None:
    twin = SITE_TWINS[carve]
    assert permits_on({f"ovl_{twin}": True}) == (twin,)
    # the carve's own column says nothing: the ground is off, the permit is the twin's
    assert permits_on({f"ovl_{carve}": True}) == ()
    got = run(lot=replace(LOT, resource_permits=(twin,)))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow


def test_every_quadfit_kill_is_read_here(quadfit_overlays) -> None:
    kills = {k for k, action in quadfit_overlays.items() if action == "kill"}
    unread = kills - set(BY_KEY) - set(KILLS_AS_FACTS)
    assert unread == set(), sorted(unread)
    for fact in KILLS_AS_FACTS.values():
        assert CONDITIONS[fact].kind == "site_fact"


def test_no_permit_names_an_overlay_quadfit_does_not_measure(quadfit_overlays) -> None:
    assert set(BY_KEY) <= set(quadfit_overlays)
    # A carve is already off the envelope; flagging it as well would say the
    # ground is buildable with a permit when the code says it is not.
    carves = {k for k, action in quadfit_overlays.items() if action == "carve"}
    assert not carves & set(BY_KEY)


def test_the_bridge_reads_every_permit_column_and_the_greenway() -> None:
    assert set(COLUMNS) <= set(S5O_COLUMNS)
    assert GREENWAY_COLUMN in S5O_COLUMNS
    assert set(GREENWAY_COLUMNS.values()) <= set(S5O_COLUMNS)
    assert len(COLUMNS) == len(PERMITS) == len(BY_KEY)


# --- reading the columns ---------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, ("washington_habitat",)), (False, ()), (None, ()), (float("nan"), ())],
)
def test_a_permit_area_is_read_off_its_column(value, expected) -> None:
    assert permits_on({"ovl_washington_habitat": value}) == expected


def test_a_row_with_no_overlay_columns_says_nothing() -> None:
    assert permits_on({}) == ()


def test_the_bridge_carries_the_areas_onto_the_lot() -> None:
    got = lot_from_row(row(ovl_fema_sfha=True, ovl_washington_cws_corridor=True))
    assert set(got.facts.resource_permits) == {"fema_sfha", "washington_cws_corridor"}
    assert lot_from_row(row()).facts.resource_permits == ()


# --- the screen ------------------------------------------------------------


def test_a_clean_lot_on_a_permit_area_is_a_closer_look_not_green() -> None:
    clean = run()
    assert clean.triage is Triage.green

    got = run(lot=replace(LOT, resource_permits=("washington_habitat",)))
    assert got.triage is Triage.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    assert got.colour is flag_plan.Colour.yellow
    [held] = [f for f in got.flags if f.code == "RESOURCE-PERMIT"]
    assert held.key.split(flag_plan.SEP)[-1] == "washington_habitat"


def test_each_area_is_its_own_question() -> None:
    got = run(lot=replace(LOT, resource_permits=("fema_sfha", "clackamas_hca")))
    keys = {f.key.split(flag_plan.SEP)[-1] for f in got.flags if f.code == "RESOURCE-PERMIT"}
    assert keys == {"fema_sfha", "clackamas_hca"}


def test_portland_s_1996_flood_area_is_the_same_closer_look_as_fema_s_fringe() -> None:
    """PCC 24.50.040 E adopts the City's Composite February 1996 Flood
    Inundation Area beside the FIRMs, under the same chapter's conditions
    (FOLLOWUPS 202): a lot on it is YELLOW, as in the FEMA fringe (ruling
    2026-10-06-fema-fringe-stays-yellow), and says which map put it there."""
    area = BY_KEY["pdx_flood_1996"]
    assert "24.50.040 E" in area.cite and "1996" in area.words
    assert area.column in S5O_COLUMNS

    inside = lot_from_row(row(ovl_pdx_flood_1996=True)).facts
    assert inside.resource_permits == ("pdx_flood_1996",)
    got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    [held] = [f for f in got.flags if f.code == "RESOURCE-PERMIT"]
    assert held.key.split(flag_plan.SEP)[-1] == "pdx_flood_1996"
    fema_only = run(lot=replace(LOT, resource_permits=("fema_sfha",)))
    assert (fema_only.triage, fema_only.colour) == (got.triage, got.colour)

    # outside the area, and a row s5o wrote before the layer existed: nothing said
    assert lot_from_row(row(ovl_pdx_flood_1996=False)).facts.resource_permits == ()
    assert lot_from_row(row()).facts.resource_permits == ()


def test_fema_and_the_1996_area_stay_two_answers() -> None:
    both = lot_from_row(row(ovl_fema_sfha=True, ovl_pdx_flood_1996=True)).facts
    assert set(both.resource_permits) == {"fema_sfha", "pdx_flood_1996"}
    got = run(lot=replace(LOT, resource_permits=both.resource_permits))
    keys = {f.key.split(flag_plan.SEP)[-1] for f in got.flags if f.code == "RESOURCE-PERMIT"}
    assert keys == {"fema_sfha", "pdx_flood_1996"}
    assert got.triage is Triage.yellow


def test_the_1996_area_is_measured_on_portland_only(quadfit_specs) -> None:
    spec = quadfit_specs["pdx_flood_1996"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["portland"]
    # the FEMA fringe the flag mirrors reaches everywhere; this map is the City's alone
    assert quadfit_specs["fema_sfha"]["jurisdictions"] == "all"


def test_the_flag_holds_the_lot_at_yellow() -> None:
    kind = flag_plan.registry()["RESOURCE-PERMIT"]
    assert kind.severity >= flag_plan.colour_rules().yellow_at_severity


# --- unincorporated Multnomah's Part 5 maps ---------------------------------


MULTCO = (
    "multco_flood_1996",
    "multco_sec",
    "multco_sec_s",
    "multco_sec_h",
    "multco_sec_wr",
    "multco_willamette_greenway",
    "multco_geologic_hazard",
)


@pytest.mark.parametrize("key", MULTCO)
def test_a_lot_on_a_multnomah_county_overlay_is_a_closer_look(key, quadfit_specs) -> None:
    """MCC Part 5 (FOLLOWUPS 232, 2026-11-29): each county overlay asks for a
    permit whose criteria nothing measures, so a lot it touches is YELLOW,
    never GREEN and never RED on the map alone."""
    area = BY_KEY[key]
    assert area.cite.startswith("MCC 39.5") and not area.red_ruling
    assert area.column in S5O_COLUMNS
    assert quadfit_specs[key]["jurisdictions"] == ["multnomah_unincorporated"]

    inside = lot_from_row(row(**{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    assert lot_from_row(row(**{area.column: False})).facts.resource_permits == ()


def test_the_county_s_1996_flood_area_is_its_own_answer_beside_fema_s() -> None:
    both = lot_from_row(row(ovl_fema_sfha=True, ovl_multco_flood_1996=True)).facts
    assert set(both.resource_permits) == {"fema_sfha", "multco_flood_1996"}


# --- Milwaukie's Willamette Greenway ---------------------------------------


def test_the_greenway_is_a_measured_site_fact_never_assumed() -> None:
    held = CONDITIONS[GREENWAY]
    assert held.kind == "site_fact" and held.assume is None


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_the_greenway_makes_the_fourplex_a_hearing(rules, zone) -> None:
    assert rules.resolve(MILWAUKIE, zone).get("quadplex_allowed") is True
    got = rules.resolve(MILWAUKIE, zone, conditions=[GREENWAY]).values["quadplex_allowed"]
    assert got.value is False
    assert [(set(w), v) for w, v, _ in got.relief] == [({GREENWAY, "conditional_use"}, True)]
    again = rules.resolve(MILWAUKIE, zone, conditions=[GREENWAY, "state_middle_housing"])
    assert again.get("quadplex_allowed") is False


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_the_greenway_quotes_its_sentence(layers, zone) -> None:
    held = layers[MILWAUKIE].zones[zone].values["quadplex_allowed"]
    [variant] = [v for v in held.variants if v.when == (GREENWAY,)]
    text = ProvenanceStore().quote(variant.prov.quote)
    assert "development permitted in the underlying zone, are conditional uses" in text
    assert "A greenway conditional use is required for all" in text


def test_no_other_zone_turns_on_the_greenway(layers) -> None:
    stray = [
        (name, zone, field)
        for name, layer in layers.items()
        for zone, z in layer.zones.items()
        for field, value in z.values.items()
        if any(GREENWAY in v.when for v in getattr(value, "variants", ()) or ())
        and not (name == MILWAUKIE and zone in {"R-MD", "R-HD"} and field == "quadplex_allowed")
        # DMU and GMU (encoded 2026-10-08) carry a Greenway variant on the
        # same field, but pointed the other way: `value: false` on the
        # unit-lots townhouse path (DMU also inside_mapped_use_area), because
        # 19.401.3 / 19.401.5.D make all development in the Greenway Zone a
        # conditional use and by-right only means no hearing variant. It can
        # only refuse the zone's one open path, never open anything.
        and not (name == MILWAUKIE and zone in {"DMU", "GMU"} and field == "quadplex_allowed")
        # Oregon City's WRG closed the fourplex on every open zone until Steph
        # 2026-12-12 made it a closer look: no zone turns on it there now.
    ]
    assert stray == []


@pytest.mark.parametrize(
    ("juris", "value", "expected"),
    [
        ("milwaukie", True, True),
        ("milwaukie", False, False),
        ("milwaukie", None, None),
        ("gladstone", True, None),
        # Another city's map is not this one: Milwaukie's column says nothing
        # about an Oregon City lot.
        ("oregon_city", True, None),
    ],
)
def test_the_bridge_answers_the_greenway_in_milwaukie_only(juris, value, expected) -> None:
    got = observed_facts(row(jurisdiction=juris, ovl_milwaukie_greenway=value))
    assert got.get(GREENWAY) is expected
    assert GREENWAY_ANSWERS == {"milwaukie", "oregon_city"}


# --- Oregon City's Willamette River Greenway (FOLLOWUPS 204 item 3) --------


@pytest.mark.parametrize(
    ("juris", "value", "expected"),
    [
        ("oregon_city", True, True),
        ("oregon_city", False, False),
        ("oregon_city", None, None),
        ("milwaukie", True, None),
        ("west_linn", True, None),
    ],
)
def test_the_bridge_answers_oregon_city_s_greenway_off_its_own_map(juris, value, expected) -> None:
    got = observed_facts(row(jurisdiction=juris, ovl_oregon_city_greenway=value))
    assert got.get(GREENWAY) is expected


@pytest.mark.parametrize("zone", OREGON_CITY_OPEN)
def test_oregon_city_s_greenway_no_longer_closes_the_fourplex(rules, zone) -> None:
    """OCMC 17.48.050: a Greenway permit for all developments, decided on
    judgement (17.48.080). It closed the use until Steph 2026-12-12 (rulings.yaml
    2026-12-12-greenway-permit-yellow-oregon-city): a lot needing the permit is
    YELLOW for a closer look, which the permit flag holds, not the use rule."""
    assert rules.resolve(OREGON_CITY, zone).get("quadplex_allowed") is True
    assert rules.resolve(OREGON_CITY, zone, conditions=[GREENWAY]).get("quadplex_allowed") is True


def test_oregon_city_s_greenway_quotes_its_sentences() -> None:
    from flats.score import cites

    area = cites.register().areas["oregon_city_greenway"]
    assert area.ruling == ("2026-12-12-greenway-permit-yellow-oregon-city",)
    text = " ".join(" ".join(ProvenanceStore().quote(q) for q in area.quote).split())
    assert "A Willamette River Greenway permit shall be required for all developments" in text
    assert "considerations shall be applicable to all Willamette River Greenway permits" in text
    assert "approved only if the following findings are made by the planning commission" in text


@pytest.mark.parametrize(
    ("key", "juris"), [("oregon_city_greenway", "oregon_city"), ("milwaukie_greenway", "milwaukie")]
)
def test_a_lot_in_either_city_greenway_is_a_closer_look(key, juris, quadfit_specs) -> None:
    """Steph 2026-12-12 (Duet batch 1, Q1.2 B): both greenways YELLOW for a
    closer look, as the county's is (2026-11-28-clackamas-greenway-yellow-within-100ft)."""
    spec = quadfit_specs[key]
    assert spec["action"] == "flag" and spec["jurisdictions"] == [juris]
    area = BY_KEY[key]
    assert not area.red_ruling and "2026-12-12-greenway-permit-yellow" in area.cite
    inside = lot_from_row(row(jurisdiction=juris, **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    # outside the greenway: nothing said
    assert lot_from_row(row(jurisdiction=juris, **{area.column: False})).facts.resource_permits == ()


def test_oregon_city_s_greenway_is_a_flag_on_oregon_city_only(quadfit_specs) -> None:
    spec = quadfit_specs["oregon_city_greenway"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["oregon_city"]
    assert "17.48.050" in spec["citation"]
    held = load_pipeline().datasets["overlay_oregon_city_greenway"]
    assert held.url.endswith("/WaterAndNaturalResources/MapServer/10")
    assert list(held.serves) == [OREGON_CITY]


# --- Oregon City's Geologic Hazards Overlay (FOLLOWUPS 204 item 2) ----------


def test_oregon_city_s_geologic_hazards_carve_the_core_and_flag_the_site(quadfit_specs) -> None:
    """OCMC 17.44.060.H: no pod, court or drive on a mapped landslide, its
    buffer or a 25 percent slope (two dwellings an acre; none over 35
    percent) -- carved. 17.44.025: the review reaches any property that
    contains a mapped area -- flagged, whole overlay, slope buffer included."""
    site, core = quadfit_specs["oregon_city_geohazard"], quadfit_specs["oregon_city_geohazard_core"]
    assert site["action"] == "flag" and core["action"] == "carve"
    assert site["jurisdictions"] == core["jurisdictions"] == ["oregon_city"]
    assert core["source"] == "oregon_city_geohazard" and core.get("buffer_ft", 0) == 0
    assert core["keep_where"] == {"IN_LANDSLIDE": ["Y"], "IN_LANDSLIDE_BUFFER": ["Y"], "IN_SLOPE": ["Y"]}
    assert "keep_where" not in site and "IN_SLOPE_BUFFER" not in core["keep_where"]
    assert "17.44.025" in site["citation"] and "H.2.a" in core["citation"]
    # the carve takes the ground and says nothing; the flag is the site's
    assert "oregon_city_geohazard" in BY_KEY and "oregon_city_geohazard_core" not in BY_KEY
    assert "oregon_city_geohazard_core" not in CLEARED
    assert permits_on({"ovl_oregon_city_geohazard_core": True}) == ()
    held = load_pipeline().datasets["overlay_oregon_city_geohazard"]
    assert held.url.endswith("/HazardsAndFloodInfo_PUBLIC/MapServer/11")
    assert {"IN_SLOPE", "IN_LANDSLIDE", "IN_LANDSLIDE_BUFFER"} <= set(held.fields)


def test_a_lot_holding_any_of_the_geologic_hazards_overlay_is_a_closer_look() -> None:
    """The pod clear of the carved ground still owes the 17.44 review, whose
    authority "may impose any conditions": YELLOW, as Happy Valley's steep
    slopes overlay is (ruling 2026-10-14-review-tiers)."""
    area = BY_KEY["oregon_city_geohazard"]
    assert "17.44.025" in area.cite and area.column in S5O_COLUMNS
    inside = lot_from_row(row(jurisdiction="oregon_city", ovl_oregon_city_geohazard=True)).facts
    assert inside.resource_permits == ("oregon_city_geohazard",)
    got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    slope = run(lot=replace(LOT, resource_permits=("happy_valley_slope",)))
    assert (slope.triage, slope.colour) == (got.triage, got.colour)
    # clear of the overlay, and a row s5o wrote before the layer existed: nothing said
    clear = lot_from_row(row(jurisdiction="oregon_city", ovl_oregon_city_geohazard=False)).facts
    assert clear.resource_permits == ()
    assert lot_from_row(row(jurisdiction="oregon_city")).facts.resource_permits == ()


def test_the_geologic_hazards_review_quotes_its_sentences() -> None:
    store = ProvenanceStore()
    doc = "or/clackamas/oregon-city/17.zoning.txt"
    trigger = " ".join(store.quote(f"{doc}#L10778-L10786").split())
    assert "on a property that contains an area mapped within the adopted Oregon City Geologic Hazards Overlay Zone" in trigger
    density = " ".join(store.quote(f"{doc}#L11121-L11142").split())
    assert "the density shall not exceed two dwelling units per acre" in density
    assert "within any portion of the mapped landslide or buffer zone" in density
    assert "development shall be prohibited" in density


# --- Portland's Scenic Resource overlay (FOLLOWUPS 204 item 1) --------------


def test_portland_s_scenic_overlay_is_flagged_not_carved(quadfit_specs) -> None:
    """PCC 33.480: the setback is a street line's (test_scenic_corridor.py);
    the overlay itself only makes the lot a closer look."""
    spec = quadfit_specs["pdx_scenic"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["portland"]
    assert "33.480.035" in spec["citation"]
    assert "pdx_scenic" in BY_KEY and "pdx_scenic" not in CLEARED
    held = load_pipeline().datasets["overlay_pdx_scenic"]
    assert held.url.endswith("/BPS_Zoning_Code_Layers/MapServer/137")


def test_happy_valley_s_nroz_reach_is_a_100_ft_twin_never_subtracted(quadfit_specs) -> None:
    """HV LDC 16.34.060.A.1 (FOLLOWUPS 204 item 2): only development clearly 100 ft
    or more from the NROZ skips map verification, so a lot within 100 ft is a closer
    look. A twin of the zone's layer, so the net-area rule still subtracts only the
    zone itself."""
    spec = quadfit_specs["happy_valley_nroz_reach"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["happy_valley"]
    assert spec["source"] == "happy_valley_nroz" and spec["buffer_ft"] == 100
    assert not quadfit_specs["happy_valley_nroz"].get("buffer_ft")
    assert "happy_valley_nroz_reach" in BY_KEY
    text = (Path(__file__).resolve().parents[2] / "flats/provenance/docs/or/clackamas/happy-valley/16.34/16.34.060.txt").read_text(encoding="utf-8").splitlines()
    assert "at least 100 feet from the NROZ" in text[11]
    assert "16.34.060.txt#L7,L12" in spec["citation"]


# --- Unincorporated Clackamas: landslides, the floodplain district and the
# --- open space of Map 4-06 (FOLLOWUPS 204) --------------------------------

COUNTY = "clackamas_unincorporated"
ZDO = "or/clackamas/_unincorporated"
OPEN_SPACE = "or/clackamas/_unincorporated/zdo-map-4-06-open-space.geojson"


@pytest.mark.parametrize(
    ("key", "layer"),
    [
        ("clackamas_landslide", "/SLIDO_Inventory/MapServer/11"),
        ("clackamas_landslide_scarp", "/SLIDO_Inventory/MapServer/3"),
    ],
)
def test_clackamas_s_mapped_landslides_carve_the_ground_and_flag_the_lot(quadfit_specs, key, layer) -> None:
    """ZDO 1003.02(A): no development in an area of land movement short of a
    Type II permit -- carved, as Oregon City's landslides are. A lot holding
    any of it whose pod stands clear still owes that permit -- flagged."""
    site, core = quadfit_specs[key], quadfit_specs[f"{key}_core"]
    assert site["action"] == "flag" and core["action"] == "carve"
    assert site["jurisdictions"] == core["jurisdictions"] == [COUNTY]
    assert core["source"] == key and core.get("buffer_ft", 0) == 0
    assert "keep_where" not in site and "keep_where" not in core
    assert "1003.02(A)" in site["citation"] and "1003.02(B)(5)" in site["citation"]
    assert "No development or grading shall be allowed" in core["citation"]
    assert key in BY_KEY and f"{key}_core" not in BY_KEY and f"{key}_core" not in CLEARED
    assert permits_on({f"ovl_{key}_core": True}) == ()
    held = load_pipeline().datasets[f"overlay_{key}"]
    assert held.url.endswith(layer) and held.bbox_4326 is not None
    # Sandy and Estacada name DOGAMI's map themselves (overlay-maps-204, 2026-12-08).
    assert list(held.serves) == [
        "or/clackamas/_unincorporated", "or/clackamas/gladstone", "or/clackamas/sandy",
        "or/clackamas/estacada", "or/washington/_unincorporated",
    ]


@pytest.mark.parametrize("key", ["gladstone_landslide", "gladstone_landslide_scarp"])
def test_gladstone_s_landslide_ground_is_flagged_never_carved(quadfit_specs, key) -> None:
    """GMC 17.58.020(2): a soils report or engineering study before the
    building permit on unstable soils -- a study, not a bar. Steph ruled
    2026-11-18 (2026-11-18-gladstone-landslide-yellow-note): a Gladstone lot
    holding state-mapped landslide ground is YELLOW with that note. The same
    SLIDO layers as unincorporated Clackamas, flagged only: no *_core twin."""
    site = quadfit_specs[key]
    county = key.replace("gladstone", "clackamas")
    assert site["action"] == "flag" and site["source"] == county
    assert site["jurisdictions"] == ["gladstone"]
    assert "17.58.020(2)" in site["citation"] and "2026-11-18-gladstone-landslide-yellow-note" in site["citation"]
    assert f"{key}_core" not in quadfit_specs
    assert not any(s.get("source") == county and s["action"] != "flag" and "gladstone" in s["jurisdictions"]
                   for s in quadfit_specs.values())
    area = BY_KEY[key]
    assert "17.58.020(2)" in area.cite and "building permit" in area.words and area.column in S5O_COLUMNS
    inside = lot_from_row(row(jurisdiction="gladstone", **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    assert "or/clackamas/gladstone" in load_pipeline().datasets[f"overlay_{county}"].serves


def test_a_clackamas_lot_holding_a_mapped_landslide_is_a_closer_look() -> None:
    """22E08CA03200's case: a debris-flow fan across one end, the pod clear of
    it. The permit's conditions "may be attached by the County": YELLOW, the
    colour Oregon City's geologic hazards and Happy Valley's slopes give."""
    for key in ("clackamas_landslide", "clackamas_landslide_scarp"):
        area = BY_KEY[key]
        assert "1003.02(A)" in area.cite and area.column in S5O_COLUMNS
        inside = lot_from_row(row(jurisdiction=COUNTY, **{area.column: True})).facts
        assert inside.resource_permits == (key,)
        got = run(lot=replace(LOT, resource_permits=inside.resource_permits))
        assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
        assert got.reasons == (CLOSER_LOOK_RESOURCE,)
        other = run(lot=replace(LOT, resource_permits=("oregon_city_geohazard",)))
        assert (other.triage, other.colour) == (got.triage, got.colour)
        assert lot_from_row(row(jurisdiction=COUNTY, **{area.column: False})).facts.resource_permits == ()
    assert lot_from_row(row(jurisdiction=COUNTY)).facts.resource_permits == ()


def test_the_mass_movement_rule_quotes_its_sentences() -> None:
    store = ProvenanceStore()
    doc = f"{ZDO}/zdo.1003.txt"
    bar = " ".join(store.quote(f"{doc}#L13").split())
    assert (
        "No development or grading shall be allowed in areas of land movement, slump or earth flow, "
        "or mud or debris flow, unless approved in a Type II application"
    ) in bar
    assert "a mass movement hazard area development permit is required" in bar
    assert (
        "Appropriate conditions of approval of development approved under this subsection may be "
        "attached by the County"
    ) in store.quote(f"{doc}#L19")
    assert "shall establish that the site is stable for the proposed use and development" in store.quote(f"{doc}#L21")
    source = " ".join(store.quote(f"{doc}#L47").split())
    assert (
        "The principal source of information for determining mass movement hazards is the State "
        "Department of Geology and Mineral Industries (DOGAMI) Bulletin 99 and accompanying maps"
    ) in source
    assert "to update the mass movement hazards data base" in source


def test_clackamas_s_floodplain_district_is_carved_and_the_fringe_flag_stays(quadfit_specs) -> None:
    """ZDO 845.01(3) prohibits the quadplex and the townhouse in the
    Floodplain Management District; 703.04 applies that district to FEMA's
    special flood hazard areas, and 703.05(J) makes paving and grading
    development. So the fringe is carved in the unincorporated county and
    nowhere else, and a lot it touches is still fema_sfha's closer look."""
    fmd, fringe = quadfit_specs["clackamas_fmd"], quadfit_specs["fema_sfha"]
    assert fmd["action"] == "carve" and fmd["source"] == "fema_sfha"
    assert fmd["jurisdictions"] == [COUNTY] and fmd.get("buffer_ft", 0) == 0
    assert fringe["action"] == "flag" and fringe["jurisdictions"] == "all"
    assert "fema_sfha" in BY_KEY and "clackamas_fmd" not in BY_KEY and "clackamas_fmd" not in CLEARED
    assert permits_on({"ovl_clackamas_fmd": True}) == ()
    others = [k for k, o in quadfit_specs.items() if o.get("source") == "fema_sfha" and o["action"] == "carve"]
    # rel13: Washington County, the same ban; rel14-b: Sandy (17.60.70 C);
    # 2026-12-05 (coverage wave 1, cov-wash): King City (KCMC 16.140.020).
    assert others == ["clackamas_fmd", "washington_flood_area", "sandy_flood_area", "king_city_flood_area"]
    text = fmd["citation"]
    assert "845.01(3)" in text and "703.04" in text and "703.05(J)" in text
    store = ProvenanceStore()
    ban = " ".join(store.quote(f"{ZDO}/zdo.845.txt#L17").split())
    assert "quadplexes, townhouses, and cottage clusters" in ban
    assert "is prohibited in the Floodplain Management District" in ban
    reach = " ".join(store.quote(f"{ZDO}/zdo.703.txt#L47").split())
    assert (
        "Section 703 applies to the FMD, which is applied to the special flood hazard areas (SFHAs) "
        "identified by the Federal Insurance Administration"
    ) in reach
    development = " ".join(store.quote(f"{ZDO}/zdo.703.txt#L81").split())
    assert "buildings or other structures, mining, dredging, filling, grading, paving, excavation" in development


def _open_space():
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / OPEN_SPACE).read_text(encoding="utf-8"))
    return doc, [(f["properties"], shape(f["geometry"])) for f in doc["features"]]


def test_clackamas_s_open_space_is_traced_off_map_4_06_and_says_how() -> None:
    """ZDO 1103.01 names three kinds of open space on Map IV-6; the county
    publishes no layer of it, so the file is the tracing and states how it
    was placed and how far off its edge can be."""
    [area] = [t for t in TRACED if t.key == "clackamas_open_space"]
    assert area.jurisdiction == COUNTY and area.file == OPEN_SPACE
    assert "1103.01" in area.cite and "1011.02" in area.cite
    assert area.red_ruling == "2026-11-18-clackamas-open-space-red"
    assert AREAS[area.key] is area and area.key not in BY_KEY
    assert set(AREAS) == set(BY_KEY) | {t.key for t in TRACED}
    doc, feats = _open_space()
    assert doc["drawn"] is True and "EPSG::2913" in doc["crs"]["properties"]["name"]
    assert {"map", "quote", "says", "traced", "placed", "edge", "not_held"} <= set(doc["source"])
    kinds: dict[str, list] = {}
    for props, geom in feats:
        assert geom.is_valid and not geom.is_empty
        kinds.setdefault(props["OS_CLASS"], []).append(props)
    assert {k: len(v) for k, v in kinds.items()} == {
        "major_hazard": 25,
        "resource_protection": 54,
        "public_community_use": 38,
    }
    # a traced line is 14 ft wide on the ground; the county's own polygons are not
    assert {p["EDGE_FT"] for k in ("major_hazard", "resource_protection") for p in kinds[k]} == {14}
    assert {p["EDGE_FT"] for p in kinds["public_community_use"]} == {0}
    store = ProvenanceStore()
    said = " ".join(store.quote(doc["source"]["quote"]).split())
    assert doc["source"]["says"] in said
    assert "applies to development that affects an open space resource described in Section 1011" in said
    plan = f"{ZDO}/zdo.1011.txt"
    assert "areas generally indicated as Open Space on Comprehensive Plan Map IV-6" in store.quote(f"{plan}#L3")
    assert "shall avoid disturbance of identified open space resources" in store.quote(f"{plan}#L65")
    assert "High-priority open space shall be preserved outright" in store.quote(f"{plan}#L67")
    assert "preserved to the maximum extent possible" in store.quote(f"{plan}#L73")


def test_a_clackamas_lot_on_the_traced_open_space_is_red_and_one_in_its_line_a_closer_look() -> None:
    """Steph 2026-11-18 (rulings.yaml 2026-11-18-clackamas-open-space-red):
    "if its free of mapped open space, it's available to be green. If it's
    touching open space, it's a red." Plainly on the traced area: RED
    outright. Within the 14 ft its drawn line is wide, on either side of
    that line -- a strip of overlap no deeper, or a gap no wider: the
    tracing cannot say whether the lot touches, a closer look (coordinator
    2026-11-18). Clear of it, or another jurisdiction's lot: nothing."""
    import shapely
    from shapely.geometry import box

    from flats.geom.drawn import TOUCH_SHRINK_FT
    from flats.ingest.quadfit import open_space_on, traced_permits_on
    from flats.score.screen import MAPPED_OPEN_SPACE, OPEN_SPACE_CHECK, UNFLAGGED_REASONS
    from flats.tests.test_screen import RuleVerdict, rules

    _, feats = _open_space()
    traced = [g for p, g in feats if p["EDGE_FT"] == 14]
    everything = shapely.union_all([g for _, g in feats])
    east = max(traced, key=lambda g: g.bounds[2])
    x = east.bounds[2]
    y = next(c[1] for part in getattr(east, "geoms", [east]) for c in part.exterior.coords if c[0] == x)
    spot = east.representative_point()
    key = ("clackamas_open_space",)

    def lot(x0: float, y0: float, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", COUNTY)
        return row(lot_wkb=shapely.to_wkb(box(x0, y0, x0 + 100, y0 + 50)), **over)

    def read(r: dict[str, object]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return open_space_on(r), traced_permits_on(r)

    inside = lot(spot.x - 50, spot.y - 25)
    beside = lot(x + 8, y - 25)  # 8 ft off the traced edge: inside the line's width
    clear = lot(x + 20, y - 25)  # 20 ft off: outside it
    assert everything.distance(shapely.from_wkb(beside["lot_wkb"])) == pytest.approx(8, abs=0.2)
    assert read(inside) == (key, ())
    assert read(beside) == ((), key)
    assert read(clear) == ((), ())
    # The touch is the one every overlay flag uses: the lot less a 0.5 ft rim,
    # so a lot line that only meets the traced edge is not on the open space.
    assert TOUCH_SHRINK_FT == 0.5
    assert read(lot(x, y - 25)) == ((), key)  # the lot line runs through the tracing's last point
    assert read(lot(x - 0.4, y - 25)) == ((), key)  # 0.4 ft over it: inside the rim
    # Over the traced line by less than the line is wide: the map only just
    # reaches the lot, which a tracing cannot tell from its own error.
    assert read(lot(x - 2, y - 25)) == ((), key)
    assert read(lot(x - 13, y - 25)) == ((), key)
    # Deeper than that into the lot: plainly on the open space.
    assert read(lot(x - 15, y - 25)) == (key, ())
    assert read(lot(x - 30, y - 25)) == (key, ())
    # A lot too narrow to hold 14 ft of anything, lying wholly inside the open
    # space: it is the lot that reaches into the area, and that is RED too.
    core = max(everything.buffer(-14).geoms, key=lambda g: g.area).representative_point()
    narrow = box(core.x - 10, core.y - 10, core.x + 10, core.y + 10)
    assert narrow.buffer(-14).is_empty and everything.contains(narrow.buffer(-TOUCH_SHRINK_FT))
    assert read(row(lot_wkb=shapely.to_wkb(narrow), jurisdiction=COUNTY)) == (key, ())
    assert read(lot(spot.x - 50, spot.y - 25, jurisdiction="happy_valley")) == ((), ())
    # a city lot the county's rules screen (a pocket) is reached through its home
    assert read(lot(spot.x - 50, spot.y - 25, jurisdiction="happy_valley", home_jurisdiction=COUNTY)) == (key, ())
    assert read(row(jurisdiction=COUNTY)) == ((), ())  # no shape, nothing measured
    # The county's own Public and Community Use polygons are held to the same
    # 14 ft on the inside: a lot plainly on one is on open space.
    public = max((g for p, g in feats if p["OS_CLASS"] == "public_community_use"), key=lambda g: g.area)
    at = public.representative_point()
    assert read(lot(at.x - 50, at.y - 25)) == (key, ())

    # In the line's width: the closer look, never GREEN, never RED.
    facts = lot_from_row(beside).facts
    assert (facts.open_space, facts.resource_permits) == ((), key)
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,) and got.binds == ()
    words = AREAS["clackamas_open_space"].words
    assert "only just reaches this lot's line, or stops just short of it" in words
    assert "14 ft" in words and "cannot say whether the lot touches" in words and "a person must look" in words
    # A strip of it along the lot line no deeper than the line is wide: the same closer look.
    facts = lot_from_row(lot(x - 13, y - 25)).facts
    assert (facts.open_space, facts.resource_permits) == ((), key)
    # Clear of it: nothing from this rule, the lot is what it was.
    assert (lot_from_row(clear).facts.open_space, lot_from_row(clear).facts.resource_permits) == ((), ())
    assert run().triage is Triage.green

    # On it: RED outright, on a lot that is otherwise GREEN -- nothing is
    # asked about what would fit beside the open space.
    held = lot_from_row(inside)
    assert (held.facts.open_space, held.facts.resource_permits) == (key, ())
    assert held.carve is None  # no ground is taken off: the lot is out, not cut down
    red = run(lot=replace(LOT, open_space=held.facts.open_space))
    assert red.triage is Triage.red and red.colour is flag_plan.Colour.red
    assert red.reasons == (MAPPED_OPEN_SPACE,) and MAPPED_OPEN_SPACE in UNFLAGGED_REASONS
    [bind] = red.binds
    assert bind.check == OPEN_SPACE_CHECK and bind.relief is None and bind.shortfall is None
    assert "2026-11-18-clackamas-open-space-red" in bind.source
    assert all(c.verdict.name != "fails" for c in red.checks)  # every standard is met; the ruling alone is the RED
    # The ruling is Steph's and not the zone's: an unverified zone cannot hold
    # the lot in "cannot tell".
    unread = run(rules(RuleVerdict.unverified), lot=replace(LOT, open_space=key))
    assert unread.triage is Triage.red and unread.colour is flag_plan.Colour.red
    assert [b.check for b in unread.binds] == [OPEN_SPACE_CHECK]
    # both together: a landslide column rides beside either reading
    both = lot_from_row({**inside, "ovl_clackamas_landslide": True}).facts
    assert (both.open_space, both.resource_permits) == (key, ("clackamas_landslide",))
    both = lot_from_row({**beside, "ovl_clackamas_landslide": True}).facts
    assert (both.open_space, both.resource_permits) == ((), ("clackamas_landslide", "clackamas_open_space"))


def test_open_space_is_on_a_lot_only_past_the_width_of_its_own_drawn_line(tmp_path, monkeypatch) -> None:
    """Whether a lot touches a traced area is a question of fact, and the
    tracing answers it only to the width of the line it was traced from
    (``EDGE_FT``). ``reaches_past_edge`` is two tests, because each alone
    misses a case: the area reaching further than that into the lot (a thin
    corridor across the middle of a lot does not survive being eroded), and
    the lot reaching further than that into the area (a narrow lot does not
    survive being inset)."""
    import json

    from shapely.geometry import Polygon, box, mapping

    from flats.geom import drawn

    def traced(name: str, edge: float, *shapes) -> str:
        feats = [{"type": "Feature", "properties": {"EDGE_FT": edge}, "geometry": mapping(g)} for g in shapes]
        (tmp_path / name).write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
        return name

    monkeypatch.setattr(drawn, "AREAS_ROOT", tmp_path)
    block = traced("thin-strip-block.geojson", 14, box(0, 0, 500, 500))
    assert drawn.edge_ft(block) == 14
    assert drawn.load_core_area(block).symmetric_difference(box(14, 14, 486, 486)).area < 1e-6

    def lot(x0: float, width: float = 100.0, depth: float = 100.0):
        return box(x0, 200, x0 + width, 200 + depth)

    assert not drawn.reaches_past_edge(lot(520), block)  # clear of it
    assert not drawn.reaches_past_edge(lot(500), block)  # shares the line
    assert not drawn.reaches_past_edge(lot(494), block)  # 6 ft of it along the lot line
    assert not drawn.reaches_past_edge(lot(486.2), block)  # 13.8 ft
    assert drawn.reaches_past_edge(lot(485.8), block)  # 14.2 ft: past the line's width
    assert drawn.reaches_past_edge(lot(300), block)  # wholly inside
    # a 20 ft wide lot wholly inside: nothing is left of it inset 14 ft, and it is on the area all the same
    assert lot(300, width=20).buffer(-14).is_empty
    assert drawn.reaches_past_edge(lot(300, width=20), block)
    # the same narrow lot with only its last 10 ft over the line: within the line's width of both lines
    assert not drawn.reaches_past_edge(lot(490, width=20), block)
    assert drawn.touches_area(lot(490, width=20), drawn.load_area(block))
    assert not drawn.reaches_past_edge(None, block)
    assert not drawn.reaches_past_edge(Polygon(), block)

    # A corridor 10 ft wide across the middle of a lot: eroded 14 ft it is
    # gone, yet it lies 45 ft inside the lot. On the lot.
    corridor = traced("thin-strip-corridor.geojson", 14, box(-200, 245, 800, 255))
    assert drawn.load_core_area(corridor).is_empty
    assert drawn.reaches_past_edge(lot(300), corridor)
    # the same corridor along the lot's edge, 9 ft deep: cannot be told from the line
    assert not drawn.reaches_past_edge(box(300, 246, 400, 346), corridor)

    # A file that states no line width holds every touch as a touch.
    exact = traced("thin-strip-exact.geojson", 0, box(0, 0, 500, 500))
    assert drawn.edge_ft(exact) == 0
    assert drawn.reaches_past_edge(lot(494), exact)
    assert not drawn.reaches_past_edge(lot(499.8), exact)  # inside the 0.5 ft rim
    assert not drawn.reaches_past_edge(lot(520), exact)


def test_steph_s_rulings_of_2026_11_18_stand_behind_the_clackamas_carves(quadfit_specs) -> None:
    """Asked whether the county's flood ban, its landslide permit and its
    open space review made a lot RED or a closer look, Steph ruled the flood
    ban and the slide ground RED where the building cannot stand clear and
    YELLOW where the lot only holds the ground, and open space RED on any
    lot that touches it. The carves make the first two REDs and the flags
    keep their YELLOW; the open space is a lot fact. Each names its ruling
    where it is declared, so none is read as a worker's judgement."""
    text = OVERLAYS.read_text(encoding="utf-8")
    slide, flood = "2026-11-18-clackamas-landslide-under-building-red", "2026-11-18-clackamas-flood-ban-red"
    space = "2026-11-18-clackamas-open-space-red"
    assert slide in text and flood in text
    for key in ("clackamas_landslide", "clackamas_landslide_scarp"):
        assert quadfit_specs[key]["action"] == "flag"  # holds some, building clear: YELLOW
        assert quadfit_specs[f"{key}_core"]["action"] == "carve"  # under the building: RED
        assert quadfit_specs[f"{key}_core"]["jurisdictions"] == [COUNTY]
    assert quadfit_specs["clackamas_fmd"]["action"] == "carve"
    assert quadfit_specs["clackamas_fmd"]["jurisdictions"] == [COUNTY]
    # the flood ruling is the county's use ban; the fringe is a flag everywhere
    assert quadfit_specs["fema_sfha"]["action"] == "flag"
    import flats.rules.resource_overlays as declared

    said = Path(declared.__file__).read_text(encoding="utf-8")
    assert slide in said and space in said
    # the open space is no quadfit overlay: the bridge reads it off the lot's shape
    assert not any("open_space" in key for key in quadfit_specs if key.startswith("clackamas"))
    assert {t.key: t.red_ruling for t in TRACED} == {
        "clackamas_open_space": space, "pdx_flood_edge": "", "clackamas_greenway": "",
        "wilsonville_greenway": "",
        "gladstone_greenway": "",
        "milwaukie_flood_metro": "",
        "west_linn_flood_metro": "",
        "west_linn_wra_wide": "",
        "west_linn_river_protection": "",
        "sandy_fsh_overlay": "",
        "canby_significant_wetland": "",
        "canby_hazard_overlay": "",
        "pdx_flood_edge_wide": "",
        "gresham_flood_edge": "",
        "beaverton_flood_edge": "",
        "oregon_city_flood_metro": "",
        "gladstone_flood_metro": "",
    }
    import flats.score.screen as screened

    assert space in Path(screened.__file__).read_text(encoding="utf-8")
    notes = (
        Path(__file__).resolve().parents[1] / "config" / "jurisdictions" / "or" / "clackamas" / "_unincorporated.yaml"
    ).read_text(encoding="utf-8")
    assert slide in notes and flood in notes and space in notes


PDX_EDGE = "or/multnomah/portland/flood-edge-24-50-050.geojson"


def test_portland_s_flood_edge_is_traced_off_the_ground_and_says_how() -> None:
    """PCC 24.50.050 extends FEMA's mapped flood area over ground at or below
    the base flood elevation (FOLLOWUPS 202, pdx-flood-left). No layer
    carries the extension, so it is traced off the lidar ground and FEMA's
    BFEs; the file states how and how far off its edge can be."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "pdx_flood_edge"]
    assert area.jurisdiction == "portland" and area.file == PDX_EDGE
    assert area.red_ruling == ""  # a closer look, as FEMA's own fringe is (2026-10-06)
    assert "24.50.050" in area.cite and "2026-10-06-fema-fringe-stays-yellow" in area.cite
    assert AREAS[area.key] is area and area.key not in BY_KEY
    doc = json.loads((AREAS_ROOT / PDX_EDGE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"] and not doc.get("drawn")
    src = doc["source"]
    assert {"rule", "quote", "says", "traced", "mapped_area", "bfe", "ground", "tolerance_ft", "edge"} <= set(src)
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said
    assert "When a structure is partially located in a flood hazard area, the entire structure is subject" in said
    assert src["tolerance_ft"]["lidar"] == 0.65
    feats = doc["features"]
    assert feats and src["stats"]["low"] > 0 and src["stats"]["none"] == 0  # every band cell had ground
    assert {f["properties"]["EDGE_FT"] for f in feats} == {7.0}
    assert {f["properties"]["HOW"] for f in feats} == {"dem_trace"}
    for f in feats[:200]:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty


def test_a_portland_lot_on_the_traced_flood_edge_is_a_closer_look() -> None:
    """A Portland lot the traced flood edge reaches, by any amount, is YELLOW
    (ruling 2026-10-06-fema-fringe-stays-yellow, the same closer look as the
    mapped fringe); never RED from this rule. Another city's lot, a lot
    clear of it, or a lot with no shape: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    feats = json.loads((AREAS_ROOT / PDX_EDGE).read_text(encoding="utf-8"))["features"]
    big = shape(max(feats, key=lambda f: f["properties"]["AREA_SQFT"])["geometry"])
    spot = big.representative_point()
    key = ("pdx_flood_edge",)

    def lot(x0: float, y0: float, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "portland")
        return row(lot_wkb=shapely.to_wkb(box(x0, y0, x0 + 50, y0 + 100)), **over)

    on = lot(spot.x - 25, spot.y - 50)
    assert traced_permits_on(on) == key and open_space_on(on) == ()
    assert traced_permits_on(lot(spot.x - 25, spot.y - 50, jurisdiction="gresham")) == ()
    assert traced_permits_on(row(jurisdiction="portland")) == ()  # no shape, nothing measured
    # far from any of it: a lot in the West Hills 1,000 ft above any flood elevation
    allf = shapely.union_all([shape(f["geometry"]) for f in feats])
    far = lot(7_620_000, 690_000)
    assert allf.distance(shapely.from_wkb(far["lot_wkb"])) > 100
    assert traced_permits_on(far) == ()
    facts = lot_from_row(on).facts
    assert facts.resource_permits == key and facts.open_space == ()
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
    assert "FEMA" in AREAS["pdx_flood_edge"].words and "survey" in AREAS["pdx_flood_edge"].words


# --- the same edge past Portland's band, and in Gresham and Beaverton (FOLLOWUPS 202) ---

#: key -> (jurisdiction, file, words the stored quote holds, EDGE_FT, HOW)
EDGE_TRACES = {
    "pdx_flood_edge_wide": (
        "portland", "or/multnomah/portland/flood-edge-24-50-050-wide.geojson",
        "the boundary of the special flood hazard area will be extended until it intercepts the elevation "
        "contour equal to the base flood elevation", {7.0}, {"dem_trace"},
    ),
    "gresham_flood_edge": (
        "gresham", "or/multnomah/gresham/flood-edge-5-0103.geojson",
        "The Manager shall determine the exact location of the boundaries of the areas of special flood "
        "hazards (for example, where there appears to be a conflict between a mapped boundary and actual "
        "field conditions)", {7.0}, {"dem_trace"},
    ),
    "beaverton_flood_edge": (
        "beaverton", "or/washington/beaverton/flood-edge-60-10-10.geojson",
        "a site where a floodplain is unclear or lacks an established elevation", {7.0, 0.0},
        {"dem_trace", "no_bfe_ring"},
    ),
}


@pytest.mark.parametrize("key", sorted(EDGE_TRACES))
def test_the_other_flood_edges_are_traced_the_same_way_and_say_so(key) -> None:
    """Gresham (GDC 5.0103) and Beaverton (BDC 60.10.10.1-2) send a conflict
    between FEMA's line and the ground to the city; Portland's 24.50.050
    extension runs past the 1,000 ft band it was first traced in. Each is
    traced as pdx_flood_edge is, a closer look, and the file says how. All
    stand on 1 m lidar since 2026-12-24 (FOLLOWUPS 501)."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    city, file, said_words, edges, hows = EDGE_TRACES[key]
    [area] = [t for t in TRACED if t.key == key]
    assert area.jurisdiction == city and area.file == file and area.red_ruling == ""
    assert "2026-10-06-fema-fringe-stays-yellow" in area.cite and "survey" in area.words
    assert AREAS[key] is area and key not in BY_KEY
    doc = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"] and not doc.get("drawn")
    src = doc["source"]
    assert {"rule", "quote", "says", "traced", "mapped_area", "bfe", "ground", "tolerance_ft", "edge", "clip"} <= set(src)
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said and said_words in said
    assert src["stats"]["low"] > 0 and src["stats"]["none"] == 0
    assert ("10 m DEM only" in src["ground"]) == (src["stats"]["lidar"] == 0)
    assert src["stats"]["coarse"] == 0  # no cell read off the 10 m DEM and its 3 ft tolerance
    feats = doc["features"]
    assert {f["properties"]["EDGE_FT"] for f in feats} == edges
    assert {f["properties"]["HOW"] for f in feats} == hows
    for f in feats[:300]:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty
    if key == "beaverton_flood_edge":
        ring = [f for f in feats if f["properties"]["HOW"] == "no_bfe_ring"]
        assert ring and {f["properties"]["RING_FT"] for f in ring} == {50.0}
        assert "no_bfe_ring" in src


#: The GREENs FOLLOWUPS 202 read as wrong (quadfit s2 lot shapes, EPSG:2913,
#: to 0.1 ft): Gresham 1S3E10CA -12200, 4.5 ft off an AE line on ground
#: below its BFE of 304 ft; Beaverton 1S116DA06200, ground 199.04 ft at an AE
#: BFE of 199; 1S116AC05500 and 1S116AC05900 beside Zone A, which has no BFE;
#: Portland 1S2E14DC -00100, 1,113 ft from FEMA's area, past the first band.
EDGE_GREENS = {
    "1S3E10CA  -12200": ("gresham", "gresham_flood_edge", (
        "POLYGON ((7707759.2 671999.3, 7707723.6 672045.3, 7707686.6 672090.3, 7707648.4 672134.2, "
        "7707988.9 672138.3, 7708046.8 672002.4, 7707759.2 671999.3))")),
    "1S116DA06200": ("beaverton", "beaverton_flood_edge", (
        "POLYGON ((7609744.3 670304.3, 7609708.9 670438.2, 7609904.3 670404, 7609918.4 670350.8, "
        "7609744.3 670304.3))")),
    "1S116AC05500": ("beaverton", "beaverton_flood_edge", (
        "POLYGON ((7608032.3 671692.2, 7608085.6 671614.6, 7607964.7 671619.9, 7607971.8 671782, "
        "7607973.3 671841.1, 7607973.3 671841.7, 7607973.3 671842.2, 7607973.4 671842.7, 7607973.5 671843.2, "
        "7607973.7 671843.6, 7607973.9 671844.1, 7607974.1 671844.5, 7607974.4 671845, 7607974.7 671845.4, "
        "7607975.1 671845.7, 7607975.5 671846.1, 7607975.9 671846.4, 7607976.3 671846.6, 7607976.7 671846.9, "
        "7607977.2 671847.1, 7607977.7 671847.2, 7607978.2 671847.3, 7607978.7 671847.4, 7607979.2 671847.4, "
        "7607979.7 671847.4, 7607980.2 671847.4, 7607980.7 671847.2, 7607981.2 671847.1, 7607981.7 671846.9, "
        "7607982.1 671846.7, 7607982.6 671846.4, 7607983 671846.1, 7608088.2 671762.8, 7608032.3 671692.2))")),
    "1S116AC05900": ("beaverton", "beaverton_flood_edge", (
        "POLYGON ((7608096.2 671193.7, 7607964.3 671199.5, 7607962.8 671199.6, 7607961.3 671199.9, "
        "7607959.9 671200.2, 7607958.5 671200.7, 7607957.1 671201.3, 7607955.8 671202.1, 7607954.5 671202.9, "
        "7607953.4 671203.8, 7607954.2 671222.2, 7607947.3 671222.5, 7607950.7 671300.2, 7608100.6 671293.6, "
        "7608096.2 671193.7))")),
    # Past the first 3,000 ft band (flood-202 2026-12-19): ground below the
    # 273 ft AH zone's level, reached on the 6,500 ft retrace.
    "1N3E32DC  -11700": ("gresham", "gresham_flood_edge", (
        "POLYGON ((7698533.1 682070.6, 7698545.8 682070.3, 7698544.6 682017.9, 7698543.3 681960, "
        "7698411.1 681963.6, 7698413.9 682073.8, 7698533.1 682070.6))")),
    "1S3E07AB  -07200": ("gresham", "gresham_flood_edge", (
        "POLYGON ((7693785.5 676058.4, 7693644.6 676062.3, 7693644.9 676072, 7693649.2 676257, "
        "7693789.8 676253.8, 7693785.5 676058.4))")),
    # Lidar replaced the 10 m DEM (2026-12-24, FOLLOWUPS 501): 1S2E14DC  -00100
    # stood here and is out, as higher ground lies between it and FEMA's area.
    "1S2E14DA  -00911": ("portland", "pdx_flood_edge_wide", (
        "POLYGON ((7683726.3 667594.2, 7683613.5 667597.2, 7683616.5 667677.2, 7683729.2 667674.2, "
        "7683726.3 667594.2))")),
}


@pytest.mark.parametrize("tlid", sorted(EDGE_GREENS))
def test_the_flood_edge_greens_are_a_closer_look(tlid) -> None:
    """Each is reached by its city's traced flood edge, and passes all else, so
    each is YELLOW, never RED. Another city's lot, or one with no shape:
    nothing."""
    import shapely

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on

    city, key, wkt = EDGE_GREENS[tlid]
    on = row(lot_wkb=shapely.to_wkb(shapely.from_wkt(wkt)), jurisdiction=city)
    assert key in traced_permits_on(on) and open_space_on(on) == ()
    assert traced_permits_on({**on, "jurisdiction": "tualatin"}) == ()
    assert traced_permits_on(row(jurisdiction=city)) == ()
    facts = lot_from_row(on).facts
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)


@pytest.mark.parametrize(("key", "file", "where", "fields", "says"), [
    (
        "oregon_city_flood_metro", "or/clackamas/oregon-city/17.42-metro-flood.geojson", "FEMA=1 OR FLOOD96=1",
        {"FEMA", "FLOOD96", "FEMA+FLOOD96"},
        "the water quality and flood management areas maps",
    ),
    (
        "gladstone_flood_metro", "or/clackamas/gladstone/17.29-metro-flood.geojson", "FLOOD96=1",
        {"FLOOD96", "FEMA+FLOOD96"},
        "Flood management areas also include lands that have physical or documented evidence of flooding "
        "within recorded history, including areas of inundation for the February 1996 flood",
    ),
])
def test_oregon_city_and_gladstone_take_metro_s_1996_flood_map(key, file, where, fields, says) -> None:
    """OCMC 17.42.020.B and GMC 17.29.030(3) put the February 1996 flood (and,
    in Oregon City, the water quality and flood management areas maps) in the
    flood management area; quadfit measured FEMA's line alone. Each file is
    Metro's Title 3 layer as published, EDGE_FT 0; Gladstone's only its 1996
    flood, the part the section names."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == key]
    assert area.file == file and area.red_ruling == ""
    assert "2026-10-06-fema-fringe-stays-yellow" in area.cite
    doc = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    src = doc["source"]
    assert "Title_3_Land" in src["layer"] and src["where"].startswith(where)
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said and says in said
    feats = doc["features"]
    assert {f["properties"]["FIELDS"] for f in feats} == fields
    assert {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty


# --- Gresham Development Code Article 5 (FOLLOWUPS 222, read 2026-11-28) ---

GRESHAM_DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "multnomah" / "gresham"

#: Article 5's carves, each with the flag on the same map that holds a lot
#: the pod clears: the HGRO (5.0210(A)(1): temporary disturbance outside it
#: too), the Butte scenic view district and the open space district.
GRESHAM_ART5_TWINS = {
    "gresham_hgro": ("gresham_hgro_site", "/Environmental/MapServer/9"),
    "gresham_butte_scenic": ("gresham_butte_scenic_site", "/Environmental/MapServer/6"),
    "gresham_open_space": ("gresham_open_space_site", "/Environmental/MapServer/4"),
}
GRESHAM_OPEN_SPACE_RED = "2026-11-28-gresham-open-space-red"


@pytest.mark.parametrize("carve", sorted(GRESHAM_ART5_TWINS))
def test_gresham_s_article_5_districts_carve_the_ground_and_mark_the_lot(quadfit_specs, carve) -> None:
    twin, layer = GRESHAM_ART5_TWINS[carve]
    c, t = quadfit_specs[carve], quadfit_specs[twin]
    assert c["action"] == "carve" and t["action"] == "flag"
    assert c["jurisdictions"] == t["jurisdictions"] == ["gresham"]
    assert _layer(t) == carve
    for field, default in _GEOMETRY.items():
        assert c.get(field, default) == t.get(field, default), (carve, field)
    assert twin in BY_KEY and carve not in BY_KEY and carve not in CLEARED
    assert permits_on({f"ovl_{carve}": True}) == ()
    held = load_pipeline().datasets[f"overlay_{carve}"]
    assert held.url.endswith(layer)


@pytest.mark.parametrize("twin", ["gresham_hgro_site", "gresham_butte_scenic_site"])
def test_a_lot_holding_gresham_s_hillside_or_butte_district_is_a_closer_look(twin) -> None:
    assert permits_on({f"ovl_{twin}": True}) == (twin,)
    assert red_on({f"ovl_{twin}": True}) == ()
    got = run(lot=replace(LOT, resource_permits=(twin,)))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow


def test_a_lot_touching_gresham_s_open_space_is_red_outright() -> None:
    """Steph 2026-11-18, "If it's touching open space, it's a red", extended to
    Gresham's Open Space Overlay by the coordinator 2026-11-28: no closer look,
    and RED whatever would fit clear of it."""
    key = "gresham_open_space_site"
    assert BY_KEY[key].red_ruling == GRESHAM_OPEN_SPACE_RED
    on = {f"ovl_{key}": True}
    assert permits_on(on) == () and red_on(on) == (key,)
    assert red_on({f"ovl_{key}": False}) == () and red_on({f"ovl_{key}": float("nan")}) == ()
    got = lot_from_row(row(**on))
    assert got.facts.open_space == (key,) and key not in got.facts.resource_permits
    assert lot_from_row(row()).facts.open_space == ()
    screened = run(lot=replace(LOT, open_space=(key,)))
    assert screened.triage is Triage.red and screened.reasons == (MAPPED_OPEN_SPACE,)
    # every other measured permit stays a closer look
    assert [p.key for p in PERMITS if p.red_ruling] == [key]


def test_a_sliver_of_gresham_open_space_is_no_touch() -> None:
    """The carve checks' tolerance (coordinator 2026-11-28, rel13): s5o flags
    only an overlap deeper than its 0.5 ft rim, and one under 1 sq ft of the
    lot does not count. An unmeasured area keeps the flag's RED."""
    from flats.rules.resource_overlays import RED_TOUCH_MIN_FT, RED_TOUCH_MIN_SQFT

    key = "gresham_open_space_site"
    assert (RED_TOUCH_MIN_FT, RED_TOUCH_MIN_SQFT) == (0.5, 1.0)
    assert red_on({f"ovl_{key}": True, f"ovl_{key}_sqft": 0.6}) == ()
    assert red_on({f"ovl_{key}": True, f"ovl_{key}_sqft": 1.0}) == (key,)
    assert red_on({f"ovl_{key}": True, f"ovl_{key}_sqft": 340.0}) == (key,)
    assert red_on({f"ovl_{key}": True, f"ovl_{key}_sqft": float("nan")}) == (key,)
    assert red_on({f"ovl_{key}": False, f"ovl_{key}_sqft": 340.0}) == ()
    got = lot_from_row(row(**{f"ovl_{key}": True, f"ovl_{key}_sqft": 0.4}))
    assert got.facts.open_space == () and key not in got.facts.resource_permits
    from flats.ingest.quadfit import S5O_COLUMNS

    assert f"ovl_{key}_sqft" in S5O_COLUMNS and len(set(S5O_COLUMNS)) == len(S5O_COLUMNS)


def test_the_gresham_open_space_ruling_is_registered_and_cites_steph_s_words() -> None:
    register = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8")
    )
    [entry] = [e for e in register if e["id"] == GRESHAM_OPEN_SPACE_RED]
    assert entry["scope"] == {"county": "multnomah", "city": "gresham"}
    assert "If it's touching open space, it's a red" in entry["ruling"]
    assert "extended by the coordinator" in entry["ruling"].lower()


def test_gresham_s_hillside_carve_is_the_high_slope_subarea_and_the_hgro_is_its_own(quadfit_specs) -> None:
    """Layer 8 is HSS alone; until 2026-11-28 it stood for the whole HGRO."""
    hss, hgro = quadfit_specs["gresham_hillside"], quadfit_specs["gresham_hgro"]
    assert hss["action"] == hgro["action"] == "carve"
    assert "5.0211(A)" in hss["citation"] and "5.0210(A)(1)" in hgro["citation"]
    assert hss["confidence"] == hgro["confidence"] == "verified"
    assert load_pipeline().datasets["overlay_gresham_hillside"].url.endswith("/Environmental/MapServer/8")
    # HSS is cleared because the HGRO's own flag holds every lot that touches it
    assert "prohibited in HSS" in CLEARED["gresham_hillside"]
    assert "gresham_hgro_site" in BY_KEY


def test_gresham_s_potential_resource_area_is_a_review_not_a_carve(quadfit_specs) -> None:
    """5.0703(A)(4)/(B): a property holding PRA owes a Type I wetland review
    that may find nothing, so the lot is a closer look and no ground is taken."""
    spec = quadfit_specs["gresham_pra"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["gresham"]
    assert "5.0703(A)(4)" in spec["citation"]
    assert not any(_layer(o) == "gresham_pra" and o["action"] == "carve" for o in quadfit_specs.values())
    assert load_pipeline().datasets["overlay_gresham_pra"].url.endswith("/Environmental/MapServer/13")
    assert permits_on({"ovl_gresham_pra": True}) == ("gresham_pra",)


@pytest.mark.parametrize(
    ("doc", "sentence"),
    [
        ("5.0200.hillside-geologic-risk.txt", "Triplex, Quadplex, Townhouses, and Cottage Clusters are prohibited in HSS."),
        ("5.0200.hillside-geologic-risk.txt", "all permanent and temporary"),
        ("5.0200.hillside-geologic-risk.txt", "Lands to be retained in a natural state shall be protected from damage during construction."),
        ("5.0700.natural-resource-overlay.txt", "Properties containing Potential Resource Areas are subject to Section 5.0703(B)."),
        ("5.0600.gresham-butte-scenic-view.txt", "Quadplexes"),
        ("5.0500.open-space-overlay.txt", "Affordable housing development under Section"),
    ],
)
def test_gresham_s_article_5_readings_rest_on_stored_text(doc, sentence) -> None:
    assert sentence in " ".join(GRESHAM_DOCS.joinpath(doc).read_text(encoding="utf-8").split())


def test_gresham_s_minimum_density_takes_off_the_whole_hgro_and_maximum_the_hss() -> None:
    """GDC 3.0100 "Density, Net": minimum density subtracts the Hillside and
    Geologic Risk Overlay, maximum density the High Slope Subarea."""
    held = (Path(__file__).resolve().parents[1] / "config" / "jurisdictions" / "or" / "multnomah" / "gresham.yaml").read_text(encoding="utf-8")
    assert "less: [gresham_hcra, gresham_hillside]" not in held
    assert held.count("less: [gresham_hcra, gresham_hgro]") == 30
    assert "may_less: [gresham_hillside]" in held


CLACK_WRG_FILE = "or/clackamas/_unincorporated/willamette-greenway-1976-100ft.geojson"
CLACK_WRG_RULING = "2026-11-28-clackamas-greenway-yellow-within-100ft"


def test_clackamas_greenway_band_is_the_state_line_buffered_100_ft() -> None:
    """ZDO 705 names no map; Steph 2026-11-28, "Yellow within 100 ft" of the
    state's 1976 Willamette River Greenway line. The file is that line
    buffered 100 ft, EDGE_FT 0, and says so."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "clackamas_greenway"]
    assert area.jurisdiction == "clackamas_unincorporated" and area.file == CLACK_WRG_FILE
    assert area.red_ruling == "" and CLACK_WRG_RULING in area.cite
    doc = json.loads((AREAS_ROOT / CLACK_WRG_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    assert CLACK_WRG_RULING in src["ruling"] and "AD_Willamette_River_Greenway" in src["line"]
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said and "(WRG) permit" in said
    feats = doc["features"]
    assert len(feats) == 6
    assert {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    assert {f["properties"]["BUFFER_FT"] for f in feats} == {100.0}
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty
    register = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8")
    )
    [entry] = [e for e in register if e["id"] == CLACK_WRG_RULING]
    assert "Yellow within 100 ft" in entry["ruling"]


def test_a_county_lot_within_100_ft_of_the_greenway_line_is_a_closer_look() -> None:
    """Within 100 ft of the line, on either side: YELLOW, never RED. 101 ft
    off, another jurisdiction's lot, or a lot with no shape: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / CLACK_WRG_FILE).read_text(encoding="utf-8"))
    band = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])
    # the band's own outer edge: a point on it is 100 ft from the line
    biggest = max((shape(f["geometry"]) for f in doc["features"]), key=lambda g: g.area)
    outline = biggest.geoms[0] if hasattr(biggest, "geoms") else biggest
    x, y = (float(v) for v in shapely.get_coordinates(outline.exterior)[0])
    key = ("clackamas_greenway",)

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "clackamas_unincorporated")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    near = box(x - 3, y - 3, x + 3, y + 3)
    assert band.intersection(near).area > 1
    on = lot(near)
    assert traced_permits_on(on) == key and open_space_on(on) == ()
    assert traced_permits_on(lot(near, jurisdiction="milwaukie")) == ()
    assert traced_permits_on(row(jurisdiction="clackamas_unincorporated")) == ()
    # a lot standing clear of the band
    far = box(x - 3, y - 3, x + 3, y + 3)
    step = 0.0
    while band.intersects(far.buffer(0.5)) and step < 5_000:
        step += 25.0
        far = box(x + step, y + step, x + step + 6, y + step + 6)
    assert not band.intersects(far.buffer(0.5))
    assert traced_permits_on(lot(far)) == ()
    facts = lot_from_row(on).facts
    assert facts.resource_permits == key and facts.open_space == ()
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


GL_WRG_FILE = "or/clackamas/gladstone/willamette-greenway-1976-100ft.geojson"
GL_WRG_RULING = "2026-12-05-gladstone-greenway-yellow-within-100ft"


def test_gladstone_greenway_band_is_the_state_line_buffered_100_ft() -> None:
    """GMC 17.28 (lane cov-clack-b, 2026-12-05): the GW district sits on a
    city map nobody publishes as data; the coordinator extended Steph's
    county "Yellow within 100 ft" to it. The file is the state's 1976 line
    buffered 100 ft round the city, EDGE_FT 0, and the register says it is a
    coordinator call, not Steph's."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "gladstone_greenway"]
    assert area.jurisdiction == "gladstone" and area.file == GL_WRG_FILE
    assert area.red_ruling == "" and GL_WRG_RULING in area.cite and CLACK_WRG_RULING in area.cite
    doc = json.loads((AREAS_ROOT / GL_WRG_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    assert GL_WRG_RULING in src["ruling"] and "AD_Willamette_River_Greenway" in src["line"]
    store = ProvenanceStore()
    said = " ".join(store.quote(src["quote"]).split())
    assert src["says"] in said and "Chapter 17.70 (conditional uses)" in said
    assert "Gladstone Plan and Zoning Map" in store.quote("or/clackamas/gladstone/17.28.greenway.txt#L27")
    assert "case-by-case basis" in store.quote("or/clackamas/gladstone/17.28.greenway.txt#L107")
    feats = doc["features"]
    assert len(feats) == 2
    assert {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    assert {f["properties"]["BUFFER_FT"] for f in feats} == {100.0}
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty
    register = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8")
    )
    [entry] = [e for e in register if e["id"] == GL_WRG_RULING]
    assert entry["ruling"].startswith("COORDINATOR CALL") and CLACK_WRG_RULING in entry["ruling"]
    assert entry["scope"] == {"county": "clackamas", "city": "gladstone"}


def test_a_gladstone_lot_within_100_ft_of_the_greenway_line_is_a_closer_look() -> None:
    """Within the band: YELLOW, never RED. A county lot on the same ground is
    the county's entry, not this one; a lot well clear: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / GL_WRG_FILE).read_text(encoding="utf-8"))
    band = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])
    key = ("gladstone_greenway",)

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "gladstone")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    p = band.representative_point()
    inside = box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)
    assert band.intersection(inside).area > 1
    on = lot(inside)
    assert traced_permits_on(on) == key and open_space_on(on) == ()
    assert "gladstone_greenway" not in traced_permits_on(lot(inside, jurisdiction="milwaukie"))
    far = box(*(v + 2000 for v in band.bounds[2:]), *(v + 2100 for v in band.bounds[2:]))
    assert not band.intersects(far.buffer(0.5))
    assert traced_permits_on(lot(far)) == ()
    facts = lot_from_row(on).facts
    assert facts.resource_permits == key and facts.open_space == ()
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


WV_WRG_FILE = "or/clackamas/wilsonville/willamette-river-greenway.geojson"


def test_wilsonville_greenway_is_the_city_layer_and_the_state_line_together() -> None:
    """WDC 4.504: the greenway boundary is the state's, "defined on the City
    of Wilsonville Zoning and Comprehensive Plan Maps" (FOLLOWUPS 232). The
    file is the city's adopted layer (its one hole filled) unioned with the
    faces where the state's 1976 line runs upland of it, EDGE_FT 0, plus
    what the city's June 2023 greenway map adds (traced, EDGE_FT 22), and it
    says so. No ruling makes it RED."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "wilsonville_greenway"]
    assert area.jurisdiction == "wilsonville" and area.file == WV_WRG_FILE
    assert area.red_ruling == ""
    assert "4.508" in area.cite and "4.514(.04)" in area.cite
    doc = json.loads((AREAS_ROOT / WV_WRG_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said
    assert "Map___Landuse_Dataset/FeatureServer/2" in src["city"]
    assert "AD_Willamette_River_Greenway" in src["line"]
    feats = doc["features"]
    # The city's June 2023 map (FOLLOWUPS 263 D15, 2026-12-13): the one traced
    # piece, its edge the drawn line's half-width plus the fit's residual.
    assert {f["properties"]["EDGE_FT"] for f in feats if f["properties"]["HOW"] != "map2023"} == {0.0}
    assert sorted({f["properties"]["HOW"] for f in feats}) == ["city", "lens", "map2023"]
    [drawn] = [f for f in feats if f["properties"]["HOW"] == "map2023"]
    assert drawn["properties"]["EDGE_FT"] == 22.0 and drawn["properties"]["FIT_P80_FT"] < 10
    assert 14 < shape(drawn["geometry"]).area / 43560 < 16
    assert "willamette-river-greenway-2023-06.map-only.pdf" in src["map2023"]
    assert "4.500 - 4.515" in src["map2023"]
    city = [shape(f["geometry"]) for f in feats if f["properties"]["HOW"] == "city"]
    assert len(city) == 2 and all(not g.interiors for g in city)
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty
    # the setback it rests on, and the conditional use, are printed where cited
    store = ProvenanceStore()
    assert "75 feet upland from the top of each bank" in " ".join(
        store.quote("or/clackamas/wilsonville/4/4.514.txt#L6").split()
    )
    assert "subject to a Conditional Use Permit" in " ".join(
        store.quote("or/clackamas/wilsonville/4/4.508.txt#L2-L3").split()
    )


def test_a_wilsonville_lot_in_the_greenway_is_a_closer_look_and_never_green() -> None:
    """Inside the city's polygon, or inside the strip where the state's line
    runs upland of it: YELLOW, never RED. Another city's lot, or a lot well
    clear of it: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / WV_WRG_FILE).read_text(encoding="utf-8"))
    key = ("wilsonville_greenway",)
    whole = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "wilsonville")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    def square_at(g) -> object:
        p = g.representative_point()
        return box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)

    city = max((shape(f["geometry"]) for f in doc["features"] if f["properties"]["HOW"] == "city"),
               key=lambda g: g.area)
    lens = max((shape(f["geometry"]) for f in doc["features"] if f["properties"]["HOW"] == "lens"),
               key=lambda g: g.area)
    assert lens.area / 43560 > 18
    drawn = max((shape(f["geometry"]) for f in doc["features"] if f["properties"]["HOW"] == "map2023"),
                key=lambda g: g.area)
    # a lot just outside the drawn piece, inside its 22 ft line, is reached too
    outside = drawn.buffer(15).difference(whole)
    near = square_at(max(getattr(outside, "geoms", [outside]), key=lambda g: g.area)).intersection(
        outside
    )
    for inside in (square_at(city), square_at(lens), square_at(drawn), near):
        on = lot(inside)
        assert traced_permits_on(on) == key and open_space_on(on) == ()
        assert traced_permits_on(lot(inside, jurisdiction="milwaukie")) == ()
    far = box(*(v + 2000 for v in whole.bounds[2:]), *(v + 2100 for v in whole.bounds[2:]))
    assert not whole.intersects(far)
    assert traced_permits_on(lot(far)) == ()
    facts = lot_from_row(lot(square_at(city))).facts
    assert facts.resource_permits == key
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


WL_CH28_FILE = "or/clackamas/west-linn/ch28-river-protection-hca.geojson"


def test_west_linn_river_protection_is_the_city_area_where_it_holds_an_hca() -> None:
    """WLCDC 28.030.A.3: a lot in the Willamette and Tualatin River Protection
    Area that holds an HCA needs the Chapter 28 permit (FOLLOWUPS 105 round 6).
    The file is the city's protection area intersected with Metro's HCA
    classes, EDGE_FT 0, and it says so. No ruling makes it RED."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "west_linn_river_protection"]
    assert area.jurisdiction == "west_linn" and area.file == WL_CH28_FILE
    assert area.red_ruling == ""
    assert "28.030.A.3" in area.cite and "28.110" in area.cite
    doc = json.loads((AREAS_ROOT / WL_CH28_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    said = " ".join(ProvenanceStore().quote(src["quote"]).split())
    assert src["says"] in said
    assert "WRG_TRP/MapServer/0" in src["area"] and "HCA/MapServer/1" in src["hca"]
    feats = doc["features"]
    assert {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    assert sorted(f["properties"]["HCA_VALUE"] for f in feats) == ["HIGH", "LOW", "MODERATE"]
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty


def test_a_west_linn_lot_on_river_habitat_is_a_closer_look_and_never_green() -> None:
    """Inside any HCA class of the protection area: YELLOW, never RED. Another
    city's lot, or a lot well clear of it: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / WL_CH28_FILE).read_text(encoding="utf-8"))
    key = "west_linn_river_protection"
    whole = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "west_linn")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    def square_at(g) -> object:
        part = max(getattr(g, "geoms", [g]), key=lambda q: q.area)
        p = part.representative_point()
        return box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)

    for f in doc["features"]:
        inside = square_at(shape(f["geometry"]))
        on = lot(inside)
        assert key in traced_permits_on(on) and open_space_on(on) == ()
        assert key not in traced_permits_on(lot(inside, jurisdiction="oregon_city"))
    far = box(*(v + 2000 for v in whole.bounds[2:]), *(v + 2100 for v in whole.bounds[2:]))
    assert not whole.intersects(far)
    assert traced_permits_on(lot(far)) == ()
    high = next(shape(f["geometry"]) for f in doc["features"] if f["properties"]["HCA_VALUE"] == "HIGH")
    facts = lot_from_row(lot(square_at(high))).facts
    assert key in facts.resource_permits
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


WASHCO = "washington_unincorporated"
WASHCO_FLOOD_RED = "2026-11-28-washington-flood-area-red"
WASHCO_SLIDE = "2026-11-28-washington-landslide-yellow-note"


def test_washington_county_s_flood_area_is_carved_like_clackamas(quadfit_specs) -> None:
    """CDC 421: a flood area is a floodplain or drainage hazard area (421-2.4),
    and in it only the listed uses are approved -- a house or a duplex on a
    pre-1984 parcel (421-5.1, 421-5.21), a parking area for adjacent
    multi-dwelling development (421-6.1); not the quadplex. Steph 2026-11-28,
    "Red, like Clackamas": the fringe is carved in the unincorporated county,
    and the lot keeps fema_sfha's closer look."""
    carve, fringe = quadfit_specs["washington_flood_area"], quadfit_specs["fema_sfha"]
    assert carve["action"] == "carve" and carve["source"] == "fema_sfha"
    assert carve["jurisdictions"] == [WASHCO] and carve.get("buffer_ft", 0) == 0
    assert fringe["action"] == "flag" and fringe["jurisdictions"] == "all"
    assert "washington_flood_area" not in BY_KEY and "washington_flood_area" not in CLEARED
    assert "421-2.4" in carve["citation"] and "421-5.21" in carve["citation"]
    store = ProvenanceStore()
    doc = "or/washington/_unincorporated/cdc.421.floodplain-drainage-hazard.txt"
    assert "Flood area. A floodplain or drainage hazard area" in store.quote(f"{doc}#L93")
    duplex = " ".join(store.quote(f"{doc}#L405-L409").split())
    assert "One Middle Housing Duplex" in duplex
    register = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    [entry] = [e for e in register if e["id"] == WASHCO_FLOOD_RED]
    assert "Red, like Clackamas" in entry["ruling"]


SANDY_FLOOD_RED = "2026-11-29-sandy-flood-area-red"


def test_sandy_s_flood_area_is_carved_like_washington_county(quadfit_specs) -> None:
    """SDC 17.60.70 C: "No new residential structures ... with the exception
    of Subsection 17.60.40.B.3." in the Area of Special Flood Hazard; B.3 is a
    single-family residence or duplex, and the FSH district takes in FEMA's
    special flood hazard areas (17.60.10 A). Coordinator 2026-11-29, by
    analogy to Steph's Washington County ruling (Steph confirmed the same day): the
    fringe is carved in Sandy, and the lot keeps fema_sfha's closer look."""
    carve, fringe = quadfit_specs["sandy_flood_area"], quadfit_specs["fema_sfha"]
    assert carve["action"] == "carve" and carve["source"] == "fema_sfha"
    assert carve["jurisdictions"] == ["sandy"] and carve.get("buffer_ft", 0) == 0
    assert fringe["action"] == "flag" and fringe["jurisdictions"] == "all"
    assert "sandy_flood_area" not in BY_KEY and "sandy_flood_area" not in CLEARED
    assert permits_on({"ovl_sandy_flood_area": True}) == ()
    assert "17.60.70 C" in carve["citation"] and "17.60.40 B.3" in carve["citation"]
    store = ProvenanceStore()
    doc = "or/clackamas/sandy/sdc.17.60.txt"
    ban = " ".join(store.quote(f"{doc}#L660").split())
    assert "No new residential structures" in ban and "17.60.40.B.3." in ban
    assert "Area of Special Flood Hazard" in ban
    assert "single-family residence or duplex" in store.quote(f"{doc}#L415")
    assert "areas of special flood hazard identified by the Federal Insurance Administration" in store.quote(
        f"{doc}#L62"
    )
    register = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    [entry] = [e for e in register if e["id"] == SANDY_FLOOD_RED]
    assert entry["kind"] == "ruling" and entry["scope"] == {"county": "clackamas", "city": "sandy"}
    # Steph confirmed the coordinator's call in chat 2026-11-29 ("Red (Recommended)").
    assert entry["source"].startswith("Steph 2026-11-29")


SANDY_FSH_FILE = "or/clackamas/sandy/fsh-overlay-17-60.geojson"


def test_sandy_s_fsh_overlay_is_the_city_layer_and_held_as_a_closer_look() -> None:
    """SDC 17.60.10: the chapter regulates lots the FSH Overlay District
    reaches, and its restricted development areas take a house or a duplex,
    not the fourplex (overlays-204, FOLLOWUPS 204). The file is the city's
    zoning-map layer as published, EDGE_FT 0. No ruling makes it RED."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "sandy_fsh_overlay"]
    assert area.jurisdiction == "sandy" and area.file == SANDY_FSH_FILE
    assert area.red_ruling == ""
    assert "17.60.10" in area.cite and "17.60.40 B.7" in area.cite and "17.60.60" in area.cite
    doc = json.loads((AREAS_ROOT / SANDY_FSH_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    store = ProvenanceStore()
    said = " ".join(store.quote(src["quote"]).split())
    assert src["says"] in said
    assert "Zoning_Web_Map_WFL1/FeatureServer/5" in src["layer"] and src["count"] == 18
    sec = "or/clackamas/sandy/17.60"
    assert "No development shall occur within the FSH overlay district" in store.quote(f"{sec}/17.60.10.txt#L18")
    assert "Permitted uses within restricted development areas are limited" in store.quote(
        f"{sec}/17.60.20.txt#L32"
    )
    assert "single-family residence or duplex" in store.quote(f"{sec}/17.60.20.txt#L60")
    assert "completely outside restricted development areas" in store.quote(f"{sec}/17.60.40.txt#L62")
    assert "or deny" in store.quote(f"{sec}/17.60.60.txt#L4")
    feats = doc["features"]
    assert len(feats) == 18 and {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    acres = sum(shape(f["geometry"]).area for f in feats) / 43_560
    assert 480 < acres < 500
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty


def test_a_sandy_lot_the_fsh_overlay_reaches_is_a_closer_look_and_never_green() -> None:
    """A Sandy lot any part of which the overlay reaches: YELLOW, never RED.
    Another city's lot on the same ground, or a Sandy lot well clear: nothing."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / SANDY_FSH_FILE).read_text(encoding="utf-8"))
    key = "sandy_fsh_overlay"
    whole = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "sandy")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    part = max(getattr(whole, "geoms", [whole]), key=lambda q: q.area)
    p = part.representative_point()
    inside = box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)
    assert key in traced_permits_on(lot(inside))
    assert key not in traced_permits_on(lot(inside, jurisdiction="estacada"))
    # A lot only its corner reaches is still reached: 17.60.10 regulates any
    # lot not entirely outside the district.
    bx = part.exterior.coords[0]
    corner = box(bx[0] - 99, bx[1] - 99, bx[0] + 1, bx[1] + 1)
    assert corner.intersects(whole) and not corner.within(whole)
    assert key in traced_permits_on(lot(corner))
    far = box(*(v + 2000 for v in whole.bounds[2:]), *(v + 2100 for v in whole.bounds[2:]))
    assert not whole.intersects(far)
    assert traced_permits_on(lot(far)) == ()
    facts = lot_from_row(lot(inside)).facts
    assert key in facts.resource_permits
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


CANBY_WETLAND_FILE = "or/clackamas/canby/significant-wetlands-50ft.geojson"


def test_canby_s_significant_wetlands_are_traced_off_the_city_s_sheet_and_grown_50_ft() -> None:
    """CMC 16.140.030 (FOLLOWUPS 204 item 2): a delineation for development within
    50 ft of a significant wetland. The adopted inventory is on file only; the city's
    2018 sheet is traced, registered to the city limits and grown 50 ft. Never red."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "canby_significant_wetland"]
    assert area.jurisdiction == "canby" and area.file == CANBY_WETLAND_FILE and area.red_ruling == ""
    assert "16.140.030" in area.cite and "16.140.050(1)" in area.cite
    doc = json.loads((AREAS_ROOT / CANBY_WETLAND_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    store = ProvenanceStore()
    assert src["says"] in " ".join(store.quote(src["quote"]).split())
    assert "2018-wetland_riparian-map.pdf" in src["map"] and "illustrative purposes only" in src["map"]
    assert "New development or expansion of existing development" in store.quote(
        "or/clackamas/canby/cmc.16.140.050.txt#L5"
    )
    feats = doc["features"]
    assert len(feats) == 8
    for f in feats:
        props = f["properties"]
        assert props["BUFFER_FT"] == 50.0 and props["EDGE_FT"] == 55.0
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty
        # grown 50 ft: the reach is larger than the wetland it was drawn from
        assert g.area > props["WETLAND_SQFT"]


def test_a_canby_lot_near_a_significant_wetland_is_a_closer_look() -> None:
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    doc = json.loads((AREAS_ROOT / CANBY_WETLAND_FILE).read_text(encoding="utf-8"))
    key = "canby_significant_wetland"
    whole = shapely.union_all([shape(f["geometry"]) for f in doc["features"]])

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "canby")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    p = whole.representative_point()
    inside = box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)
    assert key in traced_permits_on(lot(inside))
    assert key not in traced_permits_on(lot(inside, jurisdiction="sandy"))
    far = box(*(v + 2000 for v in whole.bounds[2:]), *(v + 2100 for v in whole.bounds[2:]))
    assert traced_permits_on(lot(far)) == ()
    facts = lot_from_row(lot(inside)).facts
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons


@pytest.mark.parametrize("key", ["washington_landslide", "washington_landslide_scarp"])
def test_washington_county_s_landslide_ground_is_flagged_like_gladstone(quadfit_specs, key) -> None:
    """CDC 410-4.1 B: an engineering geology report before the application on
    landslide-susceptible ground; no bar. The county's maps are not published,
    so the state's SLIDO layers stand in, as Gladstone's (coordinator
    2026-11-28): YELLOW with the note, flagged only, never carved."""
    site = quadfit_specs[key]
    source = key.replace("washington", "clackamas")
    assert site["action"] == "flag" and site["source"] == source
    assert site["jurisdictions"] == [WASHCO]
    assert "410-4.1 B" in site["citation"] and WASHCO_SLIDE in site["citation"]
    assert f"{key}_core" not in quadfit_specs
    area = BY_KEY[key]
    assert "geology report" in area.words and area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction=WASHCO, **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons
    report = " ".join(ProvenanceStore().quote(
        "or/washington/_unincorporated/cdc.410.grading-drainage.txt#L351-L356"
    ).split())
    assert "engineering geology report" in report



@pytest.mark.parametrize(
    ("key", "city", "buffer", "cite", "quote", "said"),
    [
        ("sandy_landslide", "sandy", None, "17.56.10",
         "or/clackamas/sandy/17.56/17.56.10.txt#L4", "with slope hazards mapped by the Department of Geology"),
        ("sandy_landslide_scarp", "sandy", None, "17.56.10",
         "or/clackamas/sandy/17.56/17.56.40.txt#L15-L16", "Engineering Geology Report required"),
        ("estacada_landslide", "estacada", 100, "16.68.030",
         "or/clackamas/estacada/emc.16.68.txt#L31", "that is within one hundred (100) feet"),
        ("estacada_landslide_scarp", "estacada", 100, "16.68.030",
         "or/clackamas/estacada/emc.16.68.txt#L15", "Bulletin 99"),
    ],
)
def test_sandy_and_estacada_flag_the_dogami_landslide_ground_their_codes_name(
    quadfit_specs, key, city, buffer, cite, quote, said
) -> None:
    """SDC 17.56.10 applies Sandy's hillside chapter to a parcel with DOGAMI-mapped
    slope hazards (a geology report for building on them); EMC 16.68.030 asks a
    geotechnical analysis of DOGAMI's landslide areas and all property within
    100 ft. Studies, no bar (overlay-maps-204, coordinator 2026-12-08): the state's
    SLIDO layers flag the lot, YELLOW, never carved, never RED."""
    site = quadfit_specs[key]
    source = "clackamas_landslide_scarp" if key.endswith("_scarp") else "clackamas_landslide"
    assert site["action"] == "flag" and site["source"] == source
    assert site["jurisdictions"] == [city] and site.get("buffer_ft") == buffer
    assert cite in site["citation"]
    assert f"{key}_core" not in quadfit_specs
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction=city, **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons
    assert said in " ".join(ProvenanceStore().quote(quote).split())
    # the state layers are fetched for the place (pipeline serves it)
    served = load_pipeline().datasets["overlay_" + source]
    assert f"or/clackamas/{city}" in served.serves


CANBY_H_FILE = "or/clackamas/canby/hazard-overlay-16-40.geojson"


def test_canby_s_hazard_overlay_is_held_off_the_county_zoning_layer() -> None:
    """CMC 16.40 (overlay-maps-204, FOLLOWUPS 204): beyond one house per lot, H is a
    conditional use with a floor a foot above base flood. The county's zoning layer
    carries Canby's H; a lot it reaches is a closer look, never red."""
    import json

    import shapely
    from shapely.geometry import box, shape

    from flats.ingest.quadfit import lot_from_row, traced_permits_on
    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "canby_hazard_overlay"]
    assert area.jurisdiction == "canby" and area.file == CANBY_H_FILE and area.red_ruling == ""
    assert "16.40.030 A" in area.cite and "16.40.020 A" in area.cite
    doc = json.loads((AREAS_ROOT / CANBY_H_FILE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"]
    src = doc["source"]
    store = ProvenanceStore()
    assert src["says"] in " ".join(store.quote(src["quote"]).split())
    assert "ZOVER = 'H'" in src["where"] and "JUR = 145" in src["where"]
    conditional = " ".join(store.quote("or/clackamas/canby/cmc.16.40.txt#L75-L80").split())
    assert "base floor elevations at least one foot above base flood levels" in conditional
    feats = doc["features"]
    assert sorted(f["properties"]["ZONE"] for f in feats) == ["CM", "M1", "M1", "R1"]
    for f in feats:
        props = f["properties"]
        assert props["ZOVER"] == "H" and props["EDGE_FT"] >= 10 and props["EDGE_FT"] >= props["FIT_P90_FT"]
        assert shape(f["geometry"]).is_valid
    whole = shapely.union_all([shape(f["geometry"]) for f in feats])

    def lot(geom, **over: object) -> dict[str, object]:
        over.setdefault("jurisdiction", "canby")
        return row(lot_wkb=shapely.to_wkb(geom), **over)

    p = whole.representative_point()
    inside = box(p.x - 10, p.y - 10, p.x + 10, p.y + 10)
    assert "canby_hazard_overlay" in traced_permits_on(lot(inside))
    assert "canby_hazard_overlay" not in traced_permits_on(lot(inside, jurisdiction="sandy"))
    far = box(*(v + 2000 for v in whole.bounds[2:]), *(v + 2100 for v in whole.bounds[2:]))
    assert "canby_hazard_overlay" not in traced_permits_on(lot(far))
    facts = lot_from_row(lot(inside)).facts
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_RESOURCE in got.reasons



# --- Metro's flood map in Milwaukie and West Linn (FOLLOWUPS 202, 222) -------

MIL_FLOOD = "or/clackamas/milwaukie/title18-metro-flood.geojson"
WL_FLOOD = "or/clackamas/west-linn/ch27-metro-flood.geojson"

#: The three lots pdx-flood-left found GREEN beside a flood line (Metro RLIS
#: taxlots, EPSG:2913, to 0.1 ft): Milwaukie 9340 SE Stanley, 0.3 ft off
#: FEMA's AE line; West Linn 1009 9th St, which Metro's FEMA copy covers and
#: the city's FMA layer touches at 0 sq ft; West Linn 18880 Nixon Ave, which
#: Metro's 1996 flood map reaches by 373 sq ft and the city layer misses.
FLOOD_GREENS = {
    "12E30AD04301": (
        "milwaukie", MIL_FLOOD,
        "POLYGON ((7662296 659120.3, 7662136.1 659125.4, 7662137.4 659190.4, 7662297.3 659185.3, 7662296 659120.3))",
    ),
    "31E02AC01201": (
        "west_linn", WL_FLOOD,
        "POLYGON ((7650282.6 617641.6, 7650219.7 617807.5, 7650318.5 617845, 7650417.3 617882.4, "
        "7650462.4 617763, 7650282.6 617641.6))",
    ),
    "21E24BA00300": (
        "west_linn", WL_FLOOD,
        "POLYGON ((7654788.7 635181.5, 7654778.2 635201, 7654769.4 635221.4, 7654762.3 635242.4, "
        "7654946 635291.7, 7654953.6 635225.7, 7654788.7 635181.5))",
    ),
}


@pytest.mark.parametrize(("key", "file", "quote", "says"), [
    (
        "milwaukie_flood_metro", MIL_FLOOD, "or/clackamas/milwaukie/18.flood-hazard.txt#L437",
        "The February 1996 flood inundation area identified by the Metro Water Quality and Flood "
        "Management Area maps are incorporated by reference",
    ),
    (
        "west_linn_flood_metro", WL_FLOOD, "or/clackamas/west-linn/02/02.030.txt#L461",
        "the area of inundation for the February 1996 flood",
    ),
])
def test_metro_s_flood_map_is_the_layer_the_code_adopts_and_says_so(key, file, quote, says) -> None:
    """Milwaukie's regulatory floodplain is FEMA's base flood OR the February
    1996 flood on Metro's maps (MMC 18.08.010, 18.12.020.B); West Linn's flood
    management area includes both (CDC 02.030). quadfit measured FEMA's line
    alone. Each file is Metro's Title 3 layer as published, EDGE_FT 0."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == key]
    assert area.file == file and area.red_ruling == ""  # a closer look, as FEMA's fringe is
    assert "2026-10-06-fema-fringe-stays-yellow" in area.cite
    assert AREAS[key] is area and key not in BY_KEY
    doc = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"] and not doc.get("drawn")
    src = doc["source"]
    assert "Title_3_Land" in src["layer"] and src["where"] == "FEMA=1 OR FLOOD96=1"
    store = ProvenanceStore()
    assert says in " ".join(store.quote(quote).split())
    feats = doc["features"]
    assert {f["properties"]["FIELDS"] for f in feats} == {"FEMA", "FLOOD96", "FEMA+FLOOD96"}
    assert {f["properties"]["EDGE_FT"] for f in feats} == {0.0}
    for f in feats:
        g = shape(f["geometry"])
        assert g.is_valid and not g.is_empty


def test_milwaukie_defines_its_floodplain_by_both_maps() -> None:
    said = " ".join(ProvenanceStore().quote("or/clackamas/milwaukie/18.flood-hazard.txt#L360-L368").split())
    assert "The land area inundated by the base flood on the Flood Insurance Rate Map (FIRM), or" in said
    assert "The land area inundated by the February 1996 flood on the Metro Water Quality and Flood Management Area maps" in said


@pytest.mark.parametrize("tlid", sorted(FLOOD_GREENS))
def test_the_three_flood_greens_are_a_closer_look(tlid) -> None:
    """Each was GREEN; each is on Metro's flood map past the 0.5 ft rim, so
    each is YELLOW, never RED. Another city's lot, or one with no shape:
    nothing."""
    import shapely

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on

    city, file, wkt = FLOOD_GREENS[tlid]
    [area] = [t for t in TRACED if t.file == file]
    on = row(lot_wkb=shapely.to_wkb(shapely.from_wkt(wkt)), jurisdiction=city)
    # 21E24BA00300 is also inside West Linn's wider WRA (west_linn_wra_wide)
    assert area.key in traced_permits_on(on) and open_space_on(on) == ()
    # 2026-12-05 (cov-clack-b): was "gladstone"; Gladstone's greenway band
    # (gladstone_greenway) now reaches the ground under 21E24BA00300, so a
    # city with no traced area stands in as the other jurisdiction
    other = "canby"
    assert traced_permits_on({**on, "jurisdiction": other}) == ()
    assert traced_permits_on(row(jurisdiction=city)) == ()
    facts = lot_from_row(on).facts
    assert area.key in facts.resource_permits
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)


# --- West Linn's WRA past quadfit's 65 ft carve (CDC 32 Table 32-2) ---------

WL_WIDE = "or/clackamas/west-linn/ch32-wra-steep-banks.geojson"

#: 21E13CD03500 (West Linn R-10), GREEN in run 137: 97 ft from a mapped
#: stream, past row A's 65 ft carve and inside row G's 100 ft (RLIS taxlot,
#: EPSG:2913, to 0.1 ft).
WL_WIDE_GREEN = (
    "POLYGON ((7653659.1 635609.1, 7653622.6 635513.9, 7653553.5 635543, 7653552.6 635543.3, "
    "7653613.8 635702.3, 7653693.7 635699, 7653659.1 635609.1))"
)


def _steep_banks():
    import importlib.util

    script = Path(__file__).resolve().parents[2] / "scripts" / "flats_west_linn_steep_banks.py"
    spec = importlib.util.spec_from_file_location("flats_west_linn_steep_banks", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_wider_wra_is_the_table_s_widths_and_says_so() -> None:
    """Table 32-2 widens the WRA past row A's 65 ft on a bank over 25
    percent (rows B and C, at most 200 ft) and on a fish-bearing stream (row
    G, 100 ft); Table 32-1 keeps driveways and parking lots out of it. The
    file says where it came from and quotes both."""
    import json

    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    [area] = [t for t in TRACED if t.key == "west_linn_wra_wide"]
    assert area.file == WL_WIDE and area.red_ruling == "" and area.jurisdiction == "west_linn"
    assert AREAS["west_linn_wra_wide"] is area and "west_linn_wra_wide" not in BY_KEY
    doc = json.loads((AREAS_ROOT / WL_WIDE).read_text(encoding="utf-8"))
    assert "EPSG::2913" in doc["crs"]["properties"]["name"] and not doc.get("drawn")
    store = ProvenanceStore()
    table = " ".join(store.quote(doc["source"]["quote"]).split())
    assert "plus an additional 50 feet" in table and "200 feet" in table
    assert "100 feet when no greater than 25% slope" in table
    assert "The slope is the average slope in the first 50 feet" in table
    parking = " ".join(store.quote("or/clackamas/west-linn/32.water-resource-areas.txt#L112-L113").split())
    assert parking == (
        "Driveways/streets/bridges and parking lots No, unless a WRA crossing is the only available "
        "route. No parking lots."
    )
    [feat] = doc["features"]
    props = feat["properties"]
    assert props["EDGE_FT"] == 0.0 and props["PAD_FT"] == 10.0
    assert props["profiles"] == sum(props[f"profiles_row_{k}"] for k in ("G", "B", "C", "unmeasured"))
    g = shape(feat["geometry"])
    assert g.is_valid and not g.is_empty and g.area >= props["area_sqft"]


@pytest.mark.parametrize(("heights", "expected"), [
    ([0.0] * 41, (100.0, "G")),  # gentle bank: row G, every stream possibly fish-bearing
    ([2.5 * i for i in range(41)], (200.0, "C")),  # 50% all the way: no top of slope in 150 ft
    ([2.5 * min(i, 10) for i in range(41)], (100.0, "B")),  # 50% for 50 ft, then flat: top at 50 + 50
    ([float("nan")] + [0.0] * 40, (200.0, "unmeasured")),  # a hole in the first 50 ft
])
def test_the_bank_sets_the_width(heights, expected) -> None:
    import numpy as np

    assert _steep_banks()._bank_width(np.array(heights)) == expected


def test_a_lot_past_the_65_ft_carve_but_in_the_wider_wra_is_a_closer_look() -> None:
    """GREEN in run 137 beside the 65 ft carve; the wider WRA reaches it, and
    Table 32-1 keeps its parking court and drive out of that as much as the
    building, so it is YELLOW, never RED. Another city's lot, or the same
    lot moved far from any stream: nothing."""
    import shapely

    from flats.ingest.quadfit import lot_from_row, open_space_on, traced_permits_on

    lot = shapely.from_wkt(WL_WIDE_GREEN)
    on = row(lot_wkb=shapely.to_wkb(lot), jurisdiction="west_linn")
    assert traced_permits_on(on) == ("west_linn_wra_wide",) and open_space_on(on) == ()
    assert traced_permits_on({**on, "jurisdiction": "gladstone"}) == ()
    far = shapely.affinity.translate(lot, xoff=200_000.0)
    assert traced_permits_on({**on, "lot_wkb": shapely.to_wkb(far)}) == ()
    facts = lot_from_row(on).facts
    got = run(lot=replace(LOT, resource_permits=facts.resource_permits))
    assert got.triage is Triage.yellow and got.colour is flag_plan.Colour.yellow
    assert got.reasons == (CLOSER_LOOK_RESOURCE,)
