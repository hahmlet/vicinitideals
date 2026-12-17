"""scripts/pool/forecast.py: a scan's work and finish, from the standing lot times (FOLLOWUPS 286)."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pandas as pd
import pytest

_spec = importlib.util.spec_from_file_location(
    "pool_forecast", Path(__file__).resolve().parents[2] / "scripts" / "pool" / "forecast.py"
)
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)

NOW = 1_000_000.0


def test_work_counts_what_lots_cost_not_how_many_are_done():
    # One giant and nine small lots: the giant done is most of the work, a tenth of the lots.
    listed = [("big", 5.0)] + [(f"s{i}", 0.1) for i in range(9)]
    standing = {"big": (5.0, 900.0), **{f"s{i}": (0.1, 10.0) for i in range(9)}}
    got = fc.estimate(listed, standing, own={"big": (5.0, 900.0)}, done_at={"big": NOW - 60}, now=NOW)
    assert got["lots_done"] == 1 and got["lots_left"] == 9
    assert got["work_done_h"] == pytest.approx(900 / 3600)
    assert got["work_left_h"] == pytest.approx(90 / 3600)
    assert got["ratio"] == 1.0  # too few lots done to measure it
    assert got["rate_h_per_h"] is None and got["seconds_left"] is None  # a minute is too short a pace


def test_the_cost_ratio_scales_the_work_left_once_enough_lots_are_done():
    n = fc.RATIO_MIN_LOTS
    listed = [(f"d{i}", 0.1) for i in range(n)] + [(f"l{i}", 0.1) for i in range(n)]
    standing = {t: (0.1, 10.0) for t, _ in listed}
    own = {f"d{i}": (0.1, 19.0) for i in range(n)}  # this code takes 1.9x
    done_at = {f"d{i}": NOW - 3000 + i * 1000 / n for i in range(n)}
    got = fc.estimate(listed, standing, own, done_at, now=NOW)
    assert got["ratio"] == pytest.approx(1.9) and got["ratio_lots"] == n
    assert got["work_done_h"] == pytest.approx(n * 19 / 3600)
    assert got["work_left_h"] == pytest.approx(n * 19 / 3600)
    # All of it was done in the last 3,000 s: that is the pace, and the finish is work left over it.
    rate = n * 19 / 3000
    assert got["rate_h_per_h"] == pytest.approx(rate)
    assert got["seconds_left"] == pytest.approx(n * 19 / rate)
    assert got["seconds_left_low"] < got["seconds_left"] < got["seconds_left_high"]


def test_a_lot_no_table_holds_is_estimated_from_its_area():
    got = fc.estimate([("new", 2.0), ("moved", 1.0)], {"moved": (1.5, 500.0)}, {}, {}, now=NOW)
    each = fc.SECONDS_FLOOR + fc.SECONDS_PER_ACRE * 2.0, fc.SECONDS_FLOOR + fc.SECONDS_PER_ACRE * 1.0
    assert got["work_left_h"] == pytest.approx(sum(each) / 3600)
    assert got["lots_estimated_from_area"] == 2


def test_lots_the_bridge_will_not_screen_are_not_work_left():
    listed = [(f"t{i}", 0.1) for i in range(10)]
    standing = {t: (0.1, 36.0) for t, _ in listed}
    got = fc.estimate(listed, standing, {}, {"t0": NOW - 10}, now=NOW, to_screen=6)
    assert got["lots_left"] == 5 and got["work_left_h"] == pytest.approx(5 * 36 / 3600)


def test_the_files_are_read_and_the_parts_kept_between_refreshes(tmp_path: Path):
    s4 = tmp_path / "s4.parquet"
    pd.DataFrame({"TLID": ["a", "b", "c"], "area_sqft": [43_560.0, 4_356.0, 4_356.0]}).to_parquet(s4)
    times = tmp_path / "times.parquet"
    pd.DataFrame({"TLID": ["a", "b", "c"], "acres": [1.0, 0.1, 0.1], "seconds": [100.0, 5.0, 5.0],
                  "run": "rel19", "at": 0.0}).to_parquet(times)
    cache = tmp_path / "cache"
    cache.mkdir()
    pd.DataFrame({"TLID": ["a"], "acres": [1.0], "seconds": [190.0], "peak_mb": [None]}).to_parquet(
        cache / "book.parquet")
    parts = tmp_path / "out" / "parts"
    parts.mkdir(parents=True)
    pd.DataFrame({"TLID": ["a", "a"]}).to_parquet(parts / "00000.parquet")
    os.utime(parts / "00000.parquet", (NOW - 100, NOW - 100))
    listed = tmp_path / "scan.txt"
    listed.write_text("a\nb\n", encoding="utf-8")
    state = tmp_path / "state.json"
    got = fc.forecast(tmp_path / "out", cache, s4, listed, times, None, state, now=NOW)
    assert (got["lots_listed"], got["lots_done"], got["lots_left"]) == (2, 1, 1)
    assert got["work_done_h"] == pytest.approx(190 / 3600) and got["work_left_h"] == pytest.approx(5 / 3600)
    assert got["lot_times"] == str(times)
    kept = json.loads(state.read_text(encoding="utf-8"))
    assert kept["parts"]["00000.parquet"][1] == ["a", "a"]
    # The next refresh reads its parts from the state: a part replaced in place is read again.
    (parts / "00000.parquet").unlink()
    pd.DataFrame({"TLID": ["b"]}).to_parquet(parts / "00001.parquet")
    again = fc.forecast(tmp_path / "out", cache, s4, None, times, None, state, now=NOW)
    assert again["lots_listed"] == 3 and again["lots_done"] == 1 and again["lots_left"] == 2


def test_lots_never_timed_are_the_first_taken_as_left_out():
    # Two lots no run has timed (a full scan's list holds lots every scan leaves out)
    # and four timed; the bridge says it screens four.
    listed = [("out1", 50.0), ("out2", 50.0)] + [(f"t{i}", 0.1) for i in range(4)]
    standing = {f"t{i}": (0.1, 36.0) for i in range(4)}
    got = fc.estimate(listed, standing, {}, {}, now=NOW, to_screen=4)
    assert got["lots_left"] == 4 and got["work_left_h"] == pytest.approx(4 * 36 / 3600)
    assert got["lots_estimated_from_area"] == 0
    got = fc.estimate(listed, standing, {}, {}, now=NOW, to_screen=5)  # one of them is screened after all
    assert got["lots_left"] == 5 and got["lots_estimated_from_area"] == 1


def test_the_ratio_is_read_on_the_lots_done_most_recently():
    # Early heavy lots took 3x their last time; the cheap ones done lately 1.2x. The lots
    # left are cheap, so the recent ratio is the one that applies to them.
    n = fc.RATIO_MIN_LOTS
    old = [(f"o{i}", 1.0) for i in range(n)]
    new = [(f"n{i}", 0.1) for i in range(n)]
    left = [(f"l{i}", 0.1) for i in range(n)]
    standing = {**{t: (1.0, 100.0) for t, _ in old}, **{t: (0.1, 10.0) for t, _ in new + left}}
    own = {**{t: (1.0, 300.0) for t, _ in old}, **{t: (0.1, 12.0) for t, _ in new}}
    done_at = {**{t: NOW - 20_000 for t, _ in old}, **{t: NOW - 1000 for t, _ in new}}
    got = fc.estimate(old + new + left, standing, own, done_at, now=NOW)
    assert got["ratio"] == pytest.approx(1.2)
    assert got["work_left_h"] == pytest.approx(n * 12 / 3600)
