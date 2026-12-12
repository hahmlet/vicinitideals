"""Flag lots by the city's own definition (FOLLOWUPS 232, 2026-11-29).

Tigard, Canby, Estacada and Cornelius each take the pole (staff, access
strip) out of the lot area the zone's minimum is measured on, and Tigard also
holds a flag lot's side yards to 10 ft. No pole is measured, so a lot the
shape cannot show to be ordinary is held on ``flag_lot_by_code`` -- YELLOW,
never GREEN -- and a plainly ordinary lot answers it False and keeps its
colour. Canby's C-R zone takes 10 ft interior yards beside a residential zone
(16.24.030 (C)(2)), read on ``abuts_residential_zone``.
"""

from __future__ import annotations

import json

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.geom import flag_lot
from flats.geom.flag_lot import CODE_FACT, load_rules, observed_flag_lot
from flats.ingest.quadfit import observed_facts
from flats.provenance.store import ProvenanceStore
from flats.tests.test_flag_lot import flag_shape, rectangle, ring

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"
CANBY = "or/clackamas/canby"
ESTACADA = "or/clackamas/estacada"
CORNELIUS = "or/washington/cornelius"
WEST_LINN = "or/clackamas/west-linn"
ZONES = {
    TIGARD: {"RES-A", "RES-B", "RES-C", "RES-D", "RES-E", "MUR", "MUC", "MU-CBD", "TMU"},
    CANBY: {"R-1.5", "R-2", "C-R", "C-1"},
    ESTACADA: {"C-2", "CMU", "R-3", "NCR", "R-2"},
    CORNELIUS: {"R-7", "R-10", "A-2", "CR"},
    # cov-clack-a 2026-12-05: CDC 02.030 lot area leaves out a flag lot's drive.
    WEST_LINN: {"R-40", "R-20", "R-15", "R-10", "R-7", "R-5", "R-4.5", "R-3", "R-2.1"},
}
#: The pole-exclusion sentence each layer's hold quotes.
POLE = {
    TIGARD: "flag lot",
    CANBY: "excluding the access strip servicing a flag lot",
    ESTACADA: "staff portion of a flag lot",
    CORNELIUS: "pole portion",
    WEST_LINN: "private driveway area of a flag lot",
}
#: Tigard's MUC and TMU state no lot area; only the 10 ft side yard reaches them.
SIDE_ONLY = {"MUC", "TMU"}
#: An L-shaped lot: 70 ft along the street, a 30 x 50 bite out of the back
#: corner -- not convex, so the outline cannot call it ordinary.
ELL = [(0, 0), (70, 0), (70, 50), (100, 50), (100, 150), (0, 150)]


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


@pytest.fixture(scope="module")
def trusted():
    return load_trusted(strict=False)


def test_the_four_cities_read_their_own_fact_on_the_zones_they_hold() -> None:
    rules = load_rules()
    for layer, zones in ZONES.items():
        assert rules[layer].fact == CODE_FACT, layer
        assert set(rules[layer].zones) == zones, layer
    assert set(rules[TIGARD].frontage) == ZONES[TIGARD]
    assert rules[CANBY].frontage == {"R-1.5": 40.0, "R-2": 20.0, "C-R": 60.0, "C-1": 20.0}
    assert not rules[ESTACADA].frontage and not rules[CORNELIUS].frontage
    # West Linn's definition prints one frontage, 35 ft, for every zone.
    assert rules[WEST_LINN].frontage == dict.fromkeys(ZONES[WEST_LINN], 35.0)


@pytest.mark.parametrize("layer", sorted(ZONES))
def test_every_zone_is_held_on_the_fact_by_the_pole_sentence(trusted, layer: str) -> None:
    for zone in ZONES[layer]:
        got = trusted.rules.resolve(layer, zone)
        assert CODE_FACT in got.levers, zone
        if zone in SIDE_ONLY:
            continue
        assert CODE_FACT in got.unencoded, zone
        held = [
            v for v in trusted.rules.layers[layer].zones[zone].values.values()
            if v.qualified_by == CODE_FACT
        ]
        if layer == CANBY and zone == "C-R":
            # C-R takes R-1.5's lot area (16.24.010 (A)), and with it the hold.
            held = [
                v for v in trusted.rules.layers[layer].zones["R-1.5"].values.values()
                if v.qualified_by == CODE_FACT
            ]
        assert held, zone
        assert POLE[layer] in _text(held[0].qualified_quote), zone


