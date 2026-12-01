"""Steph's rulings of 2026-11-30 on the FOLLOWUPS 232 triage questions
(rulings.yaml ``2026-11-30-*``), the rulings-1130b lane.

* Tigard rowhouse porch (TDC 18.280.040.I): the pod has none -- RED, like
  Oregon City (``2026-11-30-tigard-rowhouse-porch-red``).
* Happy Valley, Wood Village, King City: an alley may be a "street" -- a lot on
  one is held YELLOW, never RED, like Milwaukie
  (``2026-11-30-alley-as-street-yellow-<city>``).
* Troutdale (TDC 8.120.B.1.a.ii): a lot that passes only at the quadplex
  table's yards, not the single-house ones, is YELLOW
  (``2026-11-30-troutdale-single-house-setbacks-yellow``).
* Wilsonville front-yard averaging (WC 4.182): GREEN with a warning flag
  (``2026-11-30-wilsonville-front-yard-averaging-flag``).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from flats import rulings as register
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import (
    CLOSER_LOOK_ALLEY_STREET,
    CLOSER_LOOK_SINGLE_HOUSE_SETBACKS,
    FRONT_PORCH_AREA,
    FRONT_YARD_AVERAGING,
    Triage,
    setback_doubts,
)
from flats.score.slack import Verdict
from flats.tests.test_quadfit_bridge import (
    corpus,  # noqa: F401  (fixture)
)
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"
HAPPY_VALLEY = "or/clackamas/happy-valley"
WOOD_VILLAGE = "or/multnomah/wood-village"
KING_CITY = "or/washington/king-city"
TROUTDALE = "or/multnomah/troutdale"
WILSONVILLE = "or/clackamas/wilsonville"
ROOT = Path(__file__).resolve().parents[2]

ROWHOUSE_ZONES = ["RES-A", "RES-B", "RES-C", "RES-D", "RES-E", "MUC", "MUR"]


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def entry(entry_id: str):
    got = [e for e in register.load() if e.id == entry_id]
    assert len(got) == 1, entry_id
    return got[0]


# --- 1. Tigard: the rowhouse porch ----------------------------------------------


@pytest.mark.parametrize("zone", ROWHOUSE_ZONES)
def test_tigard_asks_the_printed_48_sq_ft_porch_where_18_280_binds(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(TIGARD, zone).get("front_porch_min_sqft") == 48
    # On unit lots too: every Tigard pod is a rowhouse development.
    assert corpus.resolve(TIGARD, zone, ("unit_lots",)).get("front_porch_min_sqft") == 48


@pytest.mark.parametrize("zone", ["MU-CBD", "TMU"])
def test_tigard_s_downtown_and_triangle_are_outside_the_rowhouse_chapter(corpus, zone) -> None:  # noqa: F811
    # 18.280.020.C: the chapter does not apply in MU-CBD and TMU.
    assert corpus.resolve(TIGARD, zone).get("front_porch_min_sqft") is None


def test_the_pod_with_no_porch_is_red_in_tigard_and_no_relief_reaches_it() -> None:
    assert FRONT_PORCH_AREA in NO_ZONING_RELIEF
    got = run(facts(), rules(front_porch_min_sqft=48))
    assert check(got, FRONT_PORCH_AREA).verdict is Verdict.fails
    assert got.colour is Colour.red
    ruled = entry("2026-11-30-tigard-rowhouse-porch-red")
    assert ruled.source.startswith("Steph 2026-11-30")
    assert set(ruled.scope.zones) == set(ROWHOUSE_ZONES)


# --- 2. Happy Valley, Wood Village, King City: an alley may be a street ------------


@pytest.mark.parametrize(
    "where,zone",
    [(HAPPY_VALLEY, "R5"), (HAPPY_VALLEY, "R7"), (WOOD_VILLAGE, "LR 7.5"), (KING_CITY, "R-9")],
)
def test_the_alley_is_read_as_a_street_only_where_there_is_one(corpus, where, zone) -> None:  # noqa: F811
    assert corpus.resolve(where, zone, ("abuts_alley",)).get("alley_read_as_street") is True
    assert corpus.resolve(where, zone).get("alley_read_as_street") is False


def test_a_lot_on_an_alley_in_the_three_places_is_held_yellow_never_red() -> None:
    got = run(facts(), rules(alley_read_as_street=True))
    assert got.colour is Colour.yellow
    assert CLOSER_LOOK_ALLEY_STREET in got.reasons
    assert "ALLEY-AS-STREET" in codes(got)
    for slug in ("happy-valley", "wood-village", "king-city"):
        ruled = entry(f"2026-11-30-alley-as-street-yellow-{slug}")
        assert ruled.scope.city == slug and ruled.source.startswith("Steph 2026-11-30")


# --- 3. Troutdale: the single-house setbacks --------------------------------------


@pytest.mark.parametrize("zone", ["LDR-1", "LDR-2", "MDR"])
def test_troutdale_holds_the_single_house_yards_beside_the_quadplex_ones(corpus, zone) -> None:  # noqa: F811
    one_lot = corpus.resolve(TROUTDALE, zone)
    # The quadplex table's yards stay the screen's (3.130.B).
    assert one_lot.get("setback_front_ft") == 10
    assert one_lot.get("setback_rear_ft") == 10
    assert one_lot.get("setback_front_doubt_ft") == 20
    assert one_lot.get("setback_rear_doubt_ft") == 20
    assert setback_doubts(one_lot) == {"setback_front_ft": 20.0, "setback_rear_ft": 20.0}
    # The townhouse plat owes no single-house yard (8.130.B.1.b).
    plat = corpus.resolve(TROUTDALE, zone, ("unit_lots",))
    assert plat.get("setback_front_doubt_ft") is None
    assert setback_doubts(plat) == {}


def test_troutdale_hdr_has_no_single_house_column(corpus) -> None:  # noqa: F811
    assert setback_doubts(corpus.resolve(TROUTDALE, "HDR")) == {}


def test_a_doubt_no_deeper_than_the_yard_held_raises_nothing() -> None:
    held = SimpleNamespace(
        get=lambda name: {"setback_front_ft": 20, "setback_rear_ft": 10, "setback_front_doubt_ft": 20,
                          "setback_rear_doubt_ft": 20}.get(name)
    )
    assert setback_doubts(held) == {"setback_rear_ft": 20.0}


def _screened(colour: str, envelope_source: str = "flats"):
    triage = Triage.green if colour == "green" else Triage.yellow
    screening = SimpleNamespace(colour=Colour(colour), triage=triage, reasons=(), flags=())
    return SimpleNamespace(
        screening=screening,
        signed=screening,
        envelope=SimpleNamespace(source=envelope_source),
        design="pod",
        rules=SimpleNamespace(
            get=lambda name: {"setback_front_ft": 10, "setback_rear_ft": 10, "setback_front_doubt_ft": 20,
                              "setback_rear_doubt_ft": 20}.get(name)
        ),
    )


@pytest.mark.parametrize(
    "second,source,held",
    [("green", "flats", False), ("yellow", "flats", True), ("red", "flats", True), ("green", "quadfit", True)],
)
def test_a_green_that_misses_at_the_single_house_yards_is_held_yellow(
    monkeypatch, second, source, held
) -> None:
    from flats.ingest import quadfit

    asked: list = []

    def fake_once(lot, designs, *, rules, **kw):
        asked.append(rules.resolve("x"))
        return [_screened(second, source)]

    @dataclasses.dataclass(frozen=True)
    class Shot:
        triage: Triage
        reasons: tuple
        flags: tuple

        @property
        def colour(self):
            return Colour.green if self.triage is Triage.green else Colour.yellow

    @dataclasses.dataclass(frozen=True)
    class S:
        screening: Shot
        signed: Shot
        rules: object
        design: str = "pod"

    resolved = SimpleNamespace(values={}, get=lambda name: None)
    base_rules = SimpleNamespace(resolve=lambda *a, **k: resolved)
    green = S(
        screening=Shot(Triage.green, (), ()),
        signed=Shot(Triage.green, (), ()),
        rules=_screened("green").rules,
    )
    monkeypatch.setattr(quadfit, "_screen_lot_once", fake_once)
    got = quadfit.single_house_checked(
        green, None, rules=base_rules, policy=None, relief=None, step_deg=30.0, roads=None, bound=False
    )
    assert len(asked) == 1
    if held:
        assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
        assert CLOSER_LOOK_SINGLE_HOUSE_SETBACKS in got.signed.reasons
        assert [f.code for f in got.signed.flags] == [quadfit.SINGLE_HOUSE_SETBACKS]
    else:
        assert got is green


def test_a_plan_not_green_is_not_screened_again(monkeypatch) -> None:
    from flats.ingest import quadfit

    monkeypatch.setattr(quadfit, "_screen_lot_once", lambda *a, **k: pytest.fail("screened again"))
    yellow = _screened("yellow")
    assert quadfit.single_house_checked(
        yellow, None, rules=None, policy=None, relief=None, step_deg=30.0, roads=None, bound=False
    ) is yellow


def test_the_raised_rules_lift_only_the_yards_held_below_the_doubt() -> None:
    from flats.ingest.quadfit import _Raised

    @dataclasses.dataclass(frozen=True)
    class R:
        value: object

    @dataclasses.dataclass(frozen=True)
    class Z:
        values: dict

    base = SimpleNamespace(
        resolve=lambda *a, **k: Z({"setback_front_ft": R(10), "setback_rear_ft": R(25), "setback_side_ft": R(5)})
    )
    got = _Raised(base, {"setback_front_ft": 20.0, "setback_rear_ft": 20.0}).resolve("x")
    assert got.values["setback_front_ft"].value == 20.0
    assert got.values["setback_rear_ft"].value == 25
    assert got.values["setback_side_ft"].value == 5


# --- 4. Wilsonville: front-yard averaging, green with a warning ---------------------


@pytest.mark.parametrize("zone", ["R", "OTR", "PDR1", "PDR4", "PDR6", "RN", "V"])
def test_wilsonville_residential_zones_carry_front_yard_averaging(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(WILSONVILLE, zone).get("front_yard_averaging") is True


@pytest.mark.parametrize("zone", ["TC", "PDC", "PDI"])
def test_wilsonville_non_residential_zones_do_not(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(WILSONVILLE, zone).get("front_yard_averaging") is None


def test_front_yard_averaging_flags_and_keeps_the_colour() -> None:
    plain = run(facts(), rules())
    got = run(facts(), rules(front_yard_averaging=True))
    assert plain.colour is Colour.green
    assert got.colour is Colour.green
    assert "FRONT-YARD-AVERAGING" in codes(got)
    assert FRONT_YARD_AVERAGING not in got.reasons


# --- every new reason and flag is registered and said in words ----------------------


def test_every_new_reason_and_flag_is_registered() -> None:
    from flats.score import flags as flag_plan

    known = flag_plan.registry()
    for code in ("SINGLE-HOUSE-SETBACKS", "FRONT-YARD-AVERAGING", "ALLEY-AS-STREET"):
        assert code in known
    assert known["FRONT-YARD-AVERAGING"].severity < known["ALLEY-AS-STREET"].severity
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    for reason in (CLOSER_LOOK_SINGLE_HOUSE_SETBACKS, FRONT_YARD_AVERAGING, CLOSER_LOOK_ALLEY_STREET):
        assert f'"{reason}":' in text


# --- the lane's follow-up answers, 2026-11-30 ----------------------------------------

DOCS = ROOT / "flats" / "provenance" / "docs" / "or"


def _line(rel: str, n: int) -> str:
    return (DOCS / rel).read_text(encoding="utf-8").splitlines()[n - 1]


@pytest.mark.parametrize("zone", ["MUC", "MUR", "RES-D", "RES-E"])
def test_tigard_s_apartment_election_is_not_the_pod_s_path(corpus, zone) -> None:  # noqa: F811
    # Q1, Steph 2026-11-30: 18.280.020.A's election of 18.230 is not taken;
    # where apartments are allowed the porch still binds, so the lot stays RED.
    assert "elect to apply the standards of Chapter 18.230" in _line(
        "washington/tigard/18.280/18.280.020.txt", 7
    )
    assert corpus.resolve(TIGARD, zone).get("front_porch_min_sqft") == 48
    ruled = entry("2026-11-30-tigard-no-apartment-election")
    assert ruled.source.startswith("Steph 2026-11-30") and ruled.scope.city == "tigard"


def test_tigard_s_plan_districts_stay_red_on_the_porch(corpus) -> None:  # noqa: F811
    # Q2, Steph 2026-11-30: Bridgeport Village (MUC) and the River Terrace
    # Boulevard frontages keep the porch; Bridgeport asks one itself.
    assert "porches that are at least 48 square feet" in _line(
        "washington/tigard/18.620/18.620.080.txt", 17
    )
    assert "rowhouse" in _line("washington/tigard/18.640/18.640.060.txt", 29)
    assert corpus.resolve(TIGARD, "MUC").get("front_porch_min_sqft") == 48
    got = run(facts(), rules(front_porch_min_sqft=48))
    assert got.colour is Colour.red
    ruled = entry("2026-11-30-tigard-plan-district-porch-red")
    assert ruled.source.startswith("Steph 2026-11-30") and ruled.scope.city == "tigard"
    balcony = entry("2026-11-30-tigard-no-balcony-substitute")
    assert balcony.source.startswith("coordinator call 2026-11-30")


def test_troutdale_mdr_town_center_holds_the_single_house_frontage(corpus) -> None:  # noqa: F811
    # Q5, coordinator 2026-11-30: 3.130.A prints 20 ft in MDR (TC), 3.130.B 16.
    assert _line("multnomah/troutdale/3/3.130.txt", 12).split()[-6:] == ["20", "20", "20", "20", "N/A", "20"]
    assert _line("multnomah/troutdale/3/3.130.txt", 42).split()[-6:] == ["20", "20", "20", "16", "N/A", "20"]
    tc = corpus.resolve(TROUTDALE, "MDR", ("troutdale_town_center",))
    assert tc.get("min_frontage_ft") == 16
    assert setback_doubts(tc)["min_frontage_ft"] == 20.0
    # Outside the Town Center the two tables agree: nothing to raise.
    assert "min_frontage_ft" not in setback_doubts(corpus.resolve(TROUTDALE, "MDR"))
    # The townhouse plat owes no single-house figure.
    plat = corpus.resolve(TROUTDALE, "MDR", ("unit_lots", "troutdale_town_center"))
    assert plat.get("min_frontage_doubt_ft") is None
    ruled = entry("2026-11-30-troutdale-mdr-tc-single-house-frontage-yellow")
    assert ruled.source.startswith("coordinator call 2026-11-30")


def test_the_raised_rules_lift_the_frontage_too() -> None:
    from flats.ingest.quadfit import _Raised

    @dataclasses.dataclass(frozen=True)
    class R:
        value: object

    @dataclasses.dataclass(frozen=True)
    class Z:
        values: dict

    base = SimpleNamespace(resolve=lambda *a, **k: Z({"min_frontage_ft": R(16), "setback_front_ft": R(10)}))
    got = _Raised(base, {"min_frontage_ft": 20.0}).resolve("x")
    assert got.values["min_frontage_ft"].value == 20.0
    assert got.values["setback_front_ft"].value == 10
