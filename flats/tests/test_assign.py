"""``flats.ingest.assign`` -- every lot answered, the screen's rows untouched.

The join has one job: a lot the bridge screened keeps its rows byte for byte;
a lot it did not screen gets ``unknown`` per design with the reason -- the
normalize gate when there is one, else ``NOT_MEASURED`` with quadfit's own
step for dropping it.
"""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

import pytest

from flats.ingest import maintained_street
from flats.ingest.assign import (
    NOT_MEASURED,
    POCKET_DISAGREES,
    POD_CANNOT_FIT,
    ROW_COLUMNS,
    assign,
    read_dropped,
    synthetic_row,
)
from flats.ingest.normalize import EXCLUDED_COLUMNS

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")

DESIGNS = ("pod56x36@2", "pod80x25@2")
MEASURED = "1S2E05DA -01900"
GATED = "1S2E05DA -02000"
DROPPED = "1S2E05DA -02100"
UNCLAIMED = "1S2E05DA -02200"
NARROW = "1S2E05DA -02300"  # 3,000 sqft, but no 20 ft circle fits in its outline
ZONED_OUT = "1S2E05DA -02400"  # big enough, dropped for a reason arithmetic does not settle
GHOST = "1N1E29DD -09999"  # measured by the bridge, absent from the lot table
CONDO = "1N1E29DD -90001"  # measured by the bridge; the lot table dropped it as a condominium unit


ASKED = maintained_street.asked


@pytest.fixture(autouse=True)
def _streets_kept_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lots here have no lot lines, and a Portland GREEN with none is held
    (flats.ingest.maintained_street): only that check's own test asks it."""
    monkeypatch.setattr(maintained_street, "asked", lambda _frame: set())


