"""The registry's ``flag_lot`` read from the lot's shape (FOLLOWUPS 247).

Hillsboro, Milwaukie and Washington County lean on the registry's
``flag_lot``, which the screen used to assume False and bound. The shape
now answers it: False on a plainly ordinary lot (the hold clears), True on a
plainly flag lot (the city's flag rules apply and its unencoded flag-lot
standards hold the lot open, named), and nothing where the shape cannot be
settled (the assumption and the bound's worst reading stand).
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
import yaml  # noqa: E402
from shapely.geometry import Polygon, box  # noqa: E402

from flats.geom import flag_lot  # noqa: E402
from flats.geom.flag_lot import (  # noqa: E402
    CONFIG_PATH,
    FLAG,
    ORDINARY,
    REGISTRY_FACT,
    UNSETTLED,
    classify,
    held_on_true,
    load_rules,
    measure,
    observed_flag_lot,
    shape_record,
)
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import lot_from_row  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.tests.test_flag_lot import (  # noqa: E402,F401  (fixtures)
    _lines,
    _screen,
    flag_shape,
    policies,
    rectangle,
    ring,
    trusted,
)

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
MILWAUKIE = "or/clackamas/milwaukie"
WASHCO = "or/washington/_unincorporated"
THREE = (HILLSBORO, MILWAUKIE, WASHCO)
CODE = "FACT-FLAG-LOT"

# Real lots (run 142's s4 edges, feet, State Plane), hand-checked 2026-12-05.
#: 1S106CD05200, Washington County R-6: a 25 ft strip along the south line,
#: about 83 ft long, from the street to a 179 ft wide body behind the lots in
#: front. Plainly a flag lot.
REAL_FLAG = [
    [7597439.1, 679696.5, 7597437.2, 679624.2, "S"], [7597437.2, 679624.2, 7597425.3, 679593.6, "S"],
    [7597425.3, 679593.6, 7597379.8, 679550.6, "R"], [7597379.8, 679550.6, 7597413.7, 679501.1, "S"],
    [7597413.7, 679501.1, 7597498.7, 679499.0, "R"], [7597498.7, 679499.0, 7597499.3, 679523.5, "S"],
    [7597499.3, 679523.5, 7597511.0, 679531.0, "F"], [7597511.0, 679531.0, 7597524.6, 679533.4, "F"],
    [7597524.6, 679533.4, 7597523.0, 679473.4, "S"], [7597523.0, 679473.4, 7597187.8, 679481.7, "R"],
    [7597187.8, 679481.7, 7597192.7, 679654.7, "S"], [7597192.7, 679654.7, 7597363.5, 679660.3, "R"],
    [7597363.5, 679660.3, 7597380.1, 679698.0, "S"], [7597380.1, 679698.0, 7597439.1, 679696.5, "R"],
]
#: 1S111BD04300, Washington County R-5: a 125 by 120 ft rectangle on its street.
REAL_RECTANGLE = [
    [7618491.5, 676370.4, 7618488.1, 676250.5, "S"], [7618488.1, 676250.5, 7618363.1, 676254.0, "R"],
    [7618363.1, 676254.0, 7618366.5, 676373.9, "S"], [7618366.5, 676373.9, 7618491.5, 676370.4, "F"],
]
#: 1N230AB06100, Hillsboro R-10: a 20 ft neck only a few feet long into a
#: 140 by 100 ft body. Neither plainly ordinary nor plainly a flag lot.
REAL_NECK = [
    [7567286.1, 695750.5, 7567283.0, 695746.8, "S"], [7567283.0, 695746.8, 7567280.5, 695645.2, "S"],
    [7567280.5, 695645.2, 7567140.9, 695648.5, "S"], [7567140.9, 695648.5, 7567143.5, 695750.9, "S"],
    [7567143.5, 695750.9, 7567258.2, 695748.5, "S"], [7567258.2, 695748.5, 7567270.9, 695763.4, "S"],
    [7567270.9, 695763.4, 7567286.1, 695750.5, "F"],
]


# --- the measure ---------------------------------------------------------------------


def test_a_flag_lot_measures_its_pole_and_body() -> None:
    shape = measure(ring(flag_shape(20, 100, 90, 100), {0}))
    assert shape is not None
    assert shape.frontage_ft == pytest.approx(20, abs=0.5)
    assert shape.pole_width_ft == pytest.approx(20, abs=1)
    assert shape.body_width_ft == pytest.approx(90, abs=2)
    assert shape.pole_length_ft == pytest.approx(100, abs=10)
    assert shape.notch_sqft == pytest.approx(0.5 * 100 * 70, rel=0.01)
    record = shape.as_record()
    assert set(record) == {
        "frontage_ft", "pole_width_ft", "body_width_ft", "pole_length_ft",
        "pole_sqft", "body_sqft", "notch_sqft",
    }


def test_an_open_ring_or_a_lot_off_the_street_measures_nothing() -> None:
    assert measure(ring([(0, 0), (50, 0), (50, 100), (0, 100)], set())) is None
    assert measure([[0, 0, 50, 0, "F"], [50, 0, 50, 100, "S"]]) is None


# --- the three cities ----------------------------------------------------------------


@pytest.mark.parametrize("layer, zone", [(HILLSBORO, "R-7"), (MILWAUKIE, "R-MD"), (WASHCO, "R-5")])
def test_a_rectangle_is_plainly_not_a_flag_lot(layer: str, zone: str) -> None:
    assert observed_flag_lot(rectangle(70, 100), layer, zone) == {REGISTRY_FACT: False}
    assert shape_record(rectangle(70, 100), layer, zone) == {
        "fact": REGISTRY_FACT, "kind": ORDINARY, "by": "width",
    }


@pytest.mark.parametrize("layer, zone", [(HILLSBORO, "R-7"), (MILWAUKIE, "R-MD"), (WASHCO, "R-6")])
def test_a_plain_flag_lot_is_answered_true_and_its_shape_kept(layer: str, zone: str) -> None:
    edges = ring(flag_shape(20, 100, 90, 100), {0})
    assert observed_flag_lot(edges, layer, zone) == {REGISTRY_FACT: True}
    record = shape_record(edges, layer, zone)
    assert record is not None
    assert (record["fact"], record["kind"], record["by"]) == (REGISTRY_FACT, FLAG, "pole")
    assert record["pole_width_ft"] == pytest.approx(20, abs=1)


def test_every_zone_of_the_three_is_read() -> None:
    """``all_zones``: a zone with no flag-lot lever is read too, so a True
    answer holds it open on the city's unencoded flag-lot standards."""
    for layer in THREE:
        assert load_rules()[layer].reads("ANY-ZONE"), layer
    assert observed_flag_lot(rectangle(120, 100), HILLSBORO, "SCR-V") == {REGISTRY_FACT: False}


