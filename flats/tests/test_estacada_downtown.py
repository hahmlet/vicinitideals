"""Estacada's Downtown (D) zone, opened on its back streets.

EMC 16.26.020 (D)(4) permits a fourplex in D only where ground floor
residential does not front Broadway Street, Main Street or OR 224, never south
of OR 224, at sixteen units an acre and with the access standards of
16.26.040 (H) met. Until districts chunk 5 (2026-10-29) the zone refused the
pod everywhere, because no fact said which lots front which streets. The
layer now builds that area from the taxlots and answers
``inside_mapped_use_area`` with it.

What is guarded: the area answers D's lever and only D's; inside it the
fourplex is open and the townhouse-lot path stays shut (the chapter lists no
commonwall dwelling); outside it the pod is RED on the use; the committee
design review is the judgement tier, so a lot that fits is GREEN with the
CLEAR-OBJECTIVE flag; a lot too big for four homes to reach sixteen an acre is
held out of GREEN; and the area was built with no lot that fronts a named
street.
"""

from __future__ import annotations

import dataclasses
import itertools
import json

import pytest
import shapely
from shapely.geometry import box

from flats.geom.drawn import INSIDE_SHARE, load_area, share_inside
from flats.ingest import quadfit
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.rules.loader import AREAS_ROOT, load_rules
from flats.rules.resolver import RuleSet
from flats.score import relief, slack
from flats.score.flags import Colour, fact_code
from flats.tests.test_fire import bridge_row, pod
from flats.tests.test_townhouse_lots import NO_OVERLAYS

pytestmark = pytest.mark.unit

ESTACADA = "or/clackamas/estacada"
AREA = "or/clackamas/estacada/downtown-back-streets.geojson"
MAPPED = "inside_mapped_use_area"
FAR = (7_560_000.0, 600_000.0)  # well west of Estacada, in no area


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


def _value(corpus, field: str, *active: str):
    got = corpus[ESTACADA].zones["D"].values[field].under(active)
    assert not got.ambiguous, (field, active, got.ambiguous)
    return "exempt" if got.exempt else got.value


# --- the area -------------------------------------------------------------------


def test_the_area_answers_ds_lever_only(corpus) -> None:
    got = {
        (a.condition, a.file): set(a.zones)
        for a in corpus[ESTACADA].drawn_areas.values()
    }
    # The airport safety overlay hold (overlays-204) was released 2026-12-08
    # (rulings.yaml 2026-12-08-estacada-airport-private-use-released;
    # test_estacada_airport_released.py): D's lever is the only area.
    assert got == {(MAPPED, AREA): {"D"}}


def test_the_area_was_built_with_no_lot_on_a_named_street() -> None:
    """The file records how each D lot was decided; the rule that keeps a
    lot must have dropped every lot that reached a barred street."""
    data = json.loads((AREAS_ROOT / AREA).read_text(encoding="utf-8"))
    src = data["source"]
    assert src["drawn"] is True
    assert src["quote"].startswith("or/clackamas/estacada/16.26/16.26.020.txt#")
    for word in ("Broadway", "Main", "OR 224", "Currin", "Acacia"):
        assert word in src["how"], word
    counts = src["counts"]
    assert counts["kept"] + sum(counts["dropped"].values()) == counts["D_lots"]
    (feature,) = data["features"]
    assert len(feature["properties"]["taxlots"]) == counts["kept"]


# --- the values -----------------------------------------------------------------


def test_the_back_streets_open_the_fourplex_and_not_the_townhouse_lots(corpus) -> None:
    assert _value(corpus, "quadplex_allowed") is False
    assert _value(corpus, "quadplex_allowed", MAPPED) is True
    assert _value(corpus, "quadplex_allowed", MAPPED, "unit_lots") is False
    assert _value(corpus, "quadplex_allowed", "unit_lots") is False


def test_the_figures_are_the_printed_ones(corpus) -> None:
    assert _value(corpus, "min_density_du_per_acre") == 16
    assert _value(corpus, "max_height_ft") == 65
    assert _value(corpus, "min_building_height_ft") == 17
    assert _value(corpus, "setback_front_ft") == 5
    assert _value(corpus, "setback_front_max_ft") == 5
    assert _value(corpus, "setback_side_ft") == 10
    assert _value(corpus, "setback_rear_ft") == 10
    assert _value(corpus, "min_landscaped_pct") == 5
    assert _value(corpus, "parking_front_prohibited") is True
    assert _value(corpus, "review_discretion") == "judgement"
    assert _value(corpus, "min_lot_sqft") == "exempt"


FACTS = (MAPPED, "unit_lots", "alley_at_rear", "abuts_alley", "attached_wall")