def _bridge_row(tlid: str, design: str, **over) -> dict:
    row = {c: None for c in ROW_COLUMNS}
    row.update(
        TLID=tlid,
        jurisdiction="portland",
        zone="R5",
        layer_id="or/multnomah/portland",
        tier="A",
        design=design,
        rule_verdict="draft",
        triage="unknown",
        if_signed="green",
        reasons="RULE_UNVERIFIED",
        if_signed_reasons="",
        head="",
        failing="",
        unchecked="",
        ask="none",
        fits=True,
        fit_slack_ft=12.5,
        stalls_charged=4,
        stalls_seated=5,
        lot_sqft=5000.0,
        observed=json.dumps({"abuts_alley": False}),
        assumed_leaning="",
        unknown_leaning="",
        angles=180,
        step_deg=1.0,
        colour="green",
        flags="",
        binds="",
    )
    row.update(over)
    return row


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    bridge = tmp_path / "bridge"
    bridge.mkdir()
    rows = [
        _bridge_row(MEASURED, DESIGNS[0]),
        _bridge_row(MEASURED, DESIGNS[1], if_signed="yellow", fits=False, fit_slack_ft=-3.0),
        _bridge_row(GHOST, DESIGNS[0], if_signed="red"),
        _bridge_row(GHOST, DESIGNS[1], if_signed="red"),
        _bridge_row(CONDO, DESIGNS[0], if_signed="red", lot_sqft=1200.0),
        _bridge_row(CONDO, DESIGNS[1], if_signed="red", lot_sqft=1200.0),
    ]
    pd.DataFrame(rows).to_parquet(bridge / "lots.parquet", index=False)
    (bridge / "meta.json").write_text(
        json.dumps({"lots": 3, "rows": 6, "step_deg": 1.0, "processes": 2, "seconds": 9.0, "s4": "/x/s4.parquet"}),
        encoding="utf-8",
    )

    normalized = tmp_path / "normalized"
    normalized.mkdir()
    lots = [
        {"county": "multnomah", "tlid": MEASURED, "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 5000.0, "gate": None},
        {"county": "multnomah", "tlid": GATED, "jurisdiction": "or/multnomah/portland", "zone": None, "zone_raw": "QQ9", "area_sqft": 4000.0, "gate": "ZONE_NOT_ENCODED"},
        {"county": "multnomah", "tlid": DROPPED, "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 800.0, "gate": None},
        {"county": "multnomah", "tlid": UNCLAIMED, "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 6000.0, "gate": None},
        {"county": "multnomah", "tlid": NARROW, "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 3000.0, "gate": None},
        {"county": "multnomah", "tlid": ZONED_OUT, "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 5000.0, "gate": None},
        # The same TLID in the other county: allowed as long as the bridge did not measure it.
        {"county": "clackamas", "tlid": UNCLAIMED, "jurisdiction": "or/clackamas", "zone": "R-10", "zone_raw": "R-10", "area_sqft": 9000.0, "gate": None},
    ]
    pd.DataFrame(lots).to_parquet(normalized / "lots.parquet", index=False)
    with gzip.open(normalized / "excluded.csv.gz", "wt", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(EXCLUDED_COLUMNS))
        w.writeheader()
        w.writerow({"county": "multnomah", "tlid": CONDO, "step": "condo_excluded", "reason": "CONDO_AIR_PARCEL", "area_sqft": "1200.0", "prop_code": "102"})
        w.writerow({"county": "multnomah", "tlid": "1N1E29DD -STR", "step": "not_a_taxlot", "reason": "", "area_sqft": "", "prop_code": ""})
    (normalized / "summary.json").write_text(
        json.dumps({"snapshot": "2026-09-18", "new_zones": {"or/multnomah/portland": {"QQ9": 1}}, "funnel": [{"step": "features", "count": 5}]}),
        encoding="utf-8",
    )

    quadfit = tmp_path / "quadfit"
    quadfit.mkdir()
    (quadfit / "s3_dropped.csv").write_text(f"TLID,step\n{DROPPED},sliver_area\n{NARROW},too_narrow_20ft\n{ZONED_OUT},zone_not_in_rules\n", encoding="utf-8")
    return {"bridge": bridge, "normalized": normalized, "quadfit": quadfit, "out": tmp_path / "assign"}


def test_measured_rows_pass_through_and_every_other_lot_gets_a_reason(world: dict[str, Path]) -> None:
    meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])

    frame = pd.read_parquet(world["out"] / "lots.parquet")
    assert list(frame.columns) == list(ROW_COLUMNS)
    before = pd.read_parquet(world["bridge"] / "lots.parquet")
    kept = frame[frame["TLID"].isin([MEASURED, GHOST])].reset_index(drop=True)
    pd.testing.assert_frame_equal(kept, before[before["TLID"] != CONDO][list(ROW_COLUMNS)].reset_index(drop=True), check_dtype=False)
    # The condominium unit quadfit measured is not land by the lot table's reading: gone, and counted.
    assert CONDO not in set(frame["TLID"])

    def rows_for(tlid: str) -> list[dict]:
        return frame[frame["TLID"] == tlid].sort_values("design").to_dict("records")

    gated = rows_for(GATED)
    assert [r["design"] for r in gated] == list(DESIGNS)
    assert {(r["triage"], r["if_signed"], r["reasons"], r["if_signed_reasons"]) for r in gated} == {
        ("unknown", "unknown", "ZONE_NOT_ENCODED", "ZONE_NOT_ENCODED")
    }
    assert pd.isna(gated[0]["zone"]) and gated[0]["jurisdiction"] == "or/multnomah/portland"
    assert gated[0]["fits"] is False and pd.isna(gated[0]["fit_slack_ft"]) and gated[0]["observed"] == "{}"

    dropped = rows_for(DROPPED)
    assert {r["reasons"] for r in dropped} == {f"{POD_CANNOT_FIT},quadfit:sliver_area"}
    assert {(r["triage"], r["if_signed"], r["colour"]) for r in dropped} == {("red", "red", "red")}
    assert {b["check"] for r in dropped for b in json.loads(r["binds"])} == {"pod_footprint_area"}
    narrow = rows_for(NARROW)
    assert {r["reasons"] for r in narrow} == {f"{POD_CANNOT_FIT},quadfit:too_narrow_20ft"}
    assert {b["check"] for r in narrow for b in json.loads(r["binds"])} == {"pod_width"}
    zoned_out = rows_for(ZONED_OUT)
    assert {r["reasons"] for r in zoned_out} == {f"{NOT_MEASURED},quadfit:zone_not_in_rules"}
    assert {(r["triage"], r["colour"]) for r in zoned_out} == {("unknown", "yellow")}
    unclaimed = rows_for(UNCLAIMED)
    assert len(unclaimed) == 4, "two counties' lots share the TLID; each gets its rows"
    assert {r["reasons"] for r in unclaimed} == {f"{NOT_MEASURED},quadfit:unknown"}

    assert meta["caller"] == "flats.ingest.assign"
    assert meta["snapshot_date"] == "2026-09-18"
    assert meta["normalized"] == str(world["normalized"].resolve())
    assert meta["quadfit_dir"] == str(world["quadfit"].resolve())
    assert meta["new_zones"] == {"or/multnomah/portland": {"QQ9": 1}}
    assert meta["s4"] == "/x/s4.parquet", "the bridge's meta rides along"
    assert (meta["lots"], meta["rows"]) == (7, 4 + 2 * 6)
    a = meta["assign"]
    assert a["measured"] == 2 and a["unmeasured"] == 6
    assert a["by_reason"] == {NOT_MEASURED: 3, "ZONE_NOT_ENCODED": 1, POD_CANNOT_FIT: 2}
    assert a["not_measured_by_step"] == {"zone_not_in_rules": 1, "unknown": 2}
    assert a["pod_cannot_fit_by_proof"] == {"pod_footprint_area": 1, "pod_width": 1}
    assert a["measured_not_in_lots"] == 1 and a["measured_not_in_lots_examples"] == [GHOST]
    assert a["measured_but_excluded"] == {"CONDO_AIR_PARCEL": 1}
    assert a["tlids_shared_across_counties"] == 1
    written = json.loads((world["out"] / "meta.json").read_text(encoding="utf-8"))
    assert written["assign"]["by_reason"] == a["by_reason"]
    summary = (world["out"] / "summary.md").read_text(encoding="utf-8")
    assert "ZONE_NOT_ENCODED: 1" in summary and "QQ9 (1)" in summary and "pod_footprint_area 1" in summary
    assert "not land by the snapshot's reading (dropped): 1 -- CONDO_AIR_PARCEL 1" in summary
    assert "kept from quadfit's record): 1" in summary


def test_without_the_ledger_a_measured_lot_the_table_lacks_is_kept(world: dict[str, Path]) -> None:
    (world["normalized"] / "excluded.csv.gz").unlink()
    meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])
    a = meta["assign"]
    assert a["measured"] == 3 and a["measured_but_excluded"] == {}
    assert a["measured_not_in_lots"] == 2 and a["measured_not_in_lots_examples"] == sorted([GHOST, CONDO])
    assert CONDO in set(pd.read_parquet(world["out"] / "lots.parquet")["TLID"])


def test_a_green_on_a_street_nobody_keeps_up_goes_out_yellow(world: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """171 of them were GREEN until 2026-12-30 (FOLLOWUPS 608); with no lot lines to ask, none is GREEN."""
    from flats.geom import street_upkeep
    from flats.tests.test_maintained_street import BARE, KEPT, SOUTH, _map, _quadfit

    monkeypatch.setattr(maintained_street, "asked", ASKED)
    for street, colour, reason in ((KEPT, "green", None), (BARE, "yellow", "STREET_NOT_MAINTAINED"), (None, "yellow", "STREET_UPKEEP_UNREAD")):
        monkeypatch.setattr(street_upkeep, "load", lambda street=street: _map(street or KEPT))
        _quadfit(world["quadfit"], SOUTH if street else None, MEASURED)
        meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])
        frame = pd.read_parquet(world["out"] / "lots.parquet")
        row = frame[(frame["TLID"] == MEASURED) & (frame["design"] == DESIGNS[0])].iloc[0]
        assert row["colour"] == colour and (reason is None or reason in row["reasons"])
        held = meta["assign"]["street_upkeep_lots"]
        assert MEASURED in held[reason] if reason else not any(MEASURED in v for v in held.values())