@pytest.mark.parametrize(
    "pole, pole_len, why",
    [
        (40, 100, "a 40 ft strip is wider than a narrow accessway (pole_max_ft)"),
        (20, 20, "a 20 ft neck is shorter than pole_min_ft"),
    ],
)
def test_a_doubtful_shape_is_left_unanswered(pole: float, pole_len: float, why: str) -> None:
    edges = ring(flag_shape(pole, pole_len, 100, 100), {0})
    kind, _, _ = classify(edges, "R-10", load_rules()[HILLSBORO])
    assert kind == UNSETTLED, why
    assert observed_flag_lot(edges, HILLSBORO, "R-10") == {}, why


def test_a_lot_whose_widest_part_is_on_the_street_is_ordinary_without_a_width() -> None:
    """SCR-MD states no width the entry reads; the widest-part test settles a
    trapezoid that is widest on its street."""
    edges = ring([(0, 0), (90, 0), (70, 120), (20, 120)], {0})
    assert observed_flag_lot(edges, HILLSBORO, "SCR-MD") == {REGISTRY_FACT: False}
    assert shape_record(edges, HILLSBORO, "SCR-MD")["by"] in {"widest", "outline"}


def test_other_cities_keep_their_own_facts() -> None:
    """Portland's and the four cities' facts are not the registry's, and no
    other entry confirms True."""
    for layer, rules in load_rules().items():
        # Clackamas County joined the registry readers 2026-12-10 (cards-live-clack).
        if layer in THREE or layer == "or/clackamas/_unincorporated":
            assert (rules.fact, rules.confirm) == (REGISTRY_FACT, True), layer
        else:
            assert rules.fact != REGISTRY_FACT and not rules.confirm, layer
    assert observed_flag_lot(rectangle(70, 100), "or/multnomah/_unincorporated", "LR5") == {}


# --- real shapes ---------------------------------------------------------------------


def test_real_lots_read_as_hand_checked() -> None:
    assert observed_flag_lot(REAL_FLAG, WASHCO, "R-6") == {REGISTRY_FACT: True}
    record = shape_record(REAL_FLAG, WASHCO, "R-6")
    assert record["pole_width_ft"] == pytest.approx(24.9, abs=1)
    assert record["pole_length_ft"] == pytest.approx(83.3, abs=5)
    assert record["body_width_ft"] == pytest.approx(178.7, abs=5)
    assert observed_flag_lot(REAL_RECTANGLE, WASHCO, "R-5") == {REGISTRY_FACT: False}
    assert observed_flag_lot(REAL_NECK, HILLSBORO, "R-10") == {}
    assert shape_record(REAL_NECK, HILLSBORO, "R-10")["kind"] == UNSETTLED


# --- the held standards and their quotes ----------------------------------------------


def test_a_true_answer_is_held_open_in_the_three_cities_only() -> None:
    for layer in THREE:
        assert held_on_true(layer) == frozenset({REGISTRY_FACT}), layer
    assert held_on_true("or/multnomah/portland") == frozenset()
    assert held_on_true(None) == frozenset()