def test_no_set_of_facts_leaves_two_variants_tying(corpus) -> None:
    block = corpus[ESTACADA].zones["D"]
    for n in range(len(FACTS) + 1):
        for active in itertools.combinations(FACTS, n):
            for field, value in block.values.items():
                got = value.under(active)
                assert not got.ambiguous, (field, active, got.ambiguous)


# --- on a lot -------------------------------------------------------------------


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def _row(
    x0: float, y0: float, width: float, depth: float, driveway_spacing: str | None = "clear"
) -> dict:
    # Estacada's access spacing (EMC 16.116.010 (C), FOLLOWUPS 232) is read
    # off a street-class map no ruling has lent it yet: these lots are about
    # the back-street area, so the spacing is stated cleared unless a test
    # says otherwise.
    edges = [
        [x0, y0, x0 + width, y0, "F"],
        [x0 + width, y0, x0 + width, y0 + depth, "S"],
        [x0 + width, y0 + depth, x0, y0 + depth, "R"],
        [x0, y0 + depth, x0, y0, "S"],
    ]
    return bridge_row(
        jurisdiction="estacada",
        zone="D",
        inside_ugb=True,
        driveway_spacing=driveway_spacing,
        area_sqft=width * depth,
        frontage_ft=width,
        lot_width_ft=width,
        lot_depth_ft=depth,
        edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + width - 5, y0 + depth - 5)),
        lot_wkb=shapely.to_wkb(box(x0, y0, x0 + width, y0 + depth)),
        **NO_OVERLAYS,
    )


def _built():
    """The archived pod with its structure stated. D's 17 ft floor
    (``min_building_height_ft``) is met only as each city measures it
    (rulings.yaml 2026-11-12-height-measured-per-city), and pod56x36 states
    no structure, so unstated it would hold every lot here YELLOW with
    HEIGHT-AS-MEASURED. 24 ft (two 12 ft storeys) is a fixture, not a
    catalog fact; these tests are about the back-street area, not height."""
    return pod().model_copy(update={"structure_height_ft": 24.0})


WIDENING = "estacada_street_widening_unread"