def test_tigard_holds_a_flag_lot_s_sides_to_ten_feet(trusted) -> None:
    # 18.40.080.C: the owner of a flag lot picks the front, "provided no side
    # setback area is less than 10 feet".
    for zone in sorted(ZONES[TIGARD]):
        flagged = trusted.rules.resolve(TIGARD, zone, (CODE_FACT,))
        assert flagged.get("setback_side_ft") == 10, zone
    held = trusted.rules.layers[TIGARD].zones["RES-C"].values["setback_side_ft"]
    ten = next(v for v in held.variants if v.when == (CODE_FACT,))
    assert "no side setback area is less than 10" in _text(ten.prov.quote)


def test_an_ordinary_lot_answers_false_and_a_flag_lot_is_left_unanswered() -> None:
    for layer, zones in ZONES.items():
        for zone in zones:
            assert observed_flag_lot(rectangle(60, 120), layer, zone) == {CODE_FACT: False}
            # A 15 ft pole 100 ft long: no frontage test or outline passes it.
            assert observed_flag_lot(ring(flag_shape(15, 100, 60, 80), {0}), layer, zone) == {}
    assert observed_flag_lot(rectangle(60, 120), TIGARD, "I-L") == {}


def test_the_city_s_frontage_settles_a_lot_the_outline_cannot() -> None:
    ell = ring(ELL, {0})
    assert flag_lot.notch_sqft(flag_lot.outline(ell)) >= 250
    # Tigard: more than 25 ft of frontage is no flag lot (18.30.020).
    assert observed_flag_lot(ell, TIGARD, "RES-C") == {CODE_FACT: False}
    # Canby R-1.5 asks 40 ft, C-R 60 (16.18.030 (C), 16.24.030 (B)).
    assert observed_flag_lot(ell, CANBY, "R-1.5") == {CODE_FACT: False}
    assert observed_flag_lot(ell, CANBY, "C-R") == {CODE_FACT: False}
    narrow = ring([(0, 0), (35, 0), (35, 50), (100, 50), (100, 150), (0, 150)], {0})
    assert observed_flag_lot(narrow, CANBY, "R-1.5") == {}
    assert observed_flag_lot(narrow, TIGARD, "RES-C") == {CODE_FACT: False}
    # Estacada and Cornelius define no frontage: the outline only.
    assert observed_flag_lot(ell, ESTACADA, "R-3") == {}
    assert observed_flag_lot(ell, CORNELIUS, "R-7") == {}
    # West Linn: 35 ft of frontage or more is no flag lot (CDC 02.030).
    assert observed_flag_lot(ell, WEST_LINN, "R-10") == {CODE_FACT: False}
    short = ring([(0, 0), (30, 0), (30, 50), (100, 50), (100, 150), (0, 150)], {0})
    assert observed_flag_lot(short, WEST_LINN, "R-10") == {}


def test_the_bridge_reads_the_alias_zone(trusted) -> None:
    # Canby's map prints "R1.5"; the screen holds it as R-1.5.
    from flats.tests.test_quadfit_bridge import X0, Y0, row

    edges = [[X0 + a, Y0 + b, X0 + c, Y0 + d, k] for a, b, c, d, k in rectangle(60, 120)]
    lot = shapely.to_wkb(shapely.box(X0, Y0, X0 + 60, Y0 + 120))
    got = observed_facts(
        row(jurisdiction="canby", zone="R1.5", edges_json=json.dumps(edges), lot_wkb=lot, wkb=lot),
        trusted.rules.layers,
    )
    assert got.get(CODE_FACT) is False


def test_canby_c_r_takes_ten_feet_beside_a_residential_zone(trusted) -> None:
    beside = trusted.rules.resolve(CANBY, "C-R", ("abuts_residential_zone",))
    clear = trusted.rules.resolve(CANBY, "C-R", ())
    assert beside.get("setback_side_ft") == 10
    assert clear.get("setback_side_ft") == 7
    held = trusted.rules.layers[CANBY].zones["C-R"].values["setback_side_ft"]
    assert "ten feet where adjoining a residential zone" in _text(held.variants[0].prov.quote)
    rule = trusted.rules.layers[CANBY].neighbours["abuts_residential_zone"]
    assert set(rule.true_for) == {"R-1", "R-1.5", "R-2", "C-R"}
    assert set(rule.false_for) == {"C-1", "C-2", "C-M", "M-1", "M-2"}