def test_without_quadfit_dir_every_unmeasured_lot_is_unclaimed(world: dict[str, Path]) -> None:
    meta = assign(world["normalized"], world["bridge"], world["out"])
    assert meta["quadfit_dir"] is None
    assert meta["assign"]["not_measured_by_step"] == {"unknown": 4}
    # The small lot is proven by its area alone; the narrow one needs the ledger's step.
    assert meta["assign"]["by_reason"][POD_CANNOT_FIT] == 1


def test_a_measured_tlid_in_two_counties_refuses(world: dict[str, Path]) -> None:
    lots = pd.read_parquet(world["normalized"] / "lots.parquet")
    twin = lots[lots["tlid"] == MEASURED].assign(county="clackamas", jurisdiction="or/clackamas")
    pd.concat([lots, twin]).to_parquet(world["normalized"] / "lots.parquet", index=False)
    with pytest.raises(SystemExit, match="names lots in two counties"):
        assign(world["normalized"], world["bridge"], world["out"])


def test_synthetic_row_shape_and_dropped_reader(tmp_path: Path) -> None:
    row = synthetic_row({"tlid": "T", "jurisdiction": "or/x", "zone": None, "area_sqft": 1.0}, "d", "NO_ZONE")
    assert set(row) == set(ROW_COLUMNS)
    assert row["reasons"] == "NO_ZONE" and row["layer_id"] == "or/x" and row["stalls_seated"] is None
    assert read_dropped(None) == {} and read_dropped(tmp_path / "missing.csv") == {}
    csv = tmp_path / "s3_dropped.csv"
    csv.write_text("TLID,step\n1N1E01AA -00100 ,too_narrow_20ft\n", encoding="utf-8")
    assert read_dropped(csv) == {"1N1E01AA -00100": "too_narrow_20ft"}


def test_the_quadfit_narrow_test_is_the_constant_the_proof_uses() -> None:
    """The width proof is only as good as s3's test: a lot whose outline
    shrunk by 10 ft all round is empty holds no 20 ft circle."""
    import importlib.util

    from flats.ingest.assign import QUADFIT_NARROW_TEST_FT

    path = Path(__file__).resolve().parents[2] / "Lot Analysis" / "quadfit" / "s3_filter.py"
    text = path.read_text(encoding="utf-8")
    assert "NARROW_TEST_BUFFER_FT = -10.0" in text
    assert QUADFIT_NARROW_TEST_FT == 2 * 10.0
    assert importlib.util.find_spec("flats") is not None


