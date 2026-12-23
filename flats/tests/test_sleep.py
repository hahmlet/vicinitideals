"""Sleeping reds and big built lots on hold: the lots a scan list leaves out (FOLLOWUPS 293).

Steph 2026-12-18: a RED lot the fit misses by more than 10 ft sleeps until a
change reaches its place or zone; a lot of an acre or more with a ``larger``
current use, not church land, is on hold until a multi-building plan exists;
the quarterly sweep screens both. None of it may make a GREEN.
"""

from __future__ import annotations

import csv
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from flats.ingest import reach, sleep
from flats.ingest.reach import Reach
from flats.ingest.splice import MAX_AGE_DAYS, due, splice

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")

DESIGNS = ("pod56x36@2", "pod80x25@2")


# --- the rules' edges -------------------------------------------------------------------


@pytest.mark.parametrize(
    "colour, dominant, slack, asleep",
    [
        ("red", "fit_ft", -10.0, False),  # exactly 10 ft: awake
        ("red", "fit_ft", -10.1, True),
        ("RED", "fit_ft", -40.0, True),
        ("yellow", "fit_ft", -40.0, False),  # a yellow never sleeps
        ("green", "fit_ft", -40.0, False),
        ("red", "fit_across_ft", -40.0, False),  # another deciding check never sleeps
        ("red", "steep_ground", -40.0, False),
        ("red", None, -40.0, False),
        ("red", "fit_ft", None, False),  # unmeasured: awake
        ("red", "fit_ft", float("nan"), False),
        (None, "fit_ft", -40.0, False),
    ],
)
def test_the_sleep_rule(colour, dominant, slack, asleep) -> None:
    assert sleep.sleeps(colour, dominant, slack) is asleep


@pytest.mark.parametrize(
    "area, label, church, held",
    [
        (43_559.0, "larger", False, False),
        (43_560.0, "larger", False, True),
        (200_000.0, "larger", False, True),
        (200_000.0, "larger", True, False),  # church land is never on hold
        (200_000.0, "house", False, False),
        (200_000.0, "vacant", False, False),
        (200_000.0, "unclear", False, False),
        (200_000.0, "teardown", False, False),
        (200_000.0, None, False, False),  # not measured: scanned
        (None, "larger", False, False),
    ],
)
def test_the_on_hold_rule(area, label, church, held) -> None:
    assert sleep.on_hold(area, label, church) is held


def _row(tlid: str, design: str, colour: str = "red", dominant: str | None = "fit_ft", slack: float | None = -25.0,
         **over) -> dict:
    return {"TLID": tlid, "design": design, "colour": colour, "triage": colour, "if_signed": colour,
            "dominant": dominant, "fit_slack_ft": slack, "jurisdiction": "or/x", "zone": "R5",
            "layer_id": "or/x", "fits": False, "lot_sqft": 6000.0, **over}


def test_a_lot_sleeps_only_when_every_design_sleeps_and_none_is_green() -> None:
    frame = pd.DataFrame([
        _row("DEEP", DESIGNS[0]), _row("DEEP", DESIGNS[1], slack=-60.0),
        _row("ONE", DESIGNS[0]), _row("ONE", DESIGNS[1], slack=-4.0),  # one design misses by 4 ft: awake
        _row("SIGNED", DESIGNS[0], if_signed="green"), _row("SIGNED", DESIGNS[1]),
        _row("YELLOW", DESIGNS[0], colour="yellow"), _row("YELLOW", DESIGNS[1]),
    ])
    assert sleep.sleeping(frame) == {"DEEP"}
    assert sleep.greens(frame) == {"SIGNED"}


def test_a_tlid_in_two_counties_is_on_hold_only_when_both_lots_are() -> None:
    lots = pd.DataFrame([
        {"county": "multnomah", "tlid": "BIG ", "area_sqft": 90_000.0},
        {"county": "multnomah", "tlid": "TWO", "area_sqft": 90_000.0},
        {"county": "clackamas", "tlid": "TWO", "area_sqft": 9_000.0},
        {"county": "multnomah", "tlid": "CHAPEL", "area_sqft": 90_000.0},
    ])
    labels = {("multnomah", "BIG"): "larger", ("multnomah", "TWO"): "larger", ("clackamas", "TWO"): "larger",
              ("multnomah", "CHAPEL"): "larger"}
    assert sleep.holding(lots, labels, {("multnomah", "CHAPEL")}) == {"BIG"}


# --- what a scan leaves out ---------------------------------------------------------------


