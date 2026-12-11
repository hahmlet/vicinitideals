"""Which street a maximum front setback reaches outside Portland (front-max-l8,
FOLLOWUPS 247, 2026-12-10).

``front`` read the street lines as s4 cut them, where every street of a corner
is a front, so on a corner it was the unheld reading (MEASURE-FRONT-MAX-STREET)
however plainly the code named the front. ``named_front`` reads the front the
plan names under ``front_lot_line_corner`` -- Oregon City 17.04.490's narrowest
frontage, Fairview 19.13's entrance street, Washington County 106-113.1's
narrowest frontage -- and leaves the other street a street side.

Hillsboro's middle-housing zones meet a maximum on one facade (12.50.130
C.3.a), as SCR-MD, MU-N and SCR-V already did; MU-C holds it on every street
frontage (12.24.260).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from shapely.geometry import box

from flats.encode.load import load_trusted
from flats.ingest import quadfit
from flats.ingest.quadfit import front_max_streets
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, NAMED_FRONT, front_max_owed
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

MAX = {"setback_front_max_ft": 20}

#: A corner as s4 cuts it: an 80 ft street along y = 0 and a 200 ft street
#: along x = 80, both fronts until a plan names one.
CORNER = _edges(
    [(0, 0, 80, 0, F), (80, 0, 80, 200, F), (80, 200, 0, 200, R), (0, 200, 0, 0, S)],
    [0.0, 90.0],
)


def _drawn(building, edges, front_deg, which):
    lot = SimpleNamespace(edges=edges, zone="R-2", sidewalk_easement_ft=None)
    return SimpleNamespace(
        drawing={"fits": True, "building": [list(p) for p in building.exterior.coords]},
        lot=lot,
        street_edges=None,
        envelope=None,
        front_deg=front_deg,
        rules=rules(setback_front_max_streets=which, **MAX),
    )


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- the measure --------------------------------------------------------------


def test_the_named_front_is_the_only_front_measured() -> None:
    # 5 ft off the 80 ft street, 30 ft off the 200 ft one.
    got = front_max_streets(_drawn(box(10, 5, 50, 40), CORNER, 0.0, NAMED_FRONT))
    assert got is not None
    assert sorted((row[0], row[1]) for row in got) == [(False, 30.0), (True, 5.0)]


def test_no_named_front_leaves_both_streets_fronts() -> None:
    # A code that makes both streets fronts, or an alley that bars the name.
    got = front_max_streets(_drawn(box(10, 5, 50, 40), CORNER, None, NAMED_FRONT))
    assert got is not None and all(row[0] for row in got)


def test_front_keeps_reading_the_streets_as_cut() -> None:
    # ``front`` is unchanged: its zones (Wilsonville V among them) stay unheld
    # on a corner.
    got = front_max_streets(_drawn(box(10, 5, 50, 40), CORNER, 0.0, "front"))
    assert got is not None and all(row[0] for row in got)


def test_the_slide_reaches_for_the_named_front_alone() -> None:
    s = _drawn(box(10, 5, 50, 40), CORNER, 0.0, NAMED_FRONT)
    measured = front_max_streets(s)
    owed = quadfit._front_max_owed_rows(s, measured)
    assert [measured[i][0] for i in owed] == [True]
    every = _drawn(box(10, 5, 50, 40), CORNER, 0.0, "front")
    assert len(quadfit._front_max_owed_rows(every, front_max_streets(every))) == 2


# --- the screen ---------------------------------------------------------------


def _screened(building, which=NAMED_FRONT):
    measured = front_max_streets(_drawn(building, CORNER, 0.0, which))
    lot = facts(corner=True, front_max_streets=measured, front_max_tried=True)
    return run(lot, rules(setback_front_max_streets=which, **MAX))


def test_a_corner_within_on_its_named_front_passes() -> None:
    got = _screened(box(10, 5, 50, 40))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert "MEASURE-FRONT-MAX-STREET" not in codes(got)
    # The same building under ``front``: held, as before.
    held = _screened(box(10, 5, 50, 40), "front")
    assert "MEASURE-FRONT-MAX-STREET" in codes(held)
    assert held.colour is not Colour.green


def test_a_corner_within_on_its_street_side_alone_fails() -> None:
    # 40 ft off the named front, 5 ft off the side street.
    got = _screened(box(35, 40, 75, 80))
    assert check(got, FRONT_MAX).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_two_fronts_under_named_front_stay_unheld() -> None:
    two = ((True, 12.0, 12.0, 0.0), (True, 45.0, 45.0, 0.0))
    lot = facts(front_max_streets=two, front_max_tried=True)
    assert front_max_owed(rules(setback_front_max_streets=NAMED_FRONT, **MAX), lot)[0] == "unheld"


# --- the zones ----------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.mark.parametrize(
    ("jurisdiction", "zone"),
    [
        ("or/clackamas/oregon-city", "R-2"),
        ("or/clackamas/oregon-city", "C"),
        ("or/clackamas/oregon-city", "MUC-2"),
        ("or/multnomah/fairview", "R-6"),
        ("or/multnomah/fairview", "R-7.5"),
        ("or/multnomah/fairview", "R-10"),
        ("or/multnomah/fairview", "RM"),
        ("or/multnomah/fairview", "RM/TOZ"),
        ("or/washington/_unincorporated", "TO:R9-12"),
        ("or/washington/_unincorporated", "TO:R18-24"),
    ],
)
def test_named_front_zones(corpus, jurisdiction, zone) -> None:
    assert corpus.resolve(jurisdiction, zone).get("setback_front_max_streets") == NAMED_FRONT


@pytest.mark.parametrize(
    ("jurisdiction", "corner_rule"),
    [
        ("or/clackamas/oregon-city", "shortest"),
        ("or/multnomah/fairview", "entrance"),
        ("or/washington/_unincorporated", "shortest"),
    ],
)
def test_named_front_rests_on_a_code_that_names_the_corner_front(corpus, jurisdiction, corner_rule) -> None:
    layer = corpus.layers[jurisdiction]
    assert layer.defaults["front_lot_line_corner"].value == corner_rule


def test_wilsonville_village_keeps_the_front_as_cut(corpus) -> None:
    # Table V-1 note 10: a Village Center lot on two streets keeps two facades
    # to the front setback, and the Village Center is not mapped.
    assert corpus.resolve("or/clackamas/wilsonville", "V").get("setback_front_max_streets") == "front"


@pytest.mark.parametrize(
    "zone", ["SCR-LD", "SCR-OTC", "SCR-DNC", "SCC-SC", "SCC-MM", "MU-VTC", "SCR-MD", "SCR-V", "MU-N"]
)
def test_hillsboro_middle_housing_meets_the_maximum_on_one_facade(corpus, zone) -> None:
    assert corpus.resolve("or/washington/hillsboro", zone).get("setback_front_max_streets") == "one"


def test_hillsboro_mu_c_holds_every_street_frontage(corpus) -> None:
    assert corpus.resolve("or/washington/hillsboro", "MU-C").get("setback_front_max_streets") == "every"


@pytest.mark.parametrize("zone", ["UC-RM", "UC-MU", "UC-AC", "UC-NC", "UC-OR", "UC-RP"])
def test_hillsboro_urban_center_zones_stay_unheld(corpus, zone) -> None:
    # Their Front Property Line Coverage (a share of the primary street) is
    # not encoded; reading the maximum on one street would let a corner by.
    assert corpus.resolve("or/washington/hillsboro", zone).get("setback_front_max_streets") is None