def test_every_quote_of_the_three_entries_reads_what_it_claims() -> None:
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))["jurisdictions"]
    for layer in THREE:
        body = raw[layer]
        assert "flag" in _lines(body["definition"]["quote"]).lower(), layer
        for block in body["min_lot_width_ft"]:
            text = _lines(block["quote"])
            for width in block["zones"].values():
                assert str(width) in text, (layer, block["zones"])
        assert body["held"], layer
        for held in body["held"]:
            assert _lines(held["quote"]).strip(), (layer, held["quote"])
    assert REGISTRY_FACT in flag_lot.FACTS


# --- the screen and the record ---------------------------------------------------------


def _hillsboro_row(points: list[tuple[float, float]], buildable) -> dict[str, object]:
    from flats.tests.test_fire import X0, Y0, bridge_row

    moved = [(X0 + x, Y0 + y) for x, y in points]
    lot = Polygon(moved)
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return bridge_row(
        TLID="1N230AB  -99247",
        jurisdiction="hillsboro",
        zone="R-7",
        has_z_overlay=False,
        area_sqft=lot.area,
        lot_depth_ft=max(ys) - min(ys),
        frontage_ft=moved[1][0] - moved[0][0],
        lot_width_ft=max(xs) - min(xs),
        lot_widths_json=json.dumps({"building_line": max(xs) - min(xs)}),
        edges_json=json.dumps(ring(moved, {0})),
        wkb=shapely.to_wkb(shapely.affinity.translate(buildable, X0, Y0)),
        lot_wkb=shapely.to_wkb(lot),
    )


def test_a_measured_flag_lot_is_never_green_on_the_ordinary_yards(trusted, policies) -> None:
    flag = _hillsboro_row(flag_shape(28, 100, 110, 110), box(5, 105, 105, 205))
    lot = lot_from_row(flag, trusted.rules.layers)
    assert lot.flag_shape["kind"] == FLAG
    s = _screen(trusted, policies, flag)
    assert s.signed.colour is not Colour.green
    assert any(f.code == CODE for f in s.signed.flags)
    written = quadfit.row_for(s)
    assert json.loads(written["flag_shape"])["kind"] == FLAG

    plain = _hillsboro_row([(0, 0), (110, 0), (110, 110), (0, 110)], box(5, 10, 105, 105))
    s = _screen(trusted, policies, plain)
    assert not any(f.code == CODE for f in s.signed.flags)
    assert lot_from_row(plain, trusted.rules.layers).flag_shape["kind"] == ORDINARY


def test_a_flag_lot_is_held_in_a_zone_with_no_flag_lot_lever(trusted, policies) -> None:
    """SCR-V states no flag-lot value, but the city's flag-lot standards
    (12.40.160, figure-drawn setbacks) still reach the lot: held, named."""
    row = _hillsboro_row(flag_shape(28, 100, 110, 110), box(5, 105, 105, 205))
    row["zone"] = "SCR-V"
    s = _screen(trusted, policies, row)
    assert s.signed.colour is not Colour.green
    assert any(f.code == CODE for f in s.signed.flags)


def test_the_record_rides_into_lot_results() -> None:
    from flats.ingest.assign import ROW_COLUMNS
    from scripts.flats_load_bridge import result_checks

    assert "flag_shape" in ROW_COLUMNS
    row = {"flag_shape": json.dumps({"fact": REGISTRY_FACT, "kind": ORDINARY, "by": "width"})}
    assert result_checks(row)["flag_shape"] == {"fact": REGISTRY_FACT, "kind": ORDINARY, "by": "width"}
    assert "flag_shape" not in result_checks({"flag_shape": None})



# --- Clackamas County (cards-live-clack, 2026-12-10): ZDO 202 and 1007.03 ---------------
CLACKAMAS = "or/clackamas/_unincorporated"


def test_clackamas_reads_every_zone_and_holds_a_true_answer() -> None:
    rules = load_rules()[CLACKAMAS]
    assert rules.reads("MR1") and rules.reads("ANY-ZONE")
    assert rules.pole_max_ft == 25.0
    assert held_on_true(CLACKAMAS) == frozenset({REGISTRY_FACT})


def test_clackamas_answers_a_plain_flag_lot_true_and_a_rectangle_false() -> None:
    assert observed_flag_lot(ring(flag_shape(20, 100, 90, 100), {0}), CLACKAMAS, "MR1") == {
        REGISTRY_FACT: True
    }
    assert observed_flag_lot(rectangle(70, 100), CLACKAMAS, "MR1") == {REGISTRY_FACT: False}


def test_clackamas_strip_wider_than_the_definition_is_never_confirmed() -> None:
    """ZDO 202: a flag lot's strip is no greater than 25 feet."""
    edges = ring(flag_shape(28, 100, 110, 110), {0})
    assert observed_flag_lot(edges, CLACKAMAS, "MR1") != {REGISTRY_FACT: True}


def test_clackamas_quotes_print_what_they_claim() -> None:
    body = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))["jurisdictions"][CLACKAMAS]
    assert "no greater than 25 feet" in _lines(body["definition"]["quote"])
    held = [_lines(h["quote"]) for h in body["held"]]
    assert any("minimum width shall be 20 feet" in t for t in held)
    assert any("front lot line of a flag lot shall be within the boundaries" in t for t in held)