def _screen(
    rules, policies, x0: float, y0: float, width: float, depth: float, spacing: str | None = "clear",
    widening: bool | None = False,
):
    """``widening`` answers the special street setback's fact (16.26.040
    (C)(4)) as a person reading the TSP would; ``None`` leaves it as the
    bridge does today, unread (lane cov-clack-b)."""
    lot = lot_from_row(_row(x0, y0, width, depth, spacing), rules.layers)
    if widening is not None:
        lot = dataclasses.replace(lot, observed={**lot.observed, WIDENING: widening})
    (got,) = screen_lot(
        lot, [_built()], rules=rules, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    return got


def _inside(width: float, depth: float) -> tuple[float, float]:
    """A corner for a lot of this size wholly inside the area's largest block."""
    area = load_area(AREA)
    block = max(area.geoms, key=lambda p: p.area)
    pt = block.buffer(-55).representative_point()
    x0, y0 = pt.x - width / 2, pt.y - depth / 2
    assert share_inside(box(x0, y0, x0 + width, y0 + depth), area) >= INSIDE_SHARE
    return x0, y0


def test_a_back_street_lot_that_fits_is_green_with_the_review_flag(
    rules, policies, monkeypatch
) -> None:
    # The curb measured 12 ft out from the lot line: unmeasured, the driveway's
    # clear-vision area alone holds the lot (FOLLOWUPS 373).
    monkeypatch.setattr(quadfit, "_mouth_curb_ft", lambda *a: (12.0, True))
    # 10,500 sq ft: four homes is 16.6 an acre, over the floor.
    got = _screen(rules, policies, *_inside(100, 105), 100, 105)
    assert got.signed.colour is Colour.green
    assert got.signed.triage.value == "green"
    assert "CLEAR-OBJECTIVE" in {f.code for f in got.signed.flags}


def test_the_d_street_yards_carry_the_special_street_setback(corpus) -> None:
    """16.26.040 (C)(4): where the abutting street is proposed for widening
    or relocation, the minimum plus half the ultimate planned right-of-way,
    from the centerline. Nothing reads the TSP's project list per street
    line, so both street yards are qualified by a fact nobody answers."""
    from flats.provenance.store import ProvenanceStore
    from flats.rules.conditions import CONDITIONS
    from flats.score import flags as flag_plan

    for field in ("setback_front_ft", "setback_street_side_ft"):
        held = corpus[ESTACADA].zones["D"].values[field]
        assert held.qualified_by == WIDENING, field
    fact = CONDITIONS[WIDENING]
    assert fact.kind == "site_fact" and fact.assume is None
    code = flag_plan.fact_code(WIDENING)
    assert flag_plan.registry().types[code].severity >= flag_plan.colour_rules().yellow_at_severity
    said = " ".join(ProvenanceStore().quote(f"{ESTACADA}/16.26/16.26.040.txt#L33-L34").split())
    assert "proposed for widening or relocation" in said
    assert "plus one-half of the ultimate planned street right-of-way width" in said
    res = RuleSet(corpus).resolve(ESTACADA, "D", ("multi_story", "attached_wall"))
    assert WIDENING in res.unencoded


def test_the_same_lot_with_its_street_widening_unread_is_yellow(rules, policies) -> None:
    """As the bridge leaves it today: no D lot is GREEN until a person has
    read the lot's streets against the TSP project list."""
    got = _screen(rules, policies, *_inside(100, 105), 100, 105, widening=None)
    assert got.signed.colour is Colour.yellow
    assert fact_code(WIDENING) in {f.code for f in got.signed.flags}


def test_the_same_lot_with_its_access_spacing_unread_is_yellow(rules, policies) -> None:
    # EMC 16.116.010 (C): 50 ft from an intersection, street-class spacing
    # beyond it; with no class map read the frontage is unread (FOLLOWUPS 232).
    got = _screen(rules, policies, *_inside(100, 105), 100, 105, spacing=None)
    assert got.signed.colour is Colour.yellow
    assert "ACCESS-DRIVEWAY-SPACING-UNREAD" in {f.code for f in got.signed.flags}


def test_the_same_lot_off_the_back_streets_is_red_on_the_use(rules, policies) -> None:
    got = _screen(rules, policies, *FAR, 100, 105)
    assert got.signed.colour is Colour.red
    assert "use" in {b.check for b in got.signed.binds}


def test_a_lot_too_big_for_sixteen_an_acre_is_not_green(rules, policies) -> None:
    """A 22,000 sq ft lot holds four homes at under eight an acre."""
    got = _screen(rules, policies, *_inside(110, 200), 110, 200)
    density = {c.check: c for c in got.signed.checks}["min_density_du_per_acre"]
    assert (density.threshold, density.verdict.value) == (16, "fail")
    assert got.signed.triage.value != "green"


def test_a_lot_too_big_for_sixteen_an_acre_is_yellow_on_the_use_condition(
    rules, policies
) -> None:
    """FOLLOWUPS 203: the sixteen an acre is a condition of the fourplex use
    (16.26.020 (D)(4)(2)), not the big-lot flag below the yellow line. The lot
    shows YELLOW with DENSITY-USE and never GREEN, and no bind makes it RED
    (more pods could reach the density)."""
    got = _screen(rules, policies, *_inside(110, 200), 110, 200)
    codes = {f.code for f in got.signed.flags}
    assert "DENSITY-USE" in codes and "DENSITY-MIN" not in codes
    assert got.signed.colour is Colour.yellow
    assert "min_density_du_per_acre" not in {b.check for b in got.signed.binds}


def test_the_use_condition_turns_red_with_one_switch(rules, policies, monkeypatch) -> None:
    """Steph may rule the use refused below the density: one constant."""
    from flats.score import screen as screen_module

    monkeypatch.setattr(screen_module, "USE_DENSITY_MISS_IS_WALL", True)
    got = _screen(rules, policies, *_inside(110, 200), 110, 200)
    assert got.signed.colour is Colour.red
    assert "min_density_du_per_acre" in {b.check for b in got.signed.binds}
    assert "DENSITY-USE" not in {f.code for f in got.signed.flags}


def test_the_use_condition_is_encoded_in_d_only(corpus) -> None:
    from flats.rules.resolver import RuleSet as _RuleSet

    ruled = _RuleSet(load_rules())
    d = ruled.resolve("or/clackamas/estacada", "D", ("inside_mapped_use_area",))
    assert d.get("min_density_conditions_use") is True
    assert "16.26.020.txt#L11,L16" in d.values["min_density_conditions_use"].prov.quote
    for zone in ("C-2", "CMU", "NCR"):
        other = ruled.resolve("or/clackamas/estacada", zone)
        assert other.get("min_density_conditions_use") is None, zone


def test_the_lakeshore_trail_standards_never_reach_the_opened_area() -> None:
    """16.26.040's Lakeshore Trail easement and 10 percent open space bind
    "parcels adjacent to or containing the Lakeshore Trail"; the trail runs on
    the river side of OR 224, where 16.26.020 refuses the fourplex (re-read
    2026-12-05, cov-clack-c, from cant_tell)."""
    layer = load_rules()["or/clackamas/estacada"]
    card = layer.readings["16.26.040.txt#16.26.040"]
    assert card.outcome == "never"
    for words in ("Lakeshore Trail", "407 ft", "crosses OR 224", "estacada_street_widening_unread"):
        assert words in card.note
