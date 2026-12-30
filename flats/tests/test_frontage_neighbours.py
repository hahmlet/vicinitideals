"""The side neighbour that takes Portland's 90 ft frontage exception away (FOLLOWUPS 605)."""

from __future__ import annotations

import dataclasses
import json

import pandas as pd
import pytest
import shapely

from flats.ingest import frontage_neighbours as fn
from flats.ingest.quadfit import lot_from_row
from flats.provenance.store import ProvenanceStore
from flats.encode.load import load_trusted
from flats.score import flags as flag_plan
from flats.tests.test_portland_map_120 import EASTERN, FRONTAGE, _answered, _lot, _screen
from flats.tests.test_quadfit_bridge import row
from scripts.flats_frontage_neighbours import found

pytestmark = pytest.mark.unit

LISTED = "1N2E35CD  -03700"  # one house beside it on 14,980 sq ft of RM1: six homes asked


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_the_minimum_is_the_tables_and_rounds_as_the_code_says() -> None:
    of = lambda zone, sqft, homes=1: fn.Neighbour("x", zone, sqft, homes)  # noqa: E731
    assert of("RM1", 6250).minimum == 3  # 2.50, up
    assert of("RM1", 6249).minimum == 2  # 2.49, down
    assert of("RM1", 6250).fails and not of("RM1", 6249).fails
    assert of("RM1", 2500, 0).fails  # bare land holds no home
    assert not of("RM1", 1000, 0).fails  # too small to owe one
    assert not of("RM1", 20000, 2).fails  # a duplex is never read as short
    assert not of("R5", 20000).fails  # not multi-dwelling land
    store = ProvenanceStore()
    said = store.quote("or/multnomah/portland/33.120/33.120.206.txt#L37-L41")
    assert "Minimum Density" in said and "2,500" in said
    assert ".50 or above" in store.quote("or/multnomah/portland/33.930/33.930.020.txt#L9-L12")


def test_every_lot_on_file_has_a_neighbour_that_fails() -> None:
    got = fn.records()
    assert len(got) == 266
    assert all(n.fails and n.tlid != t for t, n in got.items())


def test_only_a_listed_portland_lot_is_answered_and_only_no() -> None:
    layers = load_trusted(strict=False).rules.layers
    listed = lot_from_row(row(jurisdiction="portland", zone="RM1", TLID=LISTED), layers)
    other = lot_from_row(row(jurisdiction="portland", zone="RM1", TLID="1N2E35CD  -99999"), layers)
    assert listed.observed[fn.FACT] is False
    assert fn.FACT not in other.observed
    assert not fn.refused("or/multnomah/gresham", LISTED)


def test_a_deep_narrow_lot_beside_one_house_is_red_and_was_held(corpus) -> None:
    lot = _answered(_lot(corpus, "RM1", 60, 166), **{FRONTAGE: True, EASTERN: False})
    assert _screen(corpus, lot).colour is flag_plan.Colour.yellow
    told = dataclasses.replace(lot, observed={**lot.observed, fn.FACT: False})
    assert _screen(corpus, told).colour is flag_plan.Colour.red


def test_the_writer_takes_a_side_neighbour_and_never_a_rear_one() -> None:
    def at(tlid, x, y, w, d, use, zone="RM1", built=0):
        b = [[x, y, x + w, y, "F"], [x + w, y, x + w, y + d, "S"], [x + w, y + d, x, y + d, "R"], [x, y + d, x, y, "S"]]
        return {"TLID": tlid, "zone": zone, "area_sqft": w * d, "LANDUSE": use, "BLDGSQFT": built,
                "wkb": shapely.to_wkb(shapely.box(x, y, x + w, y + d)), "edges_json": json.dumps(b)}

    rear = at("rear", 0, 166, 60, 166, "SFR")
    ask = lambda *near: found(pd.DataFrame([at("me", 0, 0, 60, 166, "SFR"), rear, *near]), ["me", "gone"])  # noqa: E731
    assert ask() == {}
    assert ask(at("side", 60, 0, 60, 166, "SFR"))["me"].tlid == "side"
    assert ask(at("flats", 60, 0, 60, 166, "MFR")) == {}
    assert ask(at("built", 60, 0, 60, 166, "VAC", built=900)) == {}
    assert ask(at("bare", 60, 0, 60, 166, "VAC"))["me"].homes == 0
