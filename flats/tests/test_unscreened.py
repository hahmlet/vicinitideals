"""Lots the screen never measures, and what they read (Steph 2026-12-05).

"I believe lots outside the UGB should just be red with a flag for outside
UGB, period. ... Lake Oswego should just be red with a flag for the reason
the 6 small cities we should leave as yellow with a flag for why."
(flats/config/unscreened.yaml, flats/ingest/unscreened.py, rulings.yaml
2026-12-05-*.)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from flats.ingest import assign as az
from flats.ingest import normalize as nz
from flats.ingest.normalize import GATES
from flats.ingest.unscreened import PATH, load, parse
from flats.score import flags as fp

CONFIG = Path(__file__).resolve().parents[1] / "config"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
DESIGN = "pod80x25@2"


def _row(**lot) -> dict:
    lot = {"tlid": "1S1E01AA  100", "area_sqft": 5000.0, **lot}
    return az.synthetic_row(lot, DESIGN, lot["gate"])


def _flag(row: dict) -> dict:
    (f,) = json.loads(row["flags"])
    return f


# --- the three answers ------------------------------------------------------


def test_a_lot_outside_the_ugb_is_red_with_outside_ugb() -> None:
    row = _row(county="clackamas", jurisdiction="or/clackamas/_unincorporated", zone="EFU", gate="OUTSIDE_UGB", inside_ugb=False)
    assert (row["triage"], row["if_signed"], row["colour"]) == ("red", "red", "red")
    f = _flag(row)
    assert f["code"] == "OUTSIDE-UGB" and f["by"] == "OUTSIDE_UGB"
    assert "urban growth boundary" in f["source"] and "2026-12-05-outside-ugb-red" in f["source"]
    assert "ors.197a.420.txt#L84" in f["source"]
    # Coordinator call 12-05: county land in a small town's own growth area
    # is still red, worded as the county not being required (#L63).
    assert "county land in a small town's growth area" in f["source"]
    assert "do not require the county to allow fourplexes" in f["source"]
    assert "ors.197a.420.txt#L63" in f["source"]
    held = (DOCS / "or/clackamas/johnson-city/ors.197a.420.txt").read_text(encoding="utf-8").splitlines()
    assert "each county or city within a metropolitan service district" in held[62]
    (b,) = json.loads(row["binds"])
    assert b["check"] == "outside_ugb"
    assert row["reasons"] == "OUTSIDE_UGB"


def test_a_lake_oswego_lot_is_red_with_its_reason() -> None:
    row = _row(county="clackamas", jurisdiction="or/clackamas/lake-oswego", zone="R-7.5", gate="JURISDICTION_OFF", inside_ugb=True)
    assert (row["triage"], row["if_signed"], row["colour"]) == ("red", "red", "red")
    f = _flag(row)
    assert f["code"] == "LAKE-OSWEGO-SWITCHED-OFF" and f["key"] == "or/clackamas/lake-oswego"
    assert "Mountain Park" in f["source"] and "2026-12-05-lake-oswego-red" in f["source"]
    assert [b["check"] for b in json.loads(row["binds"])] == ["jurisdiction_off"]


def test_a_lake_oswego_pocket_is_red_too() -> None:
    row = _row(county="multnomah", jurisdiction="or/multnomah/portland", rules_layer="or/clackamas/lake-oswego", zone="R-7.5", gate="JURISDICTION_OFF", inside_ugb=True)
    assert row["colour"] == "red" and _flag(row)["code"] == "LAKE-OSWEGO-SWITCHED-OFF"


def test_a_banks_lot_stays_yellow_with_why() -> None:
    row = _row(county="washington", juris_city="BANKS", jurisdiction=None, zone=None, gate="JURISDICTION_NOT_ENCODED", inside_ugb=False)
    assert (row["triage"], row["if_signed"], row["colour"]) == ("unknown", "unknown", "yellow")
    f = _flag(row)
    assert f["code"] == "CITY-FOURPLEX-NOT-REQUIRED" and f["key"] == "juris_city:banks"
    assert "Banks" in f["source"] and "HUMAN_TODO 25D" in f["source"]
    assert row["binds"] == ""


@pytest.mark.parametrize(
    ("city", "code"),
    [
        ("NORTH PLAINS", "CITY-FOURPLEX-NOT-REQUIRED"),
        ("GASTON", "CITY-FOURPLEX-NOT-REQUIRED"),
        ("BARLOW", "CITY-FOURPLEX-NOT-REQUIRED"),
        ("SOMEWHERE NEW", "JURISDICTION-NOT-ENCODED"),
    ],
)
def test_every_unencoded_city_says_why(city: str, code: str) -> None:
    row = _row(county="washington", juris_city=city, jurisdiction=None, zone=None, gate="JURISDICTION_NOT_ENCODED")
    assert row["colour"] == "yellow" and _flag(row)["code"] == code


@pytest.mark.parametrize("layer", ["or/multnomah/maywood-park", "or/clackamas/rivergrove", "or/clackamas/johnson-city"])
def test_the_other_switched_off_cities_stay_yellow_with_their_reason(layer: str) -> None:
    row = _row(county="clackamas", jurisdiction=layer, zone=None, gate="JURISDICTION_OFF")
    f = _flag(row)
    assert row["colour"] == "yellow" and f["code"] == "JURISDICTION-OFF" and f["source"]


# --- the boundary beats city limits -------------------------------------------


def test_the_boundary_beats_city_limits_except_where_a_city_keeps_its_own() -> None:
    u = load()
    portland = {"juris_city": "PORTLAND", "gate": None, "inside_ugb": False}
    assert u.gate_of(portland) == "OUTSIDE_UGB" and u.ruled_red(portland)
    forest_grove = {"juris_city": "FOREST GROVE", "gate": "JURISDICTION_NOT_ENCODED", "inside_ugb": False}
    assert u.gate_of(forest_grove) == "OUTSIDE_UGB"
    lake_oswego = {"juris_city": "LAKE OSWEGO", "jurisdiction": "or/clackamas/lake-oswego", "gate": "JURISDICTION_OFF", "inside_ugb": False}
    assert u.gate_of(lake_oswego) == "OUTSIDE_UGB"
    for city in ("MOLALLA", "CANBY", "SANDY", "ESTACADA", "BARLOW", "NORTH PLAINS", "BANKS", "GASTON"):
        lot = {"juris_city": city, "gate": "NO_ZONE", "inside_ugb": False}
        assert u.gate_of(lot) == "NO_ZONE", city
    assert u.gate_of({"juris_city": "PORTLAND", "gate": None, "inside_ugb": None}) is None
    assert u.gate_of({"juris_city": "PORTLAND", "gate": None}) is None
    assert not u.ruled_red({"juris_city": "BANKS", "gate": "JURISDICTION_NOT_ENCODED", "inside_ugb": False})


def test_normalize_gates_the_boundary_first_where_it_governs() -> None:
    city = type("L", (), {"eligible": True, "kind": "city", "ingest": {}, "zones": {"R5": 1}})()
    off = type("L", (), {"eligible": False, "kind": "city", "ingest": {}, "zones": {"R5": 1}})()
    args = {"on": True, "zone_raw": "R5", "zone": "R5"}
    assert nz.gate_for(city, inside_ugb=False, ugb_governs=True, **args) == "OUTSIDE_UGB"
    assert nz.gate_for(off, inside_ugb=False, ugb_governs=True, **args) == "OUTSIDE_UGB"
    assert nz.gate_for(None, inside_ugb=False, ugb_governs=True, **args) == "OUTSIDE_UGB"
    assert nz.gate_for(None, inside_ugb=False, ugb_governs=False, **args) == "JURISDICTION_NOT_ENCODED"
    assert nz.gate_for(city, inside_ugb=False, ugb_governs=False, **args) is None
    assert nz.gate_for(city, inside_ugb=True, ugb_governs=True, **args) is None
    # Without a boundary read, only county land is called outside, as before.
    assert nz.gate_for(city, inside_ugb=False, **args) is None


def test_assign_sets_aside_a_measurement_the_ruling_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flats.ingest.maintained_street.asked", lambda _frame: set())  # no lot lines here to ask it of
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    measured_out, measured_in, banks = "1S1E01AA  100", "1S1E01AA  200", "2N4W01AA  300"
    bridge = tmp_path / "bridge"
    bridge.mkdir()
    rows = []
    for t in (measured_out, measured_in):
        r = {c: None for c in az.ROW_COLUMNS}
        r.update(TLID=t, jurisdiction="or/multnomah/portland", zone="R5", layer_id="or/multnomah/portland", design=DESIGN,
                 triage="green", if_signed="green", reasons="", if_signed_reasons="", head="", failing="", unchecked="",
                 fits=True, lot_sqft=5000.0, observed="{}", assumed_leaning="", unknown_leaning="", colour="green", flags="", binds="")
        rows.append(r)
    pd.DataFrame(rows).to_parquet(bridge / "lots.parquet", index=False)
    (bridge / "meta.json").write_text(json.dumps({"lots": 2}), encoding="utf-8")
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    base = {"county": "multnomah", "juris_city": "PORTLAND", "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 5000.0, "gate": None, "rules_layer": None}
    pd.DataFrame(
        [
            {**base, "tlid": measured_out, "inside_ugb": False},
            {**base, "tlid": measured_in, "inside_ugb": True},
            {**base, "county": "washington", "tlid": banks, "juris_city": "BANKS", "jurisdiction": None, "zone": None, "zone_raw": None, "gate": "JURISDICTION_NOT_ENCODED", "inside_ugb": False},
        ]
    ).to_parquet(normalized / "lots.parquet", index=False)
    meta = az.assign(normalized, bridge, tmp_path / "out")
    frame = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    by = {t: g.to_dict("records") for t, g in frame.groupby("TLID")}
    (out,) = by[measured_out]
    assert (out["colour"], out["reasons"]) == ("red", "OUTSIDE_UGB")
    assert json.loads(out["flags"])[0]["code"] == "OUTSIDE-UGB"
    (kept,) = by[measured_in]
    assert kept["colour"] == "green", "a lot inside the boundary keeps its measurement"
    (b,) = by[banks]
    assert b["colour"] == "yellow" and json.loads(b["flags"])[0]["code"] == "CITY-FOURPLEX-NOT-REQUIRED"
    a = meta["assign"]
    assert a["ruled_red_were_scanned"] == 1 and a["measured"] == 1
    assert a["by_reason"] == {"OUTSIDE_UGB": 1, "JURISDICTION_NOT_ENCODED": 1}


# --- the config itself, and the corpus check ------------------------------------


def test_the_config_refuses_a_red_answer_without_a_bind() -> None:
    raw = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    raw["outside_ugb"] = {**raw["outside_ugb"], "bind": None}
    with pytest.raises(ValueError, match="bind"):
        parse(raw)
    raw = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    raw["not_encoded"]["BANKS"] = {**raw["not_encoded"]["BANKS"], "words": ""}
    with pytest.raises(ValueError, match="words"):
        parse(raw)


def test_every_answer_names_a_registered_flag_a_ruling_that_exists_and_a_held_line() -> None:
    reg = fp.load_registry()
    rulings = {e["id"] for e in yaml.safe_load((CONFIG / "rulings.yaml").read_text(encoding="utf-8"))}
    gates = {"outside_ugb": "OUTSIDE_UGB", "switched_off": "JURISDICTION_OFF", "not_encoded": "JURISDICTION_NOT_ENCODED"}
    for where, plan in load().plans():
        t = reg[plan.flag]
        assert gates[where.split("/")[0]] in t.raised_from, where
        assert t.key == ("jurisdiction",) or list(t.key) == ["jurisdiction"], where
        assert plan.ruling is None or plan.ruling in rulings, where
        if plan.red:
            assert t.severity >= fp.colour_rules().yellow_at_severity
        if plan.cite:
            doc, line = plan.cite.split("#L")
            text = (DOCS / doc).read_text(encoding="utf-8").splitlines()
            assert text[int(line) - 1].strip(), f"{where}: {plan.cite} is a blank line"
    assert "Lands not within an urban growth boundary" in (DOCS / "or/clackamas/johnson-city/ors.197a.420.txt").read_text(encoding="utf-8").splitlines()[83]


def test_every_switched_off_layer_has_its_reason() -> None:
    """A layer off by ``eligible: false`` or by the pipeline's switch reads
    with a reason of its own, never the bare flag."""
    off = set()
    for path in sorted((CONFIG / "jurisdictions").glob("or/*/*.yaml")):
        head = path.read_text(encoding="utf-8")[:400]
        if re.search(r"^eligible: false\s*$", head, re.M):
            off.add(f"or/{path.parent.name}/{path.stem}")
    switches = yaml.safe_load((CONFIG / "pipeline.yaml").read_text(encoding="utf-8"))["jurisdictions"]
    off |= {k for k, v in switches.items() if v is False}
    assert off, "the corpus switches some layer off"
    assert sorted(off - set(load().switched_off)) == []


@pytest.mark.parametrize("gate", [*GATES, az.NOT_MEASURED])
def test_no_unscreened_lot_is_left_without_a_reason_flag(gate: str) -> None:
    """Every gate, in every place the config names and in one it does not,
    writes exactly one registered flag with a description -- and, where the
    ruling gives words, those words on the flag."""
    reg = fp.load_registry()
    u = load()
    places = [
        {"jurisdiction": "or/multnomah/portland", "juris_city": "PORTLAND"},
        {"jurisdiction": None, "juris_city": "SOMEWHERE NEW"},
        *({"jurisdiction": layer, "juris_city": "X"} for layer in u.switched_off),
        *({"jurisdiction": None, "juris_city": city} for city in u.not_encoded),
    ]
    for place in places:
        row = _row(county="clackamas", zone=None, gate=gate, **place)
        (f,) = json.loads(row["flags"])
        assert reg[f["code"]].description.strip(), (gate, place)
        assert f["by"] == gate
        plan = u.plan_for(place, gate)
        if plan is not None:
            assert f["source"] == plan.source and plan.words in f["source"]
            assert row["colour"] == plan.colour