def test_a_reached_place_or_zone_wakes_its_sleepers_and_main_path_code_does_not() -> None:
    a = sleep.Asleep(sleeping=frozenset({"Z", "P", "C", "R", "D", "Q"}), on_hold=frozenset({"H", "HZ", "HG"}),
                     green=frozenset({"HG"}))
    reasons = {"Z": ["zone:or/x:R5"], "P": ["place:or/x"], "C": ["code:quadfit.py:screen", "untraced"],
               "R": ["row"], "D": ["declared:fix"], "HZ": ["zone:or/x:R5"], "HG": ["green_guard"]}
    out, counts = a.skipped(reasons)
    assert out == {"C": "sleeping", "Q": "sleeping", "H": "on_hold", "HZ": "on_hold"}
    assert counts["woke"] == 4 and counts["slept"] == 2 and counts["on_hold_skipped"] == 2
    # A GREEN on hold is screened every time (reach's green guard): a GREEN nobody re-checks could go stale.
    assert counts["on_hold_green_screened"] == 1


def test_the_sweep_leaves_nothing_out() -> None:
    a = sleep.Asleep(sleeping=frozenset({"S"}), on_hold=frozenset({"H"}))
    out, counts = a.skipped({}, sweep=True)
    assert out == {} and counts["sweep"] and counts["woke"] == 1 and counts["left_out"] == 0


def county(n: int = 200) -> pd.DataFrame:
    rows = []
    for i in range(n):
        colour = "green" if i % 40 == 0 else "yellow" if i % 8 == 0 else "red"
        rows.append({"TLID": f"L{i:04d}", "place": f"or/x/p{i % 4}", "zone": "R5", "colour": colour, "screened": True})
    return pd.DataFrame(rows)


def test_a_scope_leaves_the_sleepers_out_and_says_so(tmp_path: Path) -> None:
    lots = county()
    r = Reach()
    r.add(["L0001", "L0002", "L0003"], "code:screen.py:wide")
    r.add(["L0003"], "zone:or/x/p3:R5")
    asleep = sleep.Asleep(sleeping=frozenset({"L0001", "L0003", "L0005"}), on_hold=frozenset({"L0002", "L0040"}),
                          green=frozenset({"L0040"}))
    r.add(["L0040"], reach.GREEN_GUARD)
    skipped, slept = asleep.skipped(r.lots)
    said = reach.write_scope(tmp_path, lots, r, ["L0005", "L0007"], base="a", new="b", declared=False,
                             asleep=(skipped, slept))
    assert (tmp_path / "scope.txt").read_text(encoding="utf-8").split() == ["L0003", "L0040"]
    assert (tmp_path / "scan.txt").read_text(encoding="utf-8").split() == ["L0003", "L0007", "L0040"]
    assert (tmp_path / sleep.ASLEEP_FILE).read_text(encoding="utf-8").split() == ["L0001", "L0002", "L0005"]
    assert said["asleep"]["slept"] == 2 and said["asleep"]["woke"] == 1 and said["asleep"]["on_hold_skipped"] == 1
    assert said["of"] == len(lots) and said["sweep"] is False


def test_a_full_scan_that_cannot_be_mapped_still_leaves_the_sleepers_out(tmp_path: Path) -> None:
    lots = county()
    r = Reach(everything=["the package lock changed"])
    skipped, slept = sleep.Asleep(sleeping=frozenset({"L0001"})).skipped(r.lots)
    said = reach.write_scope(tmp_path, lots, r, [], base="a", new="b", declared=False, asleep=(skipped, slept))
    assert said["kind"] == "full" and said["lots"] == len(lots) - 1
    assert "L0001" not in (tmp_path / "scope.txt").read_text(encoding="utf-8").split()


def test_the_sweep_is_owed_after_three_months() -> None:
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    full = {"kind": "full", "screened": True, "at": "2026-12-28T00:00:00+00:00"}
    old_sweep = {"kind": "full", "screened": True, "sweep": True, "at": "2026-09-01T00:00:00+00:00"}
    assert reach.full_due([old_sweep, full], now=now)[-1].startswith("no sweep of every lot")
    assert reach.full_due([{**old_sweep, "at": "2026-12-01T00:00:00+00:00"}, full], now=now) == []


# --- reading a finished assign ---------------------------------------------------------------