# --- the screen (flag-pole-232, 2026-11-30) ------------------------------------
#: A lot each of these zones certifies GREEN once the shape answers the fact
#: False. Tigard is absent: its zones are RED on the pod's roof cornice whatever
#: the lot, so only the flag can be asserted there (below).
SCREENED_GREEN = [
    ("canby", "R1.5"),
    ("canby", "R2"),
    ("canby", "CR"),
    ("estacada", "R3"),
    ("estacada", "C2"),
    ("cornelius", "R7"),
]
#: 120 x 140 ft, the pod's buildable inset 5 ft round the sides and back.
WIDE = [(0.0, 0.0), (120.0, 0.0), (120.0, 140.0), (0.0, 140.0)]


@pytest.fixture(scope="module")
def policies():
    from flats.score import relief, slack

    return slack.load_policy(), relief.load_policy()


def _held_flag(s) -> bool:
    return any(f.code == "FACT-FLAG-LOT-BY-CODE" for f in s.signed.flags)


@pytest.mark.parametrize(("jurisdiction", "zone"), SCREENED_GREEN)
def test_a_lot_the_shape_leaves_unanswered_is_never_green(
    trusted, policies, monkeypatch, jurisdiction: str, zone: str
) -> None:
    """The pole is out of the lot area (Canby 16.04.300, Estacada 16.08.010,
    Cornelius 18.20.050 [1]) and no pole is measured: the same lot that is
    GREEN as a plainly ordinary lot is YELLOW, by name, when the outline
    cannot say so."""
    from shapely.geometry import box

    from flats.ingest import quadfit
    from flats.score.flags import Colour
    from flats.tests.test_flag_lot import _row, _screen

    row = _row(jurisdiction, zone, WIDE, box(5, 10, 115, 135))
    assert observed_facts(row, trusted.rules.layers)[CODE_FACT] is False
    plain = _screen(trusted, policies, row)
    assert plain.signed.colour is Colour.green
    assert not _held_flag(plain)

    monkeypatch.setattr(quadfit, "observed_flag_lot", lambda *a, **k: {})
    assert CODE_FACT not in observed_facts(row, trusted.rules.layers)
    held = _screen(trusted, policies, row)
    assert held.signed.colour is Colour.yellow
    assert _held_flag(held)


@pytest.mark.parametrize("zone", ["RES-C", "RES-E", "MUC", "TMU", "MU-CBD"])
def test_tigard_names_the_unanswered_flag_lot(trusted, policies, monkeypatch, zone: str) -> None:
    """MUC and TMU print no lot area; only 18.40.080.C's 10 ft side reaches
    them, and the unanswered fact still holds the lot by name."""
    from shapely.geometry import box

    from flats.ingest import quadfit
    from flats.score.flags import Colour
    from flats.tests.test_flag_lot import _row, _screen

    monkeypatch.setattr(quadfit, "observed_flag_lot", lambda *a, **k: {})
    held = _screen(trusted, policies, _row("tigard", zone, WIDE, box(5, 10, 115, 135)))
    assert held.signed.colour is not Colour.green
    assert _held_flag(held)


GRESHAM = "or/multnomah/gresham"
GRESHAM_ZONES = {"LDR-5": 35.0, "LDR-7": 40.0, "TLDR": 35.0, "TR": 35.0, "LDR/GB": 35.0, "LDR-PV": 35.0}


def test_gresham_holds_a_flag_lot_s_sides_to_ten_feet(trusted) -> None:
    """4.0136.A.2.a (4/4.0136.txt#L7-L8): the flag portion keeps 10 ft front
    and side, against the zones' 5 ft side; the pole is narrower than the
    district's required frontage (3.0103, #L573-L574). oldcards-mult,
    2026-12-04."""
    rules = load_rules()[GRESHAM]
    assert rules.fact == CODE_FACT
    assert rules.frontage == GRESHAM_ZONES
    for zone in GRESHAM_ZONES:
        plain = trusted.rules.resolve(GRESHAM, zone)
        assert CODE_FACT in plain.levers, zone
        assert trusted.rules.resolve(GRESHAM, zone, (CODE_FACT,)).get("setback_side_ft") == 10, zone
        assert observed_flag_lot(rectangle(60, 120), GRESHAM, zone) == {CODE_FACT: False}
        assert observed_flag_lot(ring(flag_shape(15, 100, 60, 80), {0}), GRESHAM, zone) == {}
    held = trusted.rules.layers[GRESHAM].zones["LDR-7"].values["setback_side_ft"]
    ten = next(v for v in held.variants if v.when == (CODE_FACT,))
    assert "Front and side: 10 feet" in _text(ten.prov.quote)
    # An L-shaped lot with 70 ft of frontage is no flag lot by Gresham's words.
    assert observed_flag_lot(ring(ELL, {0}), GRESHAM, "LDR-7") == {CODE_FACT: False}