def test_a_proof_never_overreaches() -> None:
    from flats.designs.model import load_catalog
    from flats.ingest.assign import pod_proof

    catalog = load_catalog()
    small = {"area_sqft": 1900.0}
    # Under the footprint of every design the catalog holds.
    for d in catalog:
        assert pod_proof({"area_sqft": 0.5 * d.footprint.area_sqft}, None, d.key, catalog).check == "pod_footprint_area"
        # The footprint itself, or a hair under it, is not proven: the outline may differ by rounding.
        assert pod_proof({"area_sqft": d.footprint.area_sqft}, "zone_not_in_rules", d.key, catalog) is None
        assert pod_proof({"area_sqft": 0.99 * d.footprint.area_sqft}, None, d.key, catalog) is None
        # Narrow needs the step; a big lot dropped for another step is unproven.
        assert pod_proof({"area_sqft": 9000.0}, "too_narrow_20ft", d.key, catalog).check == "pod_width"
        assert pod_proof({"area_sqft": 9000.0}, "sliver_area", d.key, catalog) is None
        assert pod_proof({"area_sqft": None}, "unknown", d.key, catalog) is None
    assert pod_proof(small, None, "no-such-design@1", catalog) is None


def test_an_occupancy_build_is_read_and_recorded(world: dict[str, Path]) -> None:
    """FOLLOWUPS 64 round 5: the footprints tell the roll's public-owner tier
    whether public land is built; the run records which build it read."""
    occ = world["out"].parent / "occupancy.csv.gz"
    with gzip.open(occ, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["county", "tlid", "footprint_sqft"])
        w.writerow(["multnomah", MEASURED, "1200.0"])
    meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"], occupancy=occ)
    assert meta["occupancy"] == str(occ)
    assert MEASURED in set(pd.read_parquet(world["out"] / "lots.parquet")["TLID"])
    meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])
    assert meta["occupancy"] is None


def test_a_pocket_lot_measured_under_another_zone_than_the_lot_table_is_set_aside(tmp_path: Path) -> None:
    """quadfit's s3 reads a map pocket off the other layer's map for itself
    (``map_pocket_rewrites``); normalize reads it again. Where the two part, the
    measurement answers for a zone the lot may not carry: its rows are set
    aside and the lot reads as unmeasured, never as the screen's colour
    (pockets-measure, 2026-11-30)."""
    bridge = tmp_path / "bridge"
    bridge.mkdir()
    wash = "or/washington/_unincorporated"
    rows = [
        # agrees: measured under the layer and zone normalize reads
        *(_bridge_row("AGREE", d, jurisdiction="washington_unincorporated", zone="TO:R18-24", layer_id=wash) for d in DESIGNS),
        # quadfit read TO:R18-24, normalize TO:R24-40
        *(_bridge_row("ZONE", d, jurisdiction="washington_unincorporated", zone="TO:R18-24", layer_id=wash) for d in DESIGNS),
        # normalize read no district at all (left a pocket)
        *(_bridge_row("POCKET", d, jurisdiction="washington_unincorporated", zone="TO:R18-24", layer_id=wash) for d in DESIGNS),
        # not a pocket: never compared
        *(_bridge_row("HOUSE", d) for d in DESIGNS),
    ]
    pd.DataFrame(rows).to_parquet(bridge / "lots.parquet", index=False)
    (bridge / "meta.json").write_text(json.dumps({"lots": 4}), encoding="utf-8")
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    beav = "or/washington/beaverton"
    pd.DataFrame([
        {"county": "washington", "tlid": "AGREE", "jurisdiction": beav, "zone": "TO:R18-24", "zone_raw": "WAcnty", "area_sqft": 9000.0, "gate": None, "rules_layer": wash},
        {"county": "washington", "tlid": "ZONE", "jurisdiction": beav, "zone": "TO:R24-40", "zone_raw": "WAcnty", "area_sqft": 9000.0, "gate": None, "rules_layer": wash},
        {"county": "washington", "tlid": "POCKET", "jurisdiction": beav, "zone": None, "zone_raw": "WAcnty", "area_sqft": 9000.0, "gate": "ZONE_POCKET", "rules_layer": None},
        {"county": "multnomah", "tlid": "HOUSE", "jurisdiction": "or/multnomah/portland", "zone": "R5", "zone_raw": "R5", "area_sqft": 5000.0, "gate": None, "rules_layer": None},
    ]).to_parquet(normalized / "lots.parquet", index=False)
    meta = assign(normalized, bridge, tmp_path / "out")
    frame = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    got = {t: {(r["reasons"], r["if_signed"]) for r in frame[frame["TLID"] == t].to_dict("records")} for t in set(frame["TLID"])}
    assert got["AGREE"] == {("RULE_UNVERIFIED", "green")}
    assert got["HOUSE"] == {("RULE_UNVERIFIED", "green")}
    assert got["ZONE"] == {(f"{NOT_MEASURED},quadfit:{POCKET_DISAGREES}", "unknown")}
    assert got["POCKET"] == {("ZONE_POCKET", "unknown")}
    assert frame[frame["TLID"] == "ZONE"]["layer_id"].unique().tolist() == [wash]
    assert meta["assign"]["pocket_zone_disagrees"] == 2
    assert meta["assign"]["measured"] == 2


