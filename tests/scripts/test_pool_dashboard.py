"""scripts/pool/dashboard.py: the compute.ketch.media page reads probes, logs and parts right."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "pool_dashboard", Path(__file__).resolve().parents[2] / "scripts" / "pool" / "dashboard.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def test_a_probe_reads_as_numbers():
    text = "3.12 2.90 2.75 3/812 99\n20\n13020 6100\n6\n5\nactive\n6\n\n8222.51\n"
    p = dash.parse_probe(text)
    assert p["load1"] == 3.12 and p["threads"] == 20
    assert (p["mem_total_mb"], p["mem_avail_mb"]) == (13020, 6100)
    assert (p["slots"], p["busy"], p["service"], p["lent"]) == (6, 5, "active", 6)
    assert p["uptime_s"] == 8222.51


def test_a_machine_without_the_pool_service_still_reads():
    p = dash.parse_probe("0.10 0.20 0.30 1/2 3\n4\n8000 7000\n0\n0\ninactive\n\n7.0\n")
    assert p["slots"] == 0 and p["service"] == "inactive" and p["lent"] is None and p["uptime_s"] == 7.0


def test_ps_finds_the_bridges_only():
    ps = "\n".join([
        " 2029856 31000 /root/code/vicinitideals/.venv/bin/python -m flats.ingest.quadfit --s4 a.parquet "
        "--out /root/rel19_full/new --pool auto --chunk-size 50",
        " 1810831 900 python -m flats.ingest.quadfit --out /root/x/new --chunk-size",
        " 1810830 900 python -m flats.ingest.quadfit --out /root/rel17_bound/tbase --tlid-file /x.txt --no-cache",
        " 77 50 bash /root/pool/proof2.sh",
        " 78 50 python3 /root/pool/dashboard.py",
        " 79 50 ray::_Screener.screen",
    ])
    bridges = dash.parse_ps(ps)
    assert [b["out"] for b in bridges] == ["/root/rel19_full/new", "/root/x/new", "/root/rel17_bound/tbase"]
    assert [b["chunk_size"] for b in bridges] == [50, None, None]
    del bridges[1]
    assert bridges[0]["pool"] and not bridges[0]["tlid_file"]
    assert bridges[1]["tlid_file"] and not bridges[1]["pool"]


def test_the_log_gives_the_last_announced_total_and_stages():
    log = ("== sync start x\nbridge: 10 lots in 1 chunks, 1 processes\n== bridge attempt a\n"
           "bridge: 442,502 lots in 8851 chunks, 1 processes, costliest first\n")
    got = dash.parse_log(log)
    assert got["chunks_total"] == 8851 and got["lots_total"] == 442502
    assert got["stages"] == ["== sync start x", "== bridge attempt a"]
    assert got["costliest_first"] is True
    assert dash.parse_log("bridge: 10 lots in 1 chunks, 1 processes\n")["costliest_first"] is False


def test_a_smokes_total_is_not_the_full_scans():
    smoke = "== smoke start x\nbridge: 26 lots in 8 chunks, 1 processes, costliest first\n== smoke end x\n"
    assert dash.parse_log(smoke)["chunks_total"] == 8
    got = dash.parse_log(smoke + "== bridge start x\n== bridge attempt 1 (slots a=7) x\n")
    assert got["chunks_total"] is None and got["lots_total"] is None and got["costliest_first"] is True


def test_an_unannounced_total_is_estimated_from_the_batch_numbers(tmp_path: Path, monkeypatch):
    parts = tmp_path / "rel" / "new" / "parts"
    parts.mkdir(parents=True)
    for n in (3, 8887):
        (parts / f"{n:05d}.parquet").write_bytes(b"x")
    log = tmp_path / "run.log"
    log.write_text("bridge: 26 lots in 8 chunks, 1 processes, costliest first\n== bridge start x\n")
    monkeypatch.setattr(dash.os, "readlink", lambda _p: str(log))
    got = dash.scan_status({"pid": 1, "out": str(parts.parent), "pool": True}, (parts / "00003.parquet").stat().st_mtime)
    assert got["chunks_total"] == 8888 and got["total_is_estimate"] and got["seconds_left"] > 0
    assert got["lots_total"] is None and got["lots_done"] == 0  # no chunk size given
    got = dash.scan_status({"pid": 1, "out": str(parts.parent), "pool": True, "chunk_size": 50},
                           (parts / "00003.parquet").stat().st_mtime)
    assert got["lots_total"] == 444_400 and got["lots_total_is_estimate"] and got["lots_done"] == 100
    page = dash.render({"updated": 0, "machines": [], "scans": [got], "planned": []})
    assert "of about 8,888 batches" in page and "<b>100</b> of about 444,400 screened (every lot)" in page


def test_a_scoped_scan_shows_its_list_and_why(tmp_path: Path, monkeypatch):
    scope = tmp_path / "scope"
    scope.mkdir()
    (scope / "scan.txt").write_text("A\nB\n\nC\n", encoding="utf-8")
    (scope / "scope.json").write_text(json.dumps({"lots": 2, "kind": "scoped", "scope": 1, "new": "x",
                                                  "reasons": {"zone rules": 1, "control": 1, "odd": "n/a"}}))
    out = tmp_path / "new"
    (out / "parts").mkdir(parents=True)
    log = tmp_path / "run.log"
    log.write_text("== bridge start x\n")
    monkeypatch.setattr(dash.os, "readlink", lambda p: str(scope) if p.endswith("/cwd") else str(log))
    got = dash.scan_status({"pid": 1, "out": str(out), "pool": True, "tlid_file": True, "tlid_path": "scan.txt",
                            "chunk_size": 50}, 0.0)
    assert got["kind"] == "scoped" and got["listed"] == 3 and got["lots_total"] == 3
    assert got["scope"]["reasons"] == {"zone rules": 1, "control": 1}
    page = dash.render({"updated": 0, "machines": [], "scans": [got], "planned": []})
    assert "of about 3 screened (a list of lots)" in page and "Why these lots: zone rules 1, control 1" in page
    log.write_text("== bridge start x\nbridge: 2 lots in 1 chunks, 1 processes\n")
    assert dash.scan_status({"pid": 1, "out": str(out), "tlid_file": True, "tlid_path": str(scope / "scan.txt")},
                            0.0)["lots_total"] == 2
    assert dash.scope_of(tmp_path / "missing.txt") == {"listed": None, "scope": None}


def test_busy_is_read_from_cpu_use_not_the_process_title():
    assert "_Screener\\.screen" not in dash.PROBE and "/proc/$p/stat" in dash.PROBE


def test_parts_count_by_machine_and_pace(tmp_path: Path):
    parts = tmp_path / "parts"
    parts.mkdir()
    now = 1_000_000.0
    for n, age in [(1, 30), (2, 100), (3, 5000)]:
        f = parts / f"{n:05d}.parquet"
        f.write_bytes(b"x")
        os.utime(f, (now - age, now - age))
    (parts / "timings.parquet").write_bytes(b"x")  # not a part
    (parts / "pool.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"part": 1, "machine": "pool-laptop2", "lots": 25}, {"part": 2, "machine": "lot-analysis"},
        {"part": 3, "machine": "lot-analysis"}, "not json"]) + "\n")
    got = dash.parts_progress(parts, now, window=3600, chunk_size=50)
    assert got["chunks_done"] == 3 and got["lots_done"] == 125
    assert got["by_machine"] == {"lot-analysis": 2, "pool-laptop2": 1}
    assert got["last_hour_by_machine"] == {"lot-analysis": 1, "pool-laptop2": 1}
    assert got["per_hour"] == 2.0


def test_the_page_shows_machines_progress_and_escapes_text():
    snap = {
        "updated": 0, "ray_nodes": 3,
        "machines": [
            {"name": "pool-laptop2", "specs": "i7-12700H", "online": True, "load1": 3.0, "threads": 20,
             "lent": 6, "slots": 6, "busy": 5, "mem_total_mb": 13000, "mem_avail_mb": 6000, "service": "active",
             "uptime_s": 7200},
            {"name": "pool-pc", "specs": "<b>x</b>", "online": False, "error": "timeout"},
        ],
        "scans": [{"name": "rel19_full", "kind": "full", "pool": True, "elapsed_s": 3600, "chunks_total": 200,
                   "lots_total": 10_000, "lots_done": 2_500,
                   "chunks_done": 50, "per_hour": 25.0, "seconds_left": 6 * 3600,
                   "by_machine": {"pool-laptop2": 50}, "last_hour_by_machine": {}, "stages": ["== bridge start"]}],
        "planned": [{"name": "rel20", "when": "after rel19"}],
    }
    page = dash.render(snap)
    assert "pool-laptop2" in page and "offline" in page and "5 / 6" in page
    assert "50</b> of 200 batches (25.0%)" in page and "6h 00m" in page
    assert "<b>2,500</b> of 10,000 screened (every lot)" in page
    assert "pace picks up" not in page
    assert "rel20" in page and "&lt;b&gt;x&lt;/b&gt;" in page and "<b>x</b>" not in page


def test_no_scan_and_nothing_planned_say_so():
    page = dash.render({"updated": 0, "machines": [], "scans": [], "planned": []})
    assert "No scan is running." in page and "Nothing listed." in page


def test_counts_show_under_the_names_on_the_page():
    scan = {"by_machine": {"pool-laptop2": 3, "lot-analysis": 2, "stranger": 1},
            "last_hour_by_machine": {"pool-laptop2": 1}}
    got = dash._named(scan, {"pool-laptop2": "predator", "lot-analysis": "server"})
    assert got["by_machine"] == {"predator": 3, "server": 2, "stranger": 1}
    assert got["last_hour_by_machine"] == {"predator": 1}


def test_a_bridge_is_forecast_from_its_own_files(tmp_path: Path, monkeypatch):
    ps = (" 5 60 /venv/bin/python -m flats.ingest.quadfit --s4 /d/s4.parquet --out /r/rel21/new --pool auto "
          "--cache /r/rel21/bridge_cache --lot-times /r/times.parquet --chunk-size 50\n"
          " 6 60 /venv/bin/python -m flats.ingest.quadfit --s4 /d/s4.parquet --out /r/b/new --tlid-file scan.txt\n"
          " 7 60 /venv/bin/python -m flats.ingest.quadfit --s4 /d/s4.parquet --out /r/c/new --jurisdiction x\n")
    full, scoped, cut = dash.parse_ps(ps)
    assert (full["python"], full["s4"], full["cache"], full["lot_times"]) == (
        "/venv/bin/python", "/d/s4.parquet", "/r/rel21/bridge_cache", "/r/times.parquet")
    args = dash.forecast_args(full, 443_786)
    assert args[:2] == ["/venv/bin/python", str(dash.FORECAST)]
    assert Path(args[args.index("--lot-times") + 1]) == Path("/r/times.parquet")
    assert args[args.index("--to-screen") + 1] == "443786" and "--tlid-file" not in args
    # No --cache: the bridge's default beside --out; no --lot-times: its environment, else the pool's table.
    monkeypatch.setattr(dash.os, "readlink", lambda p: "/r/b")
    monkeypatch.setattr(dash, "_environ", lambda pid, name: None)
    args = dash.forecast_args(scoped, None)
    assert Path(args[args.index("--cache") + 1]) == Path("/r/b/bridge_cache")
    assert Path(args[args.index("--lot-times") + 1]) == dash.LOT_TIMES
    assert Path(args[args.index("--tlid-file") + 1]) == Path("/r/b/scan.txt") and "--to-screen" not in args
    monkeypatch.setattr(dash, "_environ", lambda pid, name: "/env/times.parquet")
    args = dash.forecast_args(scoped, None)
    assert Path(args[args.index("--lot-times") + 1]) == Path("/env/times.parquet")
    assert dash.forecast_args(cut, None) is None  # a scan cut by place has no list to read


def test_the_page_leads_with_work_done_and_the_finish():
    work = {"at": 0.0, "work_total_h": 734.0, "work_done_h": 683.0, "rate_h_per_h": 29.5, "seconds_left": 6000.0,
            "seconds_left_low": 5400.0, "seconds_left_high": 7000.0, "ratio": 1.9, "ratio_lots": 352_467}
    snap = {"updated": 0, "machines": [], "planned": [],
            "scans": [{"name": "rel20_full", "kind": "full", "pool": True, "elapsed_s": 3600, "chunks_total": 8876,
                       "chunks_done": 7052, "per_hour": 200.0, "lots_total": 443_786, "lots_done": 352_600,
                       "by_machine": {}, "last_hour_by_machine": {}, "stages": [], "work": work}]}
    page = dash.render(snap)
    assert "<b>683</b> of about 734 work-hours done (93%)" in page
    assert "<b>29.5</b> work-hours per hour" in page and "estimated finish <b>" in page
    assert "1h 40m from now" in page and "1.90&times;" in page and "352,467 lots" in page
    assert "Batches: <b>7,052</b> of 8,876" in page and "<b>352,600</b> of 443,786 screened" in page
    assert "left at that pace" not in page
    # A forecast that failed before its first result leaves the batch line as it was.
    snap["scans"][0]["work"] = {"error": "boom"}
    assert "left at that pace" in dash.render(snap)


def test_the_finish_reads_on_the_teams_clock():
    assert dash._clock(0.0) in ("Wed 4:00 PM", "Thu 12:00 AM")  # Pacific, or the machine's clock without zone data
    assert dash._range(-3600.0, 3600.0, 0.0) in ("3:00 PM to 5:00 PM", "Wed 11:00 PM to 1:00 AM")


def test_the_finish_counts_the_slots_at_work_not_only_the_work_finished():
    # rel20b's first hour: 18 slots busy on the biggest lots, 2.4 work-hours finished per hour.
    work = {"work_left_h": 147.0, "rate_h_per_h": 2.4, "rate_short_h_per_h": 4.0, "at": 0.0}
    got = dash.with_slots(work, 18)
    assert got["rate_h_per_h"] == 18 and got["slots_busy"] == 18 and got["rate_finished_h_per_h"] == 2.4
    assert got["seconds_left"] == pytest.approx(147 / 18 * 3600)
    assert got["seconds_left_low"] == pytest.approx(147 * 0.9 / 18 * 3600)  # the slow finished pace is left out
    assert work["rate_h_per_h"] == 2.4  # the kept forecast is not changed
    # Later the work finished agrees, and widens the range.
    later = dash.with_slots({"work_left_h": 29.0, "rate_h_per_h": 27.0, "rate_short_h_per_h": 31.0}, 29)
    assert later["seconds_left_high"] == pytest.approx(29 * 1.2 / 27 * 3600 + 900)
    assert later["seconds_left_low"] == pytest.approx(29 * 0.9 / 31 * 3600)
    assert dash.with_slots(work, 0) is work and dash.with_slots(None, 5) is None
    page = dash.render({"updated": 0, "machines": [], "planned": [], "scans": [
        {"name": "rel20b", "kind": "scoped", "pool": True, "elapsed_s": 3600, "chunks_total": None, "chunks_done": 9,
         "by_machine": {}, "last_hour_by_machine": {}, "stages": [],
         "work": {**got, "work_total_h": 148.0, "work_done_h": 1.0}}]})
    assert "about <b>18</b> work-hours per hour (18 slots working)" in page and "8h 10m from now" in page
