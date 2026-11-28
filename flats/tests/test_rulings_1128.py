"""Steph's rulings of 2026-11-28 (rulings.yaml ``2026-11-28-*``).

* Oregon City South End (OCMC 17.22.050.A): a home within 20 ft of the street
  owes a front porch the pod does not have -- RED
  (``2026-11-28-oregon-city-south-end-porch-red``).
* Milwaukie (MMC 19.201): "street" includes an alley, read literally -- a lot
  on an alley is held YELLOW, never RED
  (``2026-11-28-milwaukie-street-includes-alley``).
* Beaverton (EDM 210.21.I): whether the pod's drive is a "parking lot
  driveway" kept 10 ft off a side lot line is unsettled -- a lane nearer is
  YELLOW, never RED (``2026-11-28-beaverton-parking-lot-driveway``).
* Portland's visitability rule (33.110.265.E.3) ends 2027-01-01 and is not
  screened (``2026-11-28-portland-visitability-ends``): nothing to test but
  that nothing holds a lot on it.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import box

from flats.geom import driveway_lot_line as dll
from flats.geom.edges import EdgeClass
from flats.ingest import porch
from flats.ingest.quadfit import PARKING_LOT_DRIVEWAY_FLAG, driveway_unsettled_checked
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import (
    CHECK_FIELD,
    CLOSER_LOOK_ALLEY_STREET,
    CLOSER_LOOK_PARKING_LOT_DRIVEWAY,
    FRONT_PORCH,
    FRONT_PORCH_DRAWN,
    Triage,
    _MEASURED_FLAG,
)
from flats.score.slack import Verdict
from flats.tests.test_driveway_lot_line import _beaverton
from flats.tests.test_quadfit_bridge import (
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

OREGON_CITY = "or/clackamas/oregon-city"
MILWAUKIE = "or/clackamas/milwaukie"
BEAVERTON = "or/washington/beaverton"
ROOT = Path(__file__).resolve().parents[2]


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- Oregon City South End: the porch ------------------------------------------


@pytest.mark.parametrize("zone", ["R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2"])
def test_the_south_end_asks_the_porch_at_the_printed_20_ft(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(OREGON_CITY, zone, ("oregon_city_south_end",)).get("front_porch_within_ft") == 20
    # Outside the traced area the chapter does not reach the pod.
    assert corpus.resolve(OREGON_CITY, zone).get("front_porch_within_ft") is None
    assert corpus.resolve(OREGON_CITY, zone, ("oregon_city_park_place",)).get("front_porch_within_ft") is None


def test_the_porch_check_names_its_field_and_no_relief_reaches_it() -> None:
    assert CHECK_FIELD[FRONT_PORCH] == "front_porch_within_ft"
    assert _MEASURED_FLAG[FRONT_PORCH_DRAWN] == "MEASURE-FRONT-PORCH"
    assert FRONT_PORCH in NO_ZONING_RELIEF


def test_a_building_within_20_ft_of_the_street_is_red() -> None:
    got = run(facts(front_porch_gap_ft=15.0, front_porch_tried=True), rules(front_porch_within_ft=20))
    assert check(got, FRONT_PORCH).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_twenty_feet_exactly_is_within() -> None:
    # "within twenty feet" takes in 20 ft: not a pass. Inside the drawing's
    # half-foot raster, so held, never GREEN.
    got = run(facts(front_porch_gap_ft=20.0, front_porch_tried=True), rules(front_porch_within_ft=20))
    assert check(got, FRONT_PORCH).verdict is not Verdict.passes
    assert got.colour is not Colour.green


def test_a_building_past_20_ft_owes_no_porch() -> None:
    got = run(facts(front_porch_gap_ft=21.05, front_porch_tried=True), rules(front_porch_within_ft=20))
    assert check(got, FRONT_PORCH).verdict is Verdict.passes
    assert got.colour is Colour.green


def test_porch_tried_with_nothing_drawn_is_held_never_passed() -> None:
    got = run(facts(front_porch_tried=True), rules(front_porch_within_ft=20))
    assert check(got, FRONT_PORCH) is None
    assert "MEASURE-FRONT-PORCH" in codes(got)
    assert got.colour is not Colour.green


def test_no_porch_rule_reads_nothing() -> None:
    got = run(facts(front_porch_gap_ft=0.0, front_porch_tried=True), rules())
    assert check(got, FRONT_PORCH) is None
    assert FRONT_PORCH not in got.unchecked
    assert got.colour is Colour.green


def _ring(geom) -> list[list[float]]:
    return [list(p) for p in geom.exterior.coords]


def _porch_plan(building, *, edges, easement=None, cut=False):
    lot = SimpleNamespace(edges=edges, zone="R-10", sidewalk_easement_ft=easement)
    envelope = SimpleNamespace(source="flats" if cut else "quadfit")
    return SimpleNamespace(
        drawing={"fits": True, "building": _ring(building)},
        lot=lot,
        street_edges=None,
        envelope=envelope,
        rules=None,
    )


def test_the_porch_gap_is_the_building_s_nearest_street_line() -> None:
    interior = _edges([(0, 0, 100, 0, F), (100, 0, 100, 140, S), (100, 140, 0, 140, R), (0, 140, 0, 0, S)], [0.0])
    s = _porch_plan(box(10, 22, 90, 47), edges=interior)
    assert porch.porch_gap(s) == pytest.approx(22.0)
    # A sidewalk easement on the lot is nearer than the line.
    s = _porch_plan(box(10, 22, 90, 47), edges=interior, easement=3.0)
    assert porch.porch_gap(s) == pytest.approx(19.0)


def test_a_corner_s_side_street_counts_and_an_alley_does_not() -> None:
    corner = _edges(
        [(0, 0, 100, 0, F), (100, 0, 100, 140, EdgeClass.street_side), (100, 140, 0, 140, R), (0, 140, 0, 0, S)],
        [0.0, 90.0],
    )
    s = _porch_plan(box(5, 30, 85, 55), edges=corner)
    assert porch.porch_gap(s) == pytest.approx(15.0)  # 15 ft off the side street
    alley = dataclasses.replace(
        corner,
        edges=tuple(
            dataclasses.replace(e, cls=S, alley=True) if e.cls is EdgeClass.street_side else e
            for e in corner.edges
        ),
    )
    s = _porch_plan(box(5, 30, 85, 55), edges=alley)
    assert porch.porch_gap(s) == pytest.approx(30.0)


def test_nothing_fitting_drawn_is_not_measured() -> None:
    interior = _edges([(0, 0, 100, 0, F), (100, 0, 100, 140, S), (100, 140, 0, 140, R), (0, 140, 0, 0, S)], [0.0])
    s = _porch_plan(box(10, 22, 90, 47), edges=interior)
    s.drawing["fits"] = False
    assert porch.porch_gap(s) is None


# --- Milwaukie: "street" includes alley ----------------------------------------


@pytest.mark.parametrize("zone", ["R-MD", "R-HD", "GMU"])
def test_milwaukie_reads_the_alley_as_a_street_only_where_there_is_one(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(MILWAUKIE, zone, ("abuts_alley",)).get("alley_read_as_street") is True
    assert corpus.resolve(MILWAUKIE, zone).get("alley_read_as_street") is False


def test_a_lot_on_an_alley_is_held_yellow_never_red() -> None:
    plain = run(facts(), rules())
    assert plain.colour is Colour.green
    got = run(facts(), rules(alley_read_as_street=True))
    assert got.colour is Colour.yellow
    assert CLOSER_LOOK_ALLEY_STREET in got.reasons
    assert "ALLEY-AS-STREET" in codes(got)
    # No alley: untouched.
    got = run(facts(), rules(alley_read_as_street=False))
    assert got.colour is Colour.green and "ALLEY-AS-STREET" not in codes(got)


# --- Beaverton: EDM 210.21.I parking lot driveways ------------------------------


def test_the_edm_floor_is_the_printed_10_ft_to_side_lines_in_every_zone() -> None:
    got = dll.unsettled_for(BEAVERTON)
    assert got is not None and got.figure_ft == 10 and got.lines == frozenset({"side"})
    assert dll.unsettled_for("or/washington/hillsboro") is None
    # Stored as printed: the cited line holds the figure.
    path, _, lines = got.quote.partition("#L")
    text = (ROOT / "flats" / "provenance" / "docs" / path).read_text(encoding="utf-8").splitlines()
    first = int(lines.split("-")[0])
    assert "ten (10) feet to a side lot" in text[first - 1]


def _held(s) -> bool:
    return (
        CLOSER_LOOK_PARKING_LOT_DRIVEWAY in s.signed.reasons
        and [f.code for f in s.signed.flags if f.code == PARKING_LOT_DRIVEWAY_FLAG] == [PARKING_LOT_DRIVEWAY_FLAG]
    )


def test_a_lane_10_ft_off_the_side_line_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 10, 81, zone="R5")  # 10 ft drawn off the east line
    assert driveway_unsettled_checked(s) is s


def test_a_lane_nearer_is_yellow_never_red_in_any_zone(corpus, policies) -> None:  # noqa: F811
    for zone in ("R5", "RMC"):
        s = _beaverton(corpus, policies, 10, 90, zone=zone)  # 1 ft drawn, 5 ft room: 6
        got = driveway_unsettled_checked(s)
        assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
        assert _held(got)
        assert not [b for b in got.signed.binds if b.check == CLOSER_LOOK_PARKING_LOT_DRIVEWAY]


def test_the_slide_is_credited(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 11, 87)  # 4 ft drawn, 6 ft room west: 10
    assert driveway_unsettled_checked(s) is s


def test_a_red_lot_is_left_red(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 10, 90)

    def red(x):
        return dataclasses.replace(x, triage=Triage.red)

    s = dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))
    assert driveway_unsettled_checked(s) is s


def test_other_places_are_not_asked(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 10, 90, layer="or/washington/hillsboro")
    assert driveway_unsettled_checked(s) is s


# --- every new reason has words --------------------------------------------------


def test_every_new_reason_and_flag_is_registered() -> None:
    from flats.score import flags as flag_plan

    known = flag_plan.registry()
    for code in ("ALLEY-AS-STREET", PARKING_LOT_DRIVEWAY_FLAG, "MEASURE-FRONT-PORCH"):
        assert code in known
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    for reason in (FRONT_PORCH, CLOSER_LOOK_ALLEY_STREET, CLOSER_LOOK_PARKING_LOT_DRIVEWAY):
        assert f'"{reason}":' in text


def test_nothing_holds_a_portland_lot_on_visitability() -> None:
    # 2026-11-28-portland-visitability-ends: no field, flag or reason reads it.
    for rel in ("flats/score/screen.py", "flats/config/flags.yaml", "flats/rules/fields.py"):
        assert "visitab" not in (ROOT / rel).read_text(encoding="utf-8").lower()