def test_a_green_the_newest_lot_map_cut_is_held_on_the_way_out(world, tmp_path):
    """FOLLOWUPS 332: with the newest map's reading a cut GREEN leaves
    YELLOW; without one the summary says nobody looked."""
    reading = tmp_path / "lot_map"
    reading.mkdir()
    pd.DataFrame([{"county": "multnomah", "TLID": MEASURED, "kind": "cut", "said": "900 sq ft gone"}]).to_parquet(
        reading / "lot_map.parquet"
    )
    (reading / "lot_map.json").write_text(json.dumps({"map_date": "2026-11-14"}), encoding="utf-8")
    meta = assign(world["normalized"], world["bridge"], world["out"], lot_map=reading)
    rows = pd.read_parquet(world["out"] / "lots.parquet")
    assert set(rows[rows["TLID"] == MEASURED]["colour"]) == {"yellow"}
    assert meta["assign"]["lot_map_held"] == {"cut": 1} and meta["assign"]["lot_map_held_lots"] == [MEASURED]
    assert "(2026-11-14): cut 1" in (world["out"] / "summary.md").read_text(encoding="utf-8")
    assign(world["normalized"], world["bridge"], world["out"])
    assert "NOT checked against a newer county lot map" in (world["out"] / "summary.md").read_text(encoding="utf-8")


def test_a_green_that_needs_new_lots_is_asked_their_street_line(world):
    """FOLLOWUPS 615: works only as townhouses, in a business zone. Along the street it stays
    GREEN, end on to it it is held, and with no lot table to measure from it is held too."""
    path = world["bridge"] / "lots.parquet"
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 120, "S"], [100, 120, 0, 120, "S"], [0, 120, 0, 0, "S"]]
    pd.DataFrame([{"TLID": MEASURED, "edges_json": json.dumps(edges), "street_kind_json": None}]).to_parquet(
        world["quadfit"] / "s4_lots.parquet"
    )
    forms = {"works_as": "townhomes", "kept": "townhomes", "apartment": {"colour": "yellow"}, "townhomes": {"colour": "green"}}
    along, end_on = [[10, 10], [90, 10], [90, 35], [10, 35]], [[65, 10], [90, 10], [90, 90], [65, 90]]
    for ring, quadfit, reason in (
        (along, world["quadfit"], None), (end_on, world["quadfit"], "NEW_LOT_NO_STREET_LINE"), (along, None, "NEW_LOT_STREET_LINE_UNREAD"),
    ):
        rows = pd.read_parquet(path)
        rows["zone"], rows["layer_id"] = "CM2", "or/multnomah/portland"
        ours = rows["TLID"] == MEASURED
        rows["forms"], rows["drawing"] = None, None
        rows.loc[ours, "forms"] = json.dumps(forms)
        rows.loc[ours, "drawing"] = json.dumps({"fits": True, "building": ring})
        rows.to_parquet(path)
        meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=quadfit)
        out = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
        said = (world["out"] / "summary.md").read_text(encoding="utf-8")
        if reason is None:
            # It passes, and is YELLOW only for having no fast split into for-sale lots (FOLLOWUPS 614).
            assert all("FAST_SPLIT_UNAVAILABLE" in r for r in out["reasons"]) and "green" not in set(out["colour"])
            assert meta["assign"]["fast_split_held"]["by_zone"] == {"or/multnomah/portland/CM2": 2}
            assert meta["assign"]["new_lot_lines"]["passed"] == [MEASURED] and "FAST_SPLIT_UNAVAILABLE (held YELLOW" in said
            assert "NEW_LOT" not in said
        else:
            assert "green" not in set(out["colour"]) and meta["assign"]["new_lot_lines"][reason] == [MEASURED]
            assert reason in said