def _assign_folder(tmp_path: Path, *, church: bool = True) -> Path:
    lots = [
        {"county": "multnomah", "tlid": "SLEEPER", "area_sqft": 6_000.0},
        {"county": "multnomah", "tlid": "CAMPUS", "area_sqft": 90_000.0},
        {"county": "multnomah", "tlid": "CHURCH", "area_sqft": 90_000.0},
        {"county": "multnomah", "tlid": "FIELD", "area_sqft": 90_000.0},
        {"county": "multnomah", "tlid": "SMALL", "area_sqft": 43_559.0},
    ]
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    pd.DataFrame(lots).to_parquet(normalized / "lots.parquet", index=False)
    occ = tmp_path / "occupancy.csv.gz"
    with gzip.open(occ, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["county", "tlid", "label", "footprint_sqft"])
        for tlid, label in (("SLEEPER", "house"), ("CAMPUS", "larger"), ("CHURCH", "larger"), ("FIELD", "vacant"),
                            ("SMALL", "larger")):
            w.writerow(["multnomah", tlid, label, "100"])
    churches = tmp_path / "church"
    churches.mkdir()
    pd.DataFrame([{"county": "multnomah", "TLID": "CHURCH", "how": "outline", "share": None,
                   "source": "osm:way/1", "name": "St Somewhere", "religion": "christian"}]).to_parquet(
        churches / "church.parquet", index=False)
    out = tmp_path / "assign"
    out.mkdir()
    rows = [_row(t, d, colour="yellow" if t != "SLEEPER" else "red", dominant="fit_ft" if t == "SLEEPER" else "far")
            for t in ("SLEEPER", "CAMPUS", "CHURCH", "FIELD", "SMALL") for d in DESIGNS]
    pd.DataFrame(rows).to_parquet(out / "lots.parquet", index=False)
    meta = {"normalized": str(normalized), "occupancy": str(occ), "church": str(churches) if church else None}
    (out / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return out


def test_an_assign_folder_says_who_sleeps_and_who_is_on_hold(tmp_path: Path) -> None:
    got = sleep.read(_assign_folder(tmp_path), log=lambda _m: None)
    assert got.sleeping == {"SLEEPER"} and got.on_hold == {"CAMPUS"} and got.church == 1


def test_without_the_church_reading_nothing_is_on_hold(tmp_path: Path) -> None:
    got = sleep.read(_assign_folder(tmp_path, church=False), log=lambda _m: None)
    assert got.sleeping == {"SLEEPER"} and got.on_hold == frozenset()
    assert "church" in got.notes["on_hold_off"]


def test_reach_full_writes_the_list_the_bridge_leaves_out(tmp_path: Path) -> None:
    assign = _assign_folder(tmp_path)
    assert reach.main(["full", "--assign", str(assign), "--out", str(tmp_path / "full")]) == 0
    assert (tmp_path / "full" / sleep.ASLEEP_FILE).read_text(encoding="utf-8").split() == ["CAMPUS", "SLEEPER"]
    said = json.loads((tmp_path / "full" / "scope.json").read_text(encoding="utf-8"))
    assert said["kind"] == "full" and said["asleep"]["slept"] == 1 and said["asleep"]["on_hold_skipped"] == 1
    assert reach.main(["full", "--assign", str(assign), "--out", str(tmp_path / "sweep"), "--sweep"]) == 0
    assert (tmp_path / "sweep" / sleep.ASLEEP_FILE).read_text(encoding="utf-8") == ""


# --- the bridge, the splice, the assign -----------------------------------------------------------


def test_the_bridge_leaves_the_asleep_list_out_of_the_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from flats.ingest import quadfit as qf

    reading = tmp_path / "institutional.parquet"
    pd.DataFrame(columns=["county", "TLID", "category", "share", "source", "name", "whole_tlid"]).to_parquet(reading)
    seen: list[str] = []
    rows = [{"TLID": "SLEEPER", "edges_json": "[]"}, {"TLID": "HOUSE", "edges_json": "[]"}]
    monkeypatch.setattr(qf, "iter_rows", lambda *a, **k: iter([dict(r) for r in rows]))
    monkeypatch.setattr(qf, "_init_worker", lambda *a, **k: None)
    monkeypatch.setattr(qf, "_work_chunk", lambda chunk: [{"TLID": r["TLID"], "design": "d1"} for r in chunk if not seen.append(r["TLID"])])
    monkeypatch.setattr("flats.geom.curbs.missing", lambda _c: [])
    monkeypatch.setattr(qf, "build_fire_roads", lambda *a, **k: None)
    roads = tmp_path / "s1_streets.parquet"
    pd.DataFrame({"name": []}).to_parquet(roads)
    (tmp_path / "s1_lots.parquet").write_bytes(b"")
    dem = tmp_path / "raw"
    (dem / "dem").mkdir(parents=True)
    (dem / "dem" / "t.tif").write_bytes(b"")
    listed = tmp_path / "asleep.txt"
    listed.write_text("SLEEPER\n", encoding="utf-8")

    qf.run(tmp_path / "run", s4=tmp_path / "s4.parquet", s5o=tmp_path / "s5o.parquet", results=None,
           roads=roads, dem=dem, institutional=reading, asleep=listed, log=lambda _m: None)

    assert seen == ["HOUSE"]
    meta = json.loads((tmp_path / "run" / "meta.json").read_text(encoding="utf-8"))
    assert meta["asleep"] == str(listed) and meta["asleep_left_out"] == 1


def _bridge(path: Path, rows: list[dict], **meta) -> Path:
    path.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(path / "lots.parquet", index=False)
    base = {"s4": "s4.parquet", "s5o": "s5o.parquet", "sample": None, "limit": None, "jurisdictions": [], "zones": [],
            "tlids": []}
    (path / "meta.json").write_text(json.dumps({**base, **meta}), encoding="utf-8")
    return path


def test_an_awake_full_scan_keeps_the_sleepers_rows_and_drops_what_a_full_run_would(tmp_path: Path) -> None:
    base = _bridge(tmp_path / "full", [
        *(_row("SLEEPER", d, slack=-30.0) for d in DESIGNS),
        *(_row("HOUSE", d, colour="yellow", dominant="setback") for d in DESIGNS),
        *(_row("GONE", d, colour="yellow", dominant="setback") for d in DESIGNS),  # left the scan since
    ], finished_at="2026-12-01T00:00:00+00:00")
    listed = tmp_path / "asleep.txt"
    listed.write_text("SLEEPER\n", encoding="utf-8")
    awake = _bridge(tmp_path / "awake", [_row("HOUSE", d, colour="green", dominant=None, slack=3.0) for d in DESIGNS],
                    asleep=str(listed), asleep_left_out=1, finished_at="2026-12-16T00:00:00+00:00")

    meta = splice(base, awake, tmp_path / "out", change="awake full")

    got = pd.read_parquet(tmp_path / "out" / "lots.parquet")
    assert sorted(set(got["TLID"])) == ["HOUSE", "SLEEPER"]
    kept = got[got["TLID"] == "SLEEPER"]
    assert set(kept["colour"]) == {"red"} and set(kept["fit_slack_ft"]) == {-30.0}
    entry = meta["lineage"]["splices"][-1]
    assert entry["awake_full"] and entry["asleep_kept"] == 1 and entry["dropped"] == 1
    # It counts as the two-weekly full scan; the sweep is owed three months after the true full run.
    assert due(meta, now=datetime(2026, 12, 20, tzinfo=timezone.utc)) == []
    later = due(meta, now=datetime(2027, 3, 5, tzinfo=timezone.utc))
    assert any("sweep" in w for w in later)
    assert any(f"limit {MAX_AGE_DAYS}" in w for w in later)


def test_an_assign_over_the_splice_keeps_the_sleeping_lots_answer(tmp_path: Path) -> None:
    from flats.ingest.assign import ROW_COLUMNS, assign

    def row(tlid: str, design: str, **over) -> dict:
        r = {c: None for c in ROW_COLUMNS}
        r.update(_row(tlid, design, **over))
        return r

    base = _bridge(tmp_path / "full", [*(row("SLEEPER", d, slack=-30.0) for d in DESIGNS),
                                        *(row("HOUSE", d, colour="yellow", dominant="setback") for d in DESIGNS)],
                   finished_at="2026-12-01T00:00:00+00:00")
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    pd.DataFrame([
        {"county": "multnomah", "tlid": t, "jurisdiction": "or/x", "zone": "R5", "zone_raw": "R5", "area_sqft": 6000.0,
         "gate": None} for t in ("SLEEPER", "HOUSE")
    ]).to_parquet(normalized / "lots.parquet", index=False)
    assign(normalized, base, tmp_path / "assign_base")
    asleep = sleep.read(tmp_path / "assign_base", log=lambda _m: None)
    skipped, _ = asleep.skipped()
    sleep.write(tmp_path / "full_list", skipped)
    assert skipped == {"SLEEPER": sleep.SLEEPING}

    awake = _bridge(tmp_path / "awake", [row("HOUSE", d, colour="yellow", dominant="setback", slack=-1.0) for d in DESIGNS],
                    asleep=str(tmp_path / "full_list" / sleep.ASLEEP_FILE), finished_at="2026-12-16T00:00:00+00:00")
    splice(base, awake, tmp_path / "spliced", change="awake full")
    assign(normalized, tmp_path / "spliced", tmp_path / "assign_new")

    before = pd.read_parquet(tmp_path / "assign_base" / "lots.parquet").set_index(["TLID", "design"])
    after = pd.read_parquet(tmp_path / "assign_new" / "lots.parquet").set_index(["TLID", "design"])
    for d in DESIGNS:
        assert after.loc[("SLEEPER", d), "colour"] == "red"
        assert after.loc[("SLEEPER", d), "fit_slack_ft"] == before.loc[("SLEEPER", d), "fit_slack_ft"] == -30.0
        assert after.loc[("HOUSE", d), "fit_slack_ft"] == -1.0
    # The next list still has it asleep: it stays out until its place or zone moves, or the sweep.
    assert sleep.read(tmp_path / "assign_new", log=lambda _m: None).sleeping == {"SLEEPER"}
