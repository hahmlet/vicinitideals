"""The side neighbour that takes Portland's 90 ft frontage exception away (FOLLOWUPS 605)."""

from __future__ import annotations

import dataclasses
import json

import pandas as pd
import pytest
import shapely

from flats.ingest import frontage_neighbours as fn
from flats.ingest import holds
from flats.ingest.quadfit import lot_from_row
from flats.provenance.store import ProvenanceStore
from flats.encode.load import load_trusted
from flats.score import flags as flag_plan
from flats.tests.test_portland_map_120 import EASTERN, FRONTAGE, _answered, _lot, _screen
from flats.tests.test_quadfit_bridge import row
from scripts.flats_frontage_neighbours import found

pytestmark = pytest.mark.unit

LISTED = "1N2E35CD  -03700"  # one house beside it on 14,980 sq ft of RM1: six homes asked
MET = "1N2E35CD  -05100"  # every side neighbour holds three homes or more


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


def test_every_lot_on_file_was_read() -> None:
    got = fn.records()
    assert len(got) == 266 and len(fn.still_open()) == 205


def test_only_a_portland_lot_read_as_met_is_answered_and_only_yes() -> None:
    layers = load_trusted(strict=False).rules.layers
    listed = lot_from_row(row(jurisdiction="portland", zone="RM1", TLID=MET), layers)
    still = lot_from_row(row(jurisdiction="portland", zone="RM1", TLID=LISTED), layers)
    other = lot_from_row(row(jurisdiction="portland", zone="RM1", TLID="1N2E35CD  -99999"), layers)
    assert listed.observed[fn.FACT] is True
    assert fn.FACT not in other.observed and fn.FACT not in still.observed
    assert not fn.met("or/multnomah/gresham", MET)


def test_a_lot_read_as_met_is_green_where_all_else_passes(corpus) -> None:
    lot = _answered(_lot(corpus, "RM1", 60, 166), **{FRONTAGE: True, EASTERN: False})
    told = dataclasses.replace(lot, observed={**lot.observed, fn.FACT: True})
    got = _screen(corpus, told)
    assert "min_frontage_ft" not in {b.check for b in got.binds} and fn.FACT.upper().replace("_", "-") not in str(got.flags)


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


def _red(checks: list[str], *, answer: bool | None = False, colour: str = "red", other: tuple[str, ...] = ()) -> dict:
    binds = [{"check": c} for c in checks]
    form = {"colour": colour, "binds": binds, "flags": []}
    return {
        "TLID": LISTED, "design": "pod80x25@3", "colour": colour, "triage": "unknown",
        "if_signed": "yellow" if checks == [holds.FRONTAGE_CHECK] else "red",
        "reasons": "RULE_UNVERIFIED", "if_signed_reasons": "RELIEF_UNCONFIRMED", "flags": "[]", "binds": json.dumps(binds),
        "failing": ",".join([*checks, "min_density_du_per_acre"]), "unchecked": "stories", "head": checks[0] if checks else None,
        "dominant": "min_density_du_per_acre", "observed": json.dumps({} if answer is None else {fn.FACT: answer}),
        "forms": json.dumps({
            "works_as": "neither", "kept": "apartment", "apartment": form,
            "townhomes": {**form, "binds": [*binds, *({"check": c} for c in other)]},
        }),
    }


def test_a_lot_red_only_on_the_90_ft_goes_out_yellow_and_says_why() -> None:
    """The list behind the RED was found faulty (coordinator 2026-12-30)."""
    frame = pd.DataFrame([_red([holds.FRONTAGE_CHECK])])
    out, lots = holds.unsettled(frame, fn.records(), fn.FACT)
    got = out.iloc[0]
    assert lots == [LISTED] and frame.iloc[0]["colour"] == "red"
    assert (got["colour"], got["triage"], got["if_signed"]) == ("yellow", "unknown", "yellow")
    assert got["binds"] is None and got["failing"] == got["head"] == "min_density_du_per_acre"
    assert got["unchecked"] == "stories,min_frontage_ft"
    assert got["reasons"].endswith(holds.FRONTAGE_REASON) and got["if_signed_reasons"].endswith(holds.FRONTAGE_REASON)
    [flag] = json.loads(got["flags"])
    assert flag["code"] == holds.FRONTAGE_FLAG and "what counts as the site" in flag["source"]
    assert flag_plan.colour([], [flag_plan.Flag.from_json(flag)]) is flag_plan.Colour.yellow
    forms = json.loads(got["forms"])
    assert forms["works_as"] == "neither"
    for name in ("apartment", "townhomes"):
        assert forms[name]["colour"] == "yellow" and not forms[name]["binds"]
        assert forms[name]["flags"][0]["code"] == holds.FRONTAGE_FLAG


def test_a_miss_of_the_drawn_spot_is_no_other_reason_and_a_miss_of_the_lot_is() -> None:
    spot = [holds.FRONTAGE_CHECK, "fire_access_ft", "front_setback_max_ft"]
    out, _ = holds.unsettled(pd.DataFrame([_red(spot, other=("fit_ft",))]), fn.records(), fn.FACT)
    got, forms = out.iloc[0], json.loads(out.iloc[0]["forms"])
    assert (got["colour"], got["if_signed"], got["binds"]) == ("yellow", "unknown", None)
    assert "no better spot was looked for" in json.loads(got["flags"])[0]["source"]
    assert forms["townhomes"]["colour"] == "red"  # it does not fit, whatever the street
    assert [b["check"] for b in forms["townhomes"]["binds"]] == [*spot[1:], "fit_ft"]
    for checks, kw in (
        ([holds.FRONTAGE_CHECK, "alley_open"], {}),  # RED for the lot's own sake too
        (["fire_access_ft"], {}),
        ([holds.FRONTAGE_CHECK], {"answer": None}),  # RED on a frontage rule of somewhere else
        ([], {"colour": "green"}),
        ([], {"colour": "yellow"}),
    ):
        frame = pd.DataFrame([_red(checks, **kw)])
        out, lots = holds.unsettled(frame, fn.records(), fn.FACT)
        assert not lots and out.equals(frame), checks
    other = pd.DataFrame([{**_red([holds.FRONTAGE_CHECK]), "TLID": "1N2E35CD  -99999"}])
    assert holds.unsettled(other, fn.records(), fn.FACT)[1] == []
    said = ProvenanceStore().quote("or/multnomah/portland/33.120/33.120.206.txt#L10-L11")
    assert "at least 90 feet of frontage" in said and "160 feet deep" in said


def test_a_lot_the_rule_may_still_stop_is_never_green() -> None:
    frame = pd.DataFrame([_red([], colour="green"), {**_red([], colour="green"), "TLID": MET}])
    out, lots = holds.held(frame, dict.fromkeys(fn.still_open(), holds.FRONTAGE_WORDS), holds.FRONTAGE_FLAG, holds.FRONTAGE_REASON)
    assert lots == [LISTED] and list(out["colour"]) == ["yellow", "green"]
