"""Sherwood's adopted street classification map (FOLLOWUPS 393): Figure 17 of
its 2014 TSP (Ord. 2014-012), traced onto Metro's centrelines, read by the
additional setback, the driveway spacing, and corner and through lots."""

from __future__ import annotations

import json
from collections import Counter
from functools import cache

import pytest

from flats.geom import driveway_spacing as ds
from flats.geom.corner_rank import Classed, filled
from flats.geom.street_class import CLASS_MAPS
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_corner_class_359 import EAST, EDGES, SOUTH, CHORD, _map

pytestmark = pytest.mark.unit

SHERWOOD = "or/washington/sherwood"
KEY = "street_class_sherwood"
RANK = {"Local": 0, "Neighborhood": 1, "Collector": 2, "Arterial": 3, "Principal Arterial": 4}


@cache
def _file() -> dict:
    return json.loads((AREAS_ROOT / CLASS_MAPS[KEY].traced).read_text(encoding="utf-8"))


def _props() -> list[dict]:
    return [f["properties"] for f in _file()["features"]]


def _of(name: str) -> Counter:
    return Counter(p["tsp_class"] for p in _props() if p["STREETNAME"] == name)


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def test_the_traced_figure_serves_sherwood_from_the_repository() -> None:
    spec = CLASS_MAPS[KEY]
    assert spec.traced == f"{SHERWOOD}/street-class.geojson" and spec.serves == (SHERWOOD,)
    assert spec.field == "tsp_class" and spec.rank == RANK and spec.access is False
    rules = ds.rules_for(SHERWOOD)
    assert rules.map == KEY and ds.spec_of(KEY) is spec
    assert set(rules.classes) == set(RANK)
    assert KEY not in ds.missing(AREAS_ROOT / "no-such-snapshot")


def test_every_line_is_a_class_or_says_why_it_is_held() -> None:
    src = _file()["source"]
    assert "Figure 17" in src["map"] and "2014-012" in src["adopted"]
    assert dict(Counter(p["tsp_class"] for p in _props())) == src["counts"]
    assert (AREAS_ROOT / SHERWOOD / "tsp-2014-functional-class.map-only.pdf").is_file()
    for p in _props():
        assert p["tsp_class"] in {*RANK, "Undrawn"}
        assert (p["tsp_class"] == "Undrawn") == bool(p.get("held")), p


def test_the_code_and_the_plan_name_the_figure() -> None:
    assert "Transportation System Plan, Figure 17" in _text(f"{SHERWOOD}/16.106/16.106.020.txt#L1-L4")
    assert "Figure 17 shows the street functional classification system in the city" in _text(
        f"{SHERWOOD}/tsp.functional-class.txt#L1-L6"
    )
    assert "must access the street with the lowest classification" in _text(
        ds.rules_for(SHERWOOD).corner_rank.quote
    )


#: Read by eye off Figure 17, 2026-12-23, against the traced file drawn beside it.
BY_EYE = {
    "Arterial": ("ROY ROGERS", "TUALATIN SHERWOOD", "SHERWOOD", "SUNSET", "MURDOCK", "BROOKMAN", "LADD HILL",
                 "BAKER", "TONQUIN", "ELWERT"),
    "Collector": ("HANDLEY", "MEINECKE", "TIMBREL", "CENTURY", "LANGER", "LANGER FARMS", "BORCHERS", "EDY",
                  "CEDAR BROOK", "HERMAN"),
    "Neighborhood": ("COPPER", "BEDSTRAW", "DEWEY", "WOODHAVEN", "STELLAR", "HALL", "LINCOLN", "WILLAMETTE",
                     "DIVISION", "CASCARA", "HIGHPOINT", "INKSTER", "PINEHURST"),
    "Local": ("SWANSTROM", "WILLOW", "LOWER ROY", "ORLAND", "BUSHONG", "KINGLET", "CARLSON", "FITCH", "NORTON"),
    "Principal Arterial": ("PACIFIC",),
}


@pytest.mark.parametrize("cls", sorted(BY_EYE))
def test_named_streets_carry_the_figures_class(cls) -> None:
    for name in BY_EYE[cls]:
        got = _of(name)
        assert got and got.most_common(1)[0][0] == cls, (name, got)


def test_table_2s_changes_and_the_county_are_never_read_quieter() -> None:
    # Table 2: Herman Road, Baler Way (Langer to Century) and Brookman Road rose.
    assert set(_of("HERMAN")) == {"Collector"} and set(_of("BROOKMAN")) == {"Arterial"}
    assert _of("BALER")["Collector"] >= 2 and _of("BALER")["Local"] >= 2
    # Where the county's adopted map classes a line, no quieter class stands.
    drawn = [p for p in _props() if p.get("county_class")]
    assert len(drawn) > 200
    for p in drawn:
        assert RANK[p["tsp_class"]] >= RANK[p["county_class"]], p
    # Railroad St: drawn local, a collector to Metro, no county class: unread.
    assert "Undrawn" in _of("RAILROAD")


def test_a_corner_lot_ranks_its_streets_by_the_figure() -> None:
    rules = ds.rules_for(SHERWOOD)
    got = filled(
        EDGES, None, [Classed((SOUTH, CHORD), "collector"), Classed((EAST,), "local")],
        _map(SHERWOOD, (2, 0)), rules, ds.spec_of(rules.map),
    )
    assert got == [2, 2, 0, None]
    # An unread street stays unread: the lot is held, not opened.
    got = filled(
        EDGES, None, [Classed((SOUTH, CHORD), "collector"), Classed((EAST,), None)],
        _map(SHERWOOD, (2, "none")), rules, ds.spec_of(rules.map),
    )
    assert got == [2, 2, None, None]
