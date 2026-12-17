"""The memory replay reads a recorded scan as the pool's own rule would (FOLLOWUPS 277)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SPEC = importlib.util.spec_from_file_location(
    "replay_memory", Path(__file__).resolve().parents[2] / "scripts" / "pool" / "replay_memory.py")
replay_memory = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(replay_memory)
_MEMLOG = importlib.util.spec_from_file_location("memlog", Path(_SPEC.origin).with_name("memlog.py"))
memlog = importlib.util.module_from_spec(_MEMLOG)
_MEMLOG.loader.exec_module(memlog)

TOTAL = 13978  # a laptop's 13.65 GB, in MB


def reading(t: float, free_gb: float, workers: int = 4, held_gb: float = 2.0) -> dict:
    return {"t": t, "total": TOTAL, "avail": round(free_gb * 1024), "free": 0, "swap": 0,
            "w": [[100 + n, round(held_gb * 1024), 3000, 1] for n in range(workers)]}


def test_a_short_dip_passes_and_a_long_one_is_acted_in():
    frees = [5.0, 1.8, 1.8, 5.0] + [1.8] * 10 + [5.0]
    got = replay_memory.replay([reading(5.0 * n, gb) for n, gb in enumerate(frees)])
    assert (got["dips"], got["dips_the_rule_lets_pass"], got["dips_the_rule_acts_in"]) == (2, 1, 1)
    assert got["reached_rays_line"] == got["workers_gone_near_the_line"] == 0


def test_a_kill_the_rule_would_have_come_before():
    frees = [5.0, 1.9, 1.6, 1.3, 0.95, 0.8, 0.6]
    rows = [reading(5.0 * n, gb) for n, gb in enumerate(frees)] + [reading(35.0, 2.6, workers=3)]
    got = replay_memory.replay(rows)
    assert got["workers_gone_near_the_line"] == 1
    assert got["reached_rays_line"] == 1 and got["reached_it_before_the_rule_acted"] == 0
    [dip] = got["detail"]
    assert dip["acted_at_gb"] == 0.95 and dip["line_after"] == 10.0


def test_a_fall_too_fast_for_the_rule_is_said():
    got = replay_memory.replay([reading(0.0, 5.0), reading(5.0, 0.5), reading(10.0, 4.0, workers=3)])
    # Acted at the same reading that was already past the line: nothing was gained.
    assert got["reached_rays_line"] == 1
    assert got["detail"][0]["line_after"] == 0.0
    assert got["fastest_fall_gb_per_s"] == 0.9


def test_room_for_more_stops_at_the_cores():
    rows = [reading(5.0 * n, 8.0, workers=4, held_gb=1.0) for n in range(3)]
    assert replay_memory.replay(rows)["mean_more_that_would_fit"] == 6.0
    assert replay_memory.replay(rows, cores=6)["mean_more_that_would_fit"] == 2.0


def test_reading_skips_a_cut_line_and_other_scans(tmp_path):
    path = tmp_path / "laptop.jsonl"
    path.write_text("\n".join([json.dumps(reading(10.0, 5.0)), json.dumps(reading(99.0, 5.0)), '{"t": 1']),
                    encoding="utf-8")
    assert [r["t"] for r in replay_memory.read(path, since=50.0)] == [99.0]


def test_a_record_that_took_every_worker_as_idle_can_still_be_played():
    rows = [reading(5.0 * n, 1.8) for n in range(10)]
    for r in rows:
        for w in r["w"]:
            w[3] = 0
    assert replay_memory.replay(rows)["dips_the_rule_acts_in"] == 0
    assert replay_memory.replay(rows, all_working=True)["dips_the_rule_acts_in"] == 1


def test_a_worker_is_working_by_the_cpu_it_used():
    seen: dict = {}
    assert memlog.working(7, 1000, 0.0, seen)
    assert memlog.working(7, 1480, 5.0, seen)
    assert not memlog.working(7, 1490, 10.0, seen)