def test_a_green_that_needs_ground_the_county_does_not_record_is_held(world, monkeypatch, tmp_path):
    """FOLLOWUPS 542: drawn 100 by 50 ft, recorded 75 by 50, and the plan in the doubtful 25 ft.
    On shop ground too (FOLLOWUPS 543) it says both: clearing one hold does not clear the lot."""
    import shapely
    from flats.ingest import recorded_area, retail_land

    path = world["normalized"] / "lots.parquet"
    lots = pd.read_parquet(path)
    lots["wkb"] = [shapely.to_wkb(shapely.box(0, 0, 100, 50))] * len(lots)
    lots.to_parquet(path)
    rows = pd.read_parquet(world["bridge"] / "lots.parquet")
    rows["drawing"] = json.dumps({
        "building": [[5, 5], [30, 5], [30, 45], [5, 45], [5, 5]], "envelope": [[[5, 5], [95, 5], [95, 45], [5, 45], [5, 5]]],
    })
    rows.to_parquet(world["bridge"] / "lots.parquet")
    monkeypatch.setattr(recorded_area, "records", lambda: {MEASURED: 3750.0})
    west = recorded_area.Reading("map_error", "the deed says 75 ft", (("W", 25.0),))
    monkeypatch.setattr(recorded_area, "load", lambda: {MEASURED: west})
    meta = assign(world["normalized"], world["bridge"], world["out"])
    assert meta["assign"]["recorded_area_held_lots"] == [MEASURED]
    assert "PLAN_NEEDS_UNPROVEN_GROUND" in (world["out"] / "summary.md").read_text(encoding="utf-8")
    out = pd.read_parquet(world["out"] / "lots.parquet")
    assert "green" not in set(out[out["TLID"] == MEASURED]["colour"])

    ground = {"source": "osm:way/1", "name": "Hill Shops", "wkb": shapely.to_wkb(shapely.box(0, 0, 100, 50))}
    pd.DataFrame([ground]).to_parquet(tmp_path / retail_land.LAYER)
    meta = assign(world["normalized"], world["bridge"], world["out"], retail_land=tmp_path)
    assert MEASURED in meta["assign"]["retail_held_lots"] and meta["assign"]["recorded_area_held_lots"] == [MEASURED]
    ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    green = ours[ours["reasons"].str.contains("PLAN_NEEDS_UNPROVEN_GROUND")]
    assert len(green) and all("RETAIL_LAND" in r for r in green["reasons"]) and set(green["colour"]) == {"yellow"}


def test_a_red_on_a_roof_rule_alone_goes_out_red_with_the_state_waiver_flag(world):
    """FOLLOWUPS 557: read after every step that colours a lot, so the flag never moves
    one. Under the law the run applied: from the day the state's law ends, no flag."""
    roof = {"check": "roof_pitch", "observed": 0.0, "threshold": 4.0, "shortfall": 4.0}
    rows = pd.read_parquet(world["bridge"] / "lots.parquet").astype({"binds": object, "colour": object})
    ours = rows["TLID"] == MEASURED
    rows.loc[ours, "colour"], rows.loc[ours, "binds"] = "red", json.dumps([roof])
    rows.to_parquet(world["bridge"] / "lots.parquet", index=False)
    meta = assign(world["normalized"], world["bridge"], world["out"])
    assert meta["assign"]["state_waiver"] == {"lots": {"STATE_WAIVER_ROOF": [MEASURED]}, "by_city": {"or/multnomah/portland": 1}}
    out = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert set(out["colour"]) == {"red"} and all('"STATE-WAIVER"' in f for f in out["flags"])
    assert "still RED): STATE_WAIVER_ROOF 1" in (world["out"] / "summary.md").read_text(encoding="utf-8")

    bridge = json.loads((world["bridge"] / "meta.json").read_text(encoding="utf-8"))
    (world["bridge"] / "meta.json").write_text(json.dumps({**bridge, "law_on": "2032-01-02"}), encoding="utf-8")
    assert assign(world["normalized"], world["bridge"], world["out"])["assign"]["state_waiver"]["lots"] == {}


def test_a_cemetery_is_red_and_graves_on_part_of_a_lot_hold_it(world, tmp_path):
    """FOLLOWUPS 347: read against the lot table on every run, so a GREEN the
    screen gave a graveyard goes out RED, and one with graves on a part of it
    goes out YELLOW. Without a layer nothing goes out."""
    shapely = pytest.importorskip("shapely")
    from flats.ingest import cemetery

    lots = pd.read_parquet(world["normalized"] / "lots.parquet")
    lots["wkb"] = [shapely.to_wkb(shapely.box(200 * i, 0, 200 * i + 100, 100)) for i in range(len(lots))]
    lots.to_parquet(world["normalized"] / "lots.parquet", index=False)

    def layer(name: str, east: float) -> Path:
        out = tmp_path / name
        out.mkdir()
        ground = {**dict.fromkeys(cemetery.COLUMNS), "kind": "outline", "source": "osm:way/1", "name": "Old Hill"}
        pd.DataFrame([{**ground, "wkb": shapely.to_wkb(shapely.box(-50, 0, east, 100))}]).to_parquet(out / cemetery.LAYER)
        return out

    meta = assign(world["normalized"], world["bridge"], world["out"], cemeteries=layer("whole", 100))
    rows = pd.read_parquet(world["out"] / "lots.parquet")
    ours = rows[rows["TLID"] == MEASURED]
    assert set(ours["colour"]) == {"red"} and len(ours) == len(DESIGNS)
    assert all("INSTITUTIONAL_USE" in r for r in ours["reasons"])
    assert all("a cemetery or graveyard" in b and "Old Hill" in b for b in ours["binds"])
    assert meta["assign"]["institutional_by_category"] == {"cemetery": 1}

    meta = assign(world["normalized"], world["bridge"], world["out"], cemeteries=layer("part", 20))
    rows = pd.read_parquet(world["out"] / "lots.parquet")
    ours = rows[rows["TLID"] == MEASURED]
    assert set(ours["colour"]) == {"yellow"} and all("CEMETERY_ON_LOT" in r for r in ours["reasons"])
    assert meta["assign"]["cemetery_held_lots"] == [MEASURED]

    with pytest.raises(SystemExit, match="no lot was checked for a cemetery"):
        assign(world["normalized"], world["bridge"], world["out"], cemeteries=tmp_path / "none")


