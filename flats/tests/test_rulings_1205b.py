"""Steph's rulings of 2026-12-05 built by lane rulings-1205-b
(rulings.yaml ``2026-12-05-*``).

* Milwaukie (MMC 19.505.5.C.5): a townhouse within 50 ft of a front or street
  side lot line owes a covered porch at least 5 ft deep or front steps rising
  3 to 8 ft; the pod has neither -- RED on the four-unit-lot plan only
  (``2026-12-05-milwaukie-townhouse-porch-red``).
* Sandy (SDC 17.82.20 C): a covered porch at least five feet deep at every
  primary entrance beside a transit street -- RED, both plans
  (``2026-12-05-sandy-townhouse-porch-red``,
  ``2026-12-05-sandy-porch-reaches-one-lot``).
* Wilsonville (WC 4.140(.10)E): the planned-development density hold sits on
  the Planned Development zones only (``2026-12-05-wilsonville-pd-only-held``).
* Wilsonville (PWS 201.2.23): the driveway spacing and width rules reach every
  lot (``2026-12-05-wilsonville-driveway-rules-every-lot``), superseding the
  2026-09-01 route reading.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from flats import rulings
from flats.geom import driveway_spacing as ds
from flats.geom import pdx_transit
from flats.ingest import quadfit as q
from flats.provenance.store import ProvenanceStore
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import (
    CHECK_FIELD,
    FRONT_PORCH,
    FRONT_PORCH_DEPTH,
    FRONT_PORCH_STREET,
    FRONT_PORCH_TRANSIT,
    _MEASURED_FLAG,
)
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

MILWAUKIE = "or/clackamas/milwaukie"
SANDY = "or/clackamas/sandy"
WILSONVILLE = "or/clackamas/wilsonville"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def _lines(rel: str) -> list[str]:
    return ProvenanceStore().text_path(rel).read_text(encoding="utf-8").splitlines()


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- Milwaukie: the townhouse porch -------------------------------------------


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_milwaukie_asks_the_townhouse_porch_within_the_printed_50_ft(corpus, zone) -> None:
    assert corpus.resolve(MILWAUKIE, zone, ("unit_lots",)).get("front_porch_within_ft") == 50
    # The quadplex on one lot takes the middle housing standards (B.3).
    assert corpus.resolve(MILWAUKIE, zone, ()).get("front_porch_within_ft") is None


def test_milwaukie_quoted_lines() -> None:
    lines = _lines("or/clackamas/milwaukie/19.505/19.505.5.txt")
    assert "within 50 ft of a front or street side lot line" in lines[35]
    assert lines[229].startswith("Townhouses must include an area of transition")
    assert "at least 3 ft, and not more than 8 ft" in lines[235]
    assert "covered porch with a depth of at least 5 ft" in lines[240]
    assert "single dwellings on their own lot" in lines[16]
    assert "are not on separate lots are subject to the standards for" in lines[25]


def test_milwaukie_townhouse_within_50_ft_is_red_past_it_green() -> None:
    within = run(facts(front_porch_gap_ft=30.0, front_porch_tried=True), rules(front_porch_within_ft=50))
    assert check(within, FRONT_PORCH).verdict is Verdict.fails
    assert within.colour is Colour.red
    past = run(facts(front_porch_gap_ft=51.0, front_porch_tried=True), rules(front_porch_within_ft=50))
    assert past.colour is Colour.green


# --- Sandy: the covered porch beside a transit street --------------------------


@pytest.mark.parametrize("zone", ["R-1", "R-2", "R-3"])
@pytest.mark.parametrize("plan", [(), ("unit_lots",)])
def test_sandy_asks_the_printed_5_ft_porch_beside_a_transit_street(corpus, zone, plan) -> None:
    got = corpus.resolve(SANDY, zone, plan)
    assert got.get("front_porch_min_depth_ft") == 5
    assert got.get("front_porch_streets") == FRONT_PORCH_TRANSIT
    assert got.get("setback_front_max_streets") == "transit_or_district"


def test_sandy_quoted_lines() -> None:
    lines = _lines("or/clackamas/sandy/17.82/17.82.20.txt")
    assert "shall include a covered porch at least five feet in depth" in lines[29]
    assert lines[37].startswith("Exception for Flag Lots. Single-family homes, duplexes")
    reach = _lines("or/clackamas/sandy/17.82/17.82.10.txt")
    assert "all residential development located adjacent to a transit street" in reach[3]


def test_the_depth_check_names_its_field_flag_and_no_relief_reaches_it() -> None:
    assert CHECK_FIELD[FRONT_PORCH_DEPTH] == "front_porch_min_depth_ft"
    assert _MEASURED_FLAG[FRONT_PORCH_STREET] == "MEASURE-FRONT-PORCH-STREET"
    assert FRONT_PORCH_DEPTH in NO_ZONING_RELIEF
    from flats.score import flags as flag_plan

    assert "MEASURE-FRONT-PORCH-STREET" in flag_plan.registry()
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    assert f'"{FRONT_PORCH_DEPTH}":' in text


def _sandy(**over):
    return rules(front_porch_min_depth_ft=5, front_porch_streets=FRONT_PORCH_TRANSIT, **over)


def test_beside_a_transit_street_the_pod_fails_red() -> None:
    got = run(facts(front_max_classes=("clear", "transit")), _sandy())
    assert check(got, FRONT_PORCH_DEPTH).verdict is Verdict.fails
    assert got.colour is Colour.red
    # A hidden line cannot undo a transit street the map reads.
    got = run(facts(front_max_classes=("transit",), front_max_reach_hidden=True), _sandy())
    assert got.colour is Colour.red


def test_beside_no_transit_street_the_porch_is_not_owed() -> None:
    got = run(facts(front_max_classes=("clear", "clear")), _sandy())
    assert check(got, FRONT_PORCH_DEPTH) is None
    assert FRONT_PORCH_DEPTH not in got.unchecked
    assert got.colour is Colour.green


@pytest.mark.parametrize(
    "over",
    [
        {"front_max_classes": ("clear", "maybe")},
        {"front_max_classes": None},
        {"front_max_classes": ()},
        {"front_max_classes": ("clear",), "front_max_reach_hidden": True},
    ],
)
def test_an_unsettled_street_is_held_never_passed_never_failed(over) -> None:
    got = run(facts(**over), _sandy())
    assert check(got, FRONT_PORCH_DEPTH) is None
    assert FRONT_PORCH_DEPTH in got.unchecked
    assert "MEASURE-FRONT-PORCH-STREET" in codes(got)
    assert got.colour is Colour.yellow


def test_with_no_street_limit_every_lot_fails() -> None:
    got = run(facts(), rules(front_porch_min_depth_ft=5))
    assert check(got, FRONT_PORCH_DEPTH).verdict is Verdict.fails
    assert run(facts(), rules()).colour is Colour.green


def test_the_bridge_reads_the_classes_only_where_the_porch_asks(monkeypatch) -> None:
    seen = {}

    def classes(tm, lot, chains):
        seen["chains"] = chains
        return ("transit",)

    monkeypatch.setattr(pdx_transit, "front_max_map", lambda j: ("map", pdx_transit.NO_DISTRICTS))
    monkeypatch.setattr(pdx_transit, "front_max_classes", classes)
    monkeypatch.setattr(q, "_front_max_edges", lambda s: SimpleNamespace(edges=()))
    monkeypatch.setattr(q, "_front_max_chains", lambda edges: ("chain",))
    lot = SimpleNamespace(jurisdiction=SANDY, lot_geom=None, zone="R-1")
    held = {"setback_front_max_streets": "transit_or_district", "front_porch_streets": "transit"}
    s = SimpleNamespace(rules=held, lot=lot, envelope=None)
    assert q.front_max_classes(s) == ("transit",)
    assert seen["chains"] == ("chain",)
    s = SimpleNamespace(rules={"setback_front_max_streets": "transit_or_district"}, lot=lot, envelope=None)
    assert q.front_max_classes(s) is None


# --- Wilsonville: the planned-development hold ---------------------------------


@pytest.mark.parametrize("zone", ["PDR1", "PDR2", "PDR3", "PDR4", "PDR5", "PDR6", "RN", "V"])
def test_wilsonville_pd_zones_keep_the_hold(corpus, zone) -> None:
    assert corpus.resolve(WILSONVILLE, zone, ("unit_lots",)).get("townhouse_density_plan_unread") is True
    assert corpus.resolve(WILSONVILLE, zone, ()).get("townhouse_density_plan_unread") is None


@pytest.mark.parametrize("zone", ["R", "OTR"])
def test_wilsonville_other_zones_are_answered(corpus, zone) -> None:
    assert corpus.resolve(WILSONVILLE, zone, ("unit_lots",)).get("townhouse_density_plan_unread") is None


def test_wilsonville_pd_zone_lines() -> None:
    lines = _lines("or/clackamas/wilsonville/4/4.110.txt")
    assert 'Planned Development Residential, which shall be designated "PDR,"' in lines[4]
    assert lines[18] == "The RN zone is a Planned Development Residential zone."
    assert lines[20] == "The TC zone is a Planned Development zone."
    for rel in ("or/clackamas/wilsonville/4/4.122.txt", "or/clackamas/wilsonville/4/4.123.txt"):
        assert "not intended to be Planned Developments" in _lines(rel)[2]


# --- Wilsonville: driveway rules on every lot ----------------------------------


def _wv() -> ds.SpacingRules:
    got = ds.rules_for(WILSONVILLE)
    assert got is not None
    return got


def test_wilsonville_spacing_reaches_every_lot() -> None:
    wv = _wv()
    assert wv.applies is None
    (rule,) = wv.intersections
    assert rule.figure_ft == 50 and rule.basis == "curb_return"
    assert set(rule.cross) == {"local", "collector", "arterial"}


def _midblock() -> tuple[str, list[float]]:
    import json

    from flats.tests.test_utility_easement import X0, Y0

    edges = [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    return json.dumps(edges), [0.0]


def test_a_single_arterial_frontage_is_now_barred(monkeypatch) -> None:
    midblock, bearings = _midblock()
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "arterial")
    assert ds.read_lot(midblock, bearings, None, None, _wv())[0] == ds.BLOCKED
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "local")
    # No street centrelines: the 50 ft from an intersection cannot be read.
    assert ds.read_lot(midblock, bearings, None, None, _wv())[0] == ds.UNREAD
    # A local frontage with no intersection near it clears; one by a corner
    # passes only past 50 ft from the centreline plus the curb return.
    assert ds.chain_answer(100.0, [], "local", _wv()) == ds.CLEAR


def test_wilsonville_spacing_quoted_lines() -> None:
    lines = _lines("or/clackamas/wilsonville/pws.201.2.23.txt")
    assert lines[17].startswith("e. For residential developments, driveway access from the")
    assert "minimum of 50 feet" in lines[18]
    assert "near face of" in lines[18] and lines[19].startswith("curb at intersection")
    assert "minimum width of 12 feet for one-way traffic and 20" in lines[83]
    pws = _lines("or/clackamas/wilsonville/pws.txt")
    assert "Section 201.2.23" in pws[2381]


@pytest.mark.parametrize("zone", ["R", "OTR", "PDR3", "V"])
def test_wilsonville_driveway_width_every_lot(corpus, zone) -> None:
    for plan in ((), ("unit_lots",)):
        got = corpus.resolve(WILSONVILLE, zone, plan)
        assert got.get("driveway_min_width_two_way_ft") == 20
        assert got.get("driveway_min_width_one_way_ft") == 12


def test_the_september_route_reading_is_superseded() -> None:
    entries = {e.id: e for e in rulings.load()}
    old = entries["2026-09-01-wilsonville-pws-driveways-route-only"]
    assert old.superseded_by == "2026-12-05-wilsonville-driveway-rules-every-lot"
    for rid in (
        "2026-12-05-milwaukie-townhouse-porch-red",
        "2026-12-05-sandy-townhouse-porch-red",
        "2026-12-05-sandy-porch-reaches-one-lot",
        "2026-12-05-wilsonville-pd-only-held",
        "2026-12-05-wilsonville-driveway-rules-every-lot",
    ):
        assert entries[rid].encoded_in, rid
        for rel in entries[rid].encoded_in:
            assert (ROOT / rel).exists(), rel


def test_wilsonville_corner_driveway_takes_50_ft_from_the_curb() -> None:
    # PWS 201.2.23(e): 50 ft from the near face of curb at the intersection.
    # Pass: 50 + 30 ft half right-of-way + 35 ft return, then the apron.
    # Fail: short of 50 ft from the centreline at every placement.
    w = _wv()
    at_local = [(0.0, 30.0, "local")]
    assert ds.chain_answer(160.0, at_local, "local", w) == ds.CLEAR
    assert ds.chain_answer(80.0, at_local, "local", w) == ds.UNREAD
    assert ds.chain_answer(40.0, at_local, "local", w) == ds.BLOCKED
