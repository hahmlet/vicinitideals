"""Land a city annexed that keeps the county's zoning is never GREEN on the
county's numbers alone (pockets-measure, 2026-11-30).

quadfit's s3 now measures a ``zone: map`` pocket lot (Beaverton WAcnty,
Oregon City County, Hillsboro CO) under the county district read off the
county's map. The city is where the lot lies, and its code may replace part
of the county's there -- Beaverton BDC 10.40.1 has Chapters 30-80 supersede
-- which nothing here reads. The contracts:

* a map-pocket lot measured GREEN is YELLOW with POCKET-CITY-CODE;
* a YELLOW or RED keeps its colour (the flag rides along);
* a named-block pocket (Milwaukie R-MD on a county lot) and an ordinary lot
  are untouched: :func:`map_pocket_home` names only the map pockets.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    POCKET_CITY_CODE,
    lot_from_row,
    map_pocket_home,
    pocket_city_code_checked,
    screen_lot,
)
from flats.score.screen import CLOSER_LOOK_POCKET_CITY_CODE, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_split_zone import big_row  # noqa: E402

pytestmark = pytest.mark.unit

WAC = {"home_jurisdiction": "beaverton", "home_zone_raw": "WAcnty", "pocket_of": "or/washington/_unincorporated"}


def _coloured(s, triage):
    def paint(x):
        return dataclasses.replace(x, triage=triage, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=paint(s.screening), signed=paint(s.signed))


def _screened(corpus, policies, triage=Triage.green, **row):  # noqa: F811
    lot = lot_from_row(big_row(**row), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, _coloured(s, triage)


def test_only_a_map_pocket_is_named(corpus) -> None:  # noqa: F811
    layers = corpus.layers
    assert map_pocket_home(WAC, layers) == "or/washington/beaverton WAcnty"
    oc = {"home_jurisdiction": "oregon_city", "home_zone_raw": "County", "pocket_of": "or/clackamas/_unincorporated"}
    assert map_pocket_home(oc, layers) == "or/clackamas/oregon-city County"
    named = {"home_jurisdiction": "clackamas_unincorporated", "home_zone_raw": "R-MD", "pocket_of": "or/clackamas/milwaukie"}
    assert map_pocket_home(named, layers) is None
    assert map_pocket_home({"home_jurisdiction": "portland", "home_zone_raw": "R5", "pocket_of": None}, layers) is None
    assert map_pocket_home(WAC, None) is None


def test_a_map_pocket_lot_measured_green_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, jurisdiction="washington_unincorporated", zone="TO:BUS", **WAC)
    assert lot.map_pocket == "or/washington/beaverton WAcnty"
    got = pocket_city_code_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow
        assert CLOSER_LOOK_POCKET_CITY_CODE in x.reasons
        assert [f.code for f in x.flags] == [POCKET_CITY_CODE]
    assert got.signed.colour.value == "yellow"
    # Once is enough.
    again = pocket_city_code_checked(got, lot)
    assert [f.code for f in again.signed.flags] == [POCKET_CITY_CODE]
    assert again.signed.reasons.count(CLOSER_LOOK_POCKET_CITY_CODE) == 1


@pytest.mark.parametrize("triage", [Triage.yellow, Triage.red])
def test_a_yellow_or_red_keeps_its_colour(corpus, policies, triage) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, triage, jurisdiction="washington_unincorporated", zone="TO:BUS", **WAC)
    got = pocket_city_code_checked(s, lot)
    assert got.signed.triage is triage and got.screening.triage is triage


def test_every_other_lot_is_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, jurisdiction="portland", zone="R5")
    assert lot.map_pocket is None
    assert pocket_city_code_checked(s, lot) is s


def test_the_screen_raises_it_on_its_own(corpus, policies) -> None:  # noqa: F811
    """Wired into the bridge's pass, not only callable."""
    lot = lot_from_row(big_row(jurisdiction="washington_unincorporated", zone="TO:BUS", **WAC), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    assert s.signed.triage is not Triage.green
    assert CLOSER_LOOK_POCKET_CITY_CODE in s.signed.reasons