def test_a_green_on_a_shops_ground_goes_out_yellow(world, tmp_path):
    """FOLLOWUPS 543: a GREEN stood on a working shopping centre's car park. Read
    against the lot table on every run; without a layer nothing goes out."""
    shapely = pytest.importorskip("shapely")
    from flats.ingest import retail_land

    lots = pd.read_parquet(world["normalized"] / "lots.parquet")
    lots["wkb"] = [shapely.to_wkb(shapely.box(200 * i, 0, 200 * i + 100, 100)) for i in range(len(lots))]
    lots.to_parquet(world["normalized"] / "lots.parquet", index=False)
    before = assign(world["normalized"], world["bridge"], world["out"])
    assert before["assign"]["retail_held_lots"] == []

    layer = tmp_path / "shops"
    layer.mkdir()
    ground = {"source": "osm:way/1", "name": "Hill Shops", "wkb": shapely.to_wkb(shapely.box(-50, 0, 100, 100))}
    pd.DataFrame([ground]).to_parquet(layer / retail_land.LAYER)
    meta = assign(world["normalized"], world["bridge"], world["out"], retail_land=layer)
    ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert set(ours["colour"]) == {"yellow"} and all("RETAIL_LAND" in r for r in ours["reasons"])
    assert meta["assign"]["retail_held_lots"] == [MEASURED]
    assert "RETAIL_LAND (held YELLOW" in (world["out"] / "summary.md").read_text(encoding="utf-8")

    # A car business off all shop ground (Steph 2026-12-27).
    marks = tmp_path / "marks"
    marks.mkdir()
    at = {"source": "osm:node/1", "name": "Hill Tires", "tags": "shop=tyres"}
    pd.DataFrame([{**at, "wkb": shapely.to_wkb(shapely.box(0, 0, 100, 100).centroid)}]).to_parquet(marks / retail_land.MARKS)
    meta = assign(world["normalized"], world["bridge"], world["out"], shop_marks_dir=marks)
    ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert "yellow" in set(ours["colour"]) and "green" not in set(ours["colour"])
    assert meta["assign"]["shop_lots"][retail_land.CLEANUP] == [MEASURED] and meta["assign"]["retail_held_lots"] == []
    assert "GROUND_CLEANUP (held YELLOW" in (world["out"] / "summary.md").read_text(encoding="utf-8")

    # A cafe worth less than its building is held; below apartments (the lot table's own
    # county class) it is a note.
    pd.DataFrame([{**at, "tags": "amenity=cafe", "wkb": shapely.to_wkb(shapely.Point(50, 50))}]).to_parquet(marks / retail_land.MARKS)
    for county_class, colour, reason in (("201", "yellow", retail_land.SHOP_VALUE), ("701", "green", retail_land.SHOP_HOMES)):
        pd.DataFrame(
            lots.to_dict("list") | {"LANDVAL": [1e5] * len(lots), "BLDGVAL": [9e5] * len(lots), "BLDGSQFT": [4e3] * len(lots), "STATECLASS": [county_class] * len(lots)}
        ).to_parquet(world["normalized"] / "lots.parquet", index=False)
        meta = assign(world["normalized"], world["bridge"], world["out"], shop_marks_dir=marks)
        assert meta["assign"]["shop_lots"][reason] == [MEASURED]
        assert colour in set(pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")["colour"])

    with pytest.raises(SystemExit, match="no lot was checked for a shop's ground"):
        assign(world["normalized"], world["bridge"], world["out"], retail_land=tmp_path / "none")


def test_a_green_the_county_or_the_state_lists_for_cars_goes_out_yellow(world, tmp_path):
    """FOLLOWUPS 621: a former car lot stood GREEN because only its shop had been looked at.
    The address comes off the lot table; without the lists nothing goes out."""
    shapely = pytest.importorskip("shapely")
    from flats.ingest import car_trade, retail_land

    lots = pd.read_parquet(world["normalized"] / "lots.parquet")
    lots["wkb"] = [shapely.to_wkb(shapely.box(0, 0, 100, 100))] * len(lots)
    ours = lots["tlid"].astype(str).str.rstrip() == MEASURED
    lots["site_address"], lots["site_zip"] = None, "97202"
    lots.loc[ours, "site_address"] = "100 SE HILL ST"
    lots.to_parquet(world["normalized"] / "lots.parquet", index=False)
    assert assign(world["normalized"], world["bridge"], world["out"])["assign"]["car_trade_held_lots"] == []

    lists = tmp_path / "cars"
    lists.mkdir()
    pd.DataFrame([], columns=list(car_trade.CODE_COLUMNS)).to_parquet(lists / car_trade.CODES)
    tank = {"facility": "7", "address": "100 SE HILL ST", "city": "PORTLAND", "zip": "97202", "tanks": 1, "home": False, "x": None, "y": None}
    pd.DataFrame([tank]).to_parquet(lists / car_trade.TANKS)
    meta = assign(world["normalized"], world["bridge"], world["out"], car_trade=lists)
    rows = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert meta["assign"]["car_trade_held_lots"] == [MEASURED]
    assert "green" not in set(rows["colour"]) and any(retail_land.CLEANUP in r for r in rows["reasons"])
    assert "a car trade or fuel tank" in (world["out"] / "summary.md").read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="no lot was checked for a car trade"):
        assign(world["normalized"], world["bridge"], world["out"], car_trade=tmp_path / "none")


