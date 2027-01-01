"""The fast split into four for-sale lots, and the land that does not have it (FOLLOWUPS 614)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
import shapely
import yaml

from flats.ingest import fast_split as f
from flats.ingest import unit_lots
from flats.score import cites

pytestmark = pytest.mark.unit

RULES = f.load_rules()
FLATS = Path(f.CONFIG).parents[1]
DOCS = FLATS / "provenance" / "docs"
RAW = yaml.safe_load(f.CONFIG.read_text(encoding="utf-8"))["places"]
PDX, GROVE, CORNELIUS = "or/multnomah/portland", "or/washington/forest-grove", "or/washington/cornelius"


def _zones(layer):
    doc = yaml.safe_load((FLATS / "config" / "jurisdictions" / f"{layer}.yaml").read_text(encoding="utf-8"))
    return set(map(str, doc["zones"]))


def _at(cite):
    """The text at every line range a cite names, its spaces taken out."""
    path, _, at = cite.partition("#")
    lines = (DOCS / path).read_text(encoding="utf-8", errors="replace").splitlines()
    got = []
    for part in at.split(","):
        first, _, last = part.replace("L", "").partition("-")
        got += lines[int(first) - 1:int(last or first)]
    return re.sub(r"\s", "", " ".join(got))


def _row(zone="CM2", layer=PDX, colour="green", tlid="1N1E01AB  -00100", reasons=""):
    return {
        "TLID": tlid, "design": "pod80x25@3", "layer_id": layer, "jurisdiction": layer, "zone": zone, "colour": colour,
        "triage": colour, "if_signed": colour, "reasons": reasons, "if_signed_reasons": reasons, "flags": "[]",
    }


def _run(*rows, pieces=None):
    frame, found = f.run(pd.DataFrame(list(rows)), RULES, pieces)
    return frame, found


def _rests_on(flag):
    """The passages and rulings a stored flag resolves to."""
    how = cites.resolve(flag)
    return {*how.code, *how.ruling}


def _flags(frame, i=0):
    return json.loads(frame.iloc[i]["flags"])


# --- the file ----------------------------------------------------------------------


def test_every_place_s_quote_stands_at_the_line_it_cites():
    for layer, p in RAW.items():
        if p.get("text"):
            assert re.sub(r"\s", "", p["quote"]) in _at(p["text"]), layer
        for group in p.get("other") or ():
            own = {**p, **group}
            assert re.sub(r"\s", "", own["quote"]) in _at(own["text"]), (layer, group["zones"])
            assert group.get("law") is None or _at(group["law"]), (layer, group["zones"])
        for zone, line in (p.get("open") or {}).items():
            assert re.sub(r"\s", "", line["quote"]) in _at(line["cite"]), (layer, zone)
            assert zone in _at(line["cite"]).replace(" ", ""), (layer, zone)


def test_portland_is_steph_s_ruling_and_every_other_place_a_coordinator_call():
    assert RULES[PDX].ruling == f.RULING and RULES[PDX].day == "January 1, 2027"
    assert {p.ruling for layer, p in RULES.items() if layer != PDX} == {f.CALL}
    register = {r["id"]: r for r in yaml.safe_load((FLATS / "config" / "rulings.yaml").read_text(encoding="utf-8"))}
    assert register[f.RULING]["ruling"] == (
        '"We are going to treat it as condo, so unavailable for home sales. Yellow with flag"'
    )
    assert register[f.RULING]["scope"] == {"county": "multnomah", "city": "portland"}
    for call in (f.CALL, f.HOMES_CALL):
        assert register[call]["ruling"].startswith("COORDINATOR CALL 2026-12-31, not a Steph ruling; Steph may overrule.")


def test_portland_s_zones_are_all_sorted_and_agree_with_the_new_lots_check():
    """PCC 33.644.020 names the zones that keep the split; every other zone of the city is held."""
    place = RULES[PDX]
    assert place.homes == unit_lots.load_rules().own_route
    assert place.homes | place.held == _zones(PDX) and not place.open
    assert {"CR", "CM1", "CM2", "CM3", "CE", "CX", "EX", "CI1", "CI2", "IR"} <= place.held


def test_every_zone_named_is_one_the_place_has():
    for layer, place in RULES.items():
        assert (gone := (place.homes | place.open | place.held | place.other.keys()) - _zones(layer)) == set(), (layer, gone)


def test_every_place_with_rules_is_in_the_file():
    """A place left out holds every GREEN it has as unread: safe, and wrong for its houses."""
    have = {
        f"or/{p.parent.name}/{p.stem}" for p in (FLATS / "config" / "jurisdictions" / "or").glob("*/*.yaml")
        if (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("zones")
    }
    assert have - RULES.keys() == set()


@pytest.mark.parametrize("damage", ["twice", "no line", "open without a line", "other twice", "other without a verdict"])
def test_a_file_that_cannot_be_right_is_refused(tmp_path, damage):
    place = {"name": "X", "homes": ["A"], "held": ["B"], "text": "t", "quote": "q", "why": "w"}
    if damage == "twice":
        place["held"] = ["A"]
    elif damage == "no line":
        del place["quote"]
    elif damage.startswith("other"):
        place["other"] = [{"zones": ["A"], "has": "no"} if damage == "other twice" else {"zones": ["D"]}]
    else:
        place["open"] = {"C": {"cite": "c"}}
    path = tmp_path / "x.yaml"
    path.write_text(yaml.safe_dump({"places": {"or/a/b": place}}), encoding="utf-8")
    with pytest.raises(ValueError, match="or/a/b"):
        f.load_rules(path)


# --- a lot's own zone ----------------------------------------------------------------


@pytest.mark.parametrize("zone", sorted(RULES[PDX].held))
def test_portland_business_land_is_yellow_with_the_flag(zone):
    frame, found = _run(_row(zone))
    row = frame.iloc[0]
    assert (row["colour"], row["triage"], row["if_signed"]) == ("yellow", "unknown", "unknown")
    assert row["reasons"] == row["if_signed_reasons"] == f.REASON
    (flag,) = _flags(frame)
    assert flag["code"] == f.FLAG
    assert "isn't available here from January 1, 2027" in flag["source"] and f"this lot is zoned {zone}" in flag["source"]
    assert "sold as condos" in flag["source"]
    assert {f.RULING, "or/multnomah/portland/amended/ord192241.txt#L3749-L3750"} <= (on := _rests_on(flag)) and f.CALL not in on
    assert found.lots == ["1N1E01AB  -00100"] and found.by_zone == {f"{PDX}/{zone}": 1}


@pytest.mark.parametrize("zone", sorted(RULES[PDX].homes))
def test_portland_house_and_apartment_land_keeps_its_colour(zone):
    frame, found = _run(_row(zone))
    assert frame.iloc[0]["colour"] == "green" and _flags(frame) == [] and found.lots == []


def test_a_red_is_never_lifted_and_a_yellow_says_it_too():
    frame, found = _run(_row(colour="red", tlid="R", reasons="FIT"), _row(colour="yellow", tlid="Y", reasons="OTHER"))
    assert list(frame["colour"]) == ["red", "yellow"] and found.lots == ["Y"]
    assert list(frame["reasons"]) == ["FIT", f"OTHER,{f.REASON}"]


def test_outside_portland_the_words_name_the_place_s_rule_and_the_coordinator_call():
    frame, _ = _run(_row("CC", GROVE))
    (flag,) = _flags(frame)
    assert frame.iloc[0]["colour"] == "yellow" and "2027" not in flag["source"]
    assert f.CALL in (on := _rests_on(flag)) and f.RULING not in on


def test_a_business_zone_whose_own_code_gives_the_split_stays_green():
    frame, found = _run(_row("CR", CORNELIUS), _row("MU-N", "or/washington/hillsboro", tlid="H"))
    assert set(frame["colour"]) == {"green"} and found.lots == []


NOT_AVAILABLE = {
    "or/washington/hillsboro": {"MR-2", "MR-3", "SCR-HD", "UC-RM"}, "or/multnomah/troutdale": {"HDR"},
    "or/clackamas/estacada": {"R-3"}, "or/clackamas/sandy": {"SFR", "R-1", "R-2", "R-3"},
}
NOT_SHOWN = {
    GROVE: {"RH"}, CORNELIUS: {"A-2", "MHP"}, "or/clackamas/estacada": {"R-1", "R-2", "NCR"}, "or/clackamas/canby": {"R-1", "R-1.5", "R-2"},
    "or/clackamas/molalla": {"R-1", "R-2", "R-3", "R-5"}, "or/clackamas/johnson-city": {"MR1"}, "or/clackamas/rivergrove": {"R10"},
    "or/clackamas/gladstone": {"MR"}, "or/washington/beaverton": {"MR"},
}


def test_the_residential_zones_without_the_split_are_the_ones_read():
    got = {(layer, zone): at.sure for layer, p in RULES.items() for zone, at in p.other.items()}
    want = {(layer, z): sure for sure, places in ((True, NOT_AVAILABLE), (False, NOT_SHOWN)) for layer, zs in places.items() for z in zs}
    assert got == want


@pytest.mark.parametrize("layer", ["canby", "estacada", "molalla", "sandy", "johnson-city", "rivergrove"])
def test_no_zone_has_it_in_a_city_state_law_does_not_ask_for_four_homes(layer):
    """ORS 197A.420 (3) asks a small city outside Metro for duplexes, and (2) leaves out the tiny Metro ones."""
    place = RULES[f"or/clackamas/{layer}"]
    assert not place.homes and not place.open


@pytest.mark.parametrize(("sure", "layer", "zone"), [
    (sure, layer, z) for sure, places in ((True, NOT_AVAILABLE), (False, NOT_SHOWN)) for layer, zs in places.items() for z in sorted(zs)
])
def test_a_residential_zone_without_it_is_yellow_and_says_which(sure, layer, zone):
    frame, found = _run(_row(zone, layer))
    (flag,) = _flags(frame)
    assert frame.iloc[0]["colour"] == "yellow" and frame.iloc[0]["reasons"] == f.REASON and found.unread == []
    assert flag["source"].startswith(
        "The fast split into four for-sale lots isn't available here: " if sure
        else "The city's code does not show that the fast split into four for-sale lots is available here: "
    )
    assert f"this lot is zoned {zone}" in flag["source"] and "condos" in flag["source"]
    on = _rests_on(flag)
    assert f.HOMES_CALL in on and not {f.CALL, f.RULING} & on
    assert set(RULES[layer].other[zone].cite.split("; ")) <= on


def test_part_of_a_house_lot_in_a_zone_not_shown_to_have_it():
    frame, found = _run(_row("RM", GROVE), pieces=lambda lots: {t: {"RH": 500.0} for t in lots})
    assert found.partly == found.lots != [] and "about 500 sq ft of this lot is zoned RH" in _flags(frame)[0]["source"]
    assert _flags(frame)[0]["source"].startswith("The city's code does not show")


def test_a_green_nobody_read_the_zone_of_is_held_and_a_yellow_is_left_alone():
    frame, found = _run(
        _row("NMU", "or/washington/_unincorporated", tlid="A"), _row("X", "or/nowhere/at-all", tlid="B"),
        _row("NMU", "or/washington/_unincorporated", "yellow", tlid="C", reasons="OTHER"),
    )
    assert list(frame["colour"]) == ["yellow"] * 3 and found.lots == found.unread == ["A", "B"]
    assert "nobody has read" in _flags(frame)[0]["source"] and _flags(frame, 2) == []


# --- a lot in two zones ----------------------------------------------------------------


@pytest.mark.parametrize(("zone", "got", "colour"), [
    ("R5", {"CM2": 400.0}, "yellow"), ("R5", {"CM2": 99.0}, "green"), ("R5", {"RM2": 900.0}, "green"),
    ("R5", {}, "green"), ("R5", None, "yellow"), ("RM1", {"R5": 900.0, "CE": 150.0}, "yellow"), ("R5", {"NEW": 400.0}, "yellow"),
])
def test_part_of_the_lot_in_a_zone_without_the_split(zone, got, colour):
    asked = []
    frame, found = _run(_row(zone), pieces=lambda lots: asked.extend(lots) or {t: got for t in lots})
    assert frame.iloc[0]["colour"] == colour and asked == ["1N1E01AB  -00100"]
    assert found.partly == (asked if colour == "yellow" and got and "NEW" not in got else [])
    assert found.unread == (asked if got is None or "NEW" in (got or ()) else [])


def test_only_a_lot_whose_own_zone_has_the_split_is_asked_for_its_pieces():
    asked = []
    _run(_row("CM2", tlid="A"), _row("R5", tlid="B"), _row("R5", colour="red", tlid="C"),
         pieces=lambda lots: asked.extend(lots) or {})
    assert asked == ["B"]


def test_the_pieces_are_read_off_the_zoning_maps(tmp_path):
    """Three lots over the R5 | CM2 line at x = 100: mostly R5, wholly R5, and one no map covers."""
    from flats.rules.loader import load_rules

    def lot(tlid, x0, x1, frac, jurisdiction="portland"):
        return {"TLID": tlid, "jurisdiction": jurisdiction, "zone": "R5", "zone_frac": frac, "split_zone": frac < 0.9,
                "wkb": shapely.to_wkb(shapely.box(x0, 0, x1, 50))}

    def read(name="s1_zoning_zoning_portland.parquet"):
        for old in tmp_path.glob("s1_*"):
            old.unlink()
        pd.DataFrame([
            {"zone_raw": z, "wkb": shapely.to_wkb(shapely.box(x0, -500, x1, 500))} for z, x0, x1 in (("R5", -500, 100), ("CM2", 100, 500))
        ]).to_parquet(tmp_path / name)
        return f.zone_pieces(tmp_path, lambda: load_rules(strict=False))(["A", "B", "C"])

    pd.DataFrame([lot("A ", 0, 110, 100 / 110), lot("B", 0, 90, 1.0), lot("C", 0, 101, 100 / 101), lot("D", 0, 200, 0.5)]).to_parquet(
        tmp_path / f.LOTS
    )
    assert read() == {"A": {"CM2": pytest.approx(500)}}  # B lies in one zone, C has 50 sq ft over, D was not asked
    assert read("s1_zoning_other.parquet") == {"A": None}