def test_a_lot_on_a_blocked_alley_goes_out_red(world, monkeypatch):
    """FOLLOWUPS 545: Steph, 2026-12-27, "Red"."""
    from flats.ingest import blocked_alley

    listed = {"lots": {MEASURED: "trees fill it"}, "notes": {}}
    monkeypatch.setattr(blocked_alley, "load", lambda part="lots": listed[part])
    meta = assign(world["normalized"], world["bridge"], world["out"])
    ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert set(ours["colour"]) == {"red"} and all("ALLEY_BLOCKED" in r for r in ours["reasons"])
    assert meta["assign"]["blocked_alley_lots"] == [MEASURED]
    assert "ALLEY_BLOCKED (RED" in (world["out"] / "summary.md").read_text(encoding="utf-8")
    # One whose alley is only grass keeps its colour, and says so.
    listed.update(lots={}, notes={MEASURED: "open, but not paved: mown grass"})
    meta = assign(world["normalized"], world["bridge"], world["out"])
    ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
    assert "red" not in set(ours["colour"]) and all(blocked_alley.FLAG in f for f in ours["flags"])
    assert meta["assign"]["alley_noted_lots"] == [MEASURED] and not meta["assign"]["blocked_alley_lots"]


def test_a_lot_made_by_a_middle_housing_division_goes_out_red(world, monkeypatch):
    """FOLLOWUPS 670: such a lot holds one home; an unproven one is held YELLOW."""
    from flats.ingest import middle_parcels as mp

    for status, colour, reason, key in (
        (mp.ONE_HOME, "red", mp.RED_REASON, "one_home_parcel_lots"), (mp.UNCLEAR, "yellow", mp.UNREAD, "middle_parcel_held_lots"),
    ):
        monkeypatch.setattr(mp, "load", lambda status=status: (mp.Parcel(MEASURED, status, "PN2026-002", "2026-01-29"),))
        meta = assign(world["normalized"], world["bridge"], world["out"])
        ours = pd.read_parquet(world["out"] / "lots.parquet").query("TLID == @MEASURED")
        assert colour in set(ours["colour"]) and "green" not in set(ours["colour"]) and any(reason in r for r in ours["reasons"])
        assert meta["assign"][key] == [MEASURED] and f"{reason} (" in (world["out"] / "summary.md").read_text(encoding="utf-8")


def test_a_street_end_green_cannot_go_out_with_its_windows_unasked(world: dict[str, Path]) -> None:
    """FOLLOWUPS 187: the window check alone holds a side-door plan short of glass."""
    end = {"building": [[0, 0], [25, 0], [25, 80], [0, 80], [0, 0]],
           "end_door": {"wall": [[0, 0], [25, 0]], "looks": [0, -1], "others_look": [1, 0]}}
    path = world["bridge"] / "lots.parquet"
    rows = pd.read_parquet(path).astype({"drawing": object})
    rows.at[0, "drawing"] = json.dumps(end)
    rows.to_parquet(path, index=False)
    with pytest.raises(ValueError, match=r"home 1's door on the street end \(" + MEASURED):
        assign(world["normalized"], world["bridge"], world["out"])
    # With the lot table it is asked, and held where the street lines are not known.
    pd.DataFrame([{"TLID": MEASURED, "edges_json": None, "street_kind_json": None}]).astype("string").to_parquet(
        world["quadfit"] / "s4_lots.parquet")
    meta = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])
    assert meta["assign"]["windows"]["held"] == [MEASURED]
