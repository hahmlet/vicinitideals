"""The bridge's batch: costliest lots first, memory read live, a dead worker
costing one lot, and an answer cache that never changes an answer
(FOLLOWUPS 46).

What must hold: ``lots.parquet`` is the same records in the same order
whatever order the lots ran in, on whichever worker, and whichever came from
the cache; a lot is read from the cache only when its row and everything
else its answer is computed from are unchanged; a chunk starts only while
the machine's free memory covers what it and the chunks in flight may still
grow into -- without starving the biggest to the end; and a worker killed
mid-lot loses that lot alone, which then runs again with nothing heavy
beside it.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

from flats.ingest import batch, quadfit
from flats.rules import step_projections

ACRE = batch.SQFT_PER_ACRE


def _clear_lru_caches(module) -> None:
    for value in vars(module).values():
        clear = getattr(value, "cache_clear", None)
        if callable(clear):
            clear()


@pytest.fixture(autouse=True)
def clear_shared_caches() -> None:
    _clear_lru_caches(quadfit)
    _clear_lru_caches(step_projections)
    yield
    _clear_lru_caches(quadfit)
    _clear_lru_caches(step_projections)


def _row(tlid: str, acres: float, **more) -> dict:
    return {"TLID": tlid, "area_sqft": acres * ACRE, "edges_json": "[]", **more}


# --- the plan --------------------------------------------------------------------


def test_the_plan_deals_the_costliest_lots_first() -> None:
    rows = [_row("a", 0.1), _row("b", 30.0), _row("c", 0.2), _row("d", 5.0)]
    chunks = batch.plan(rows, processes=1, chunk_size=1)
    assert [rows[c[0]]["TLID"] for c in chunks] == ["b", "d", "c", "a"]


def test_a_lot_worth_a_chunk_runs_alone_and_the_small_ones_share() -> None:
    rows = [_row(f"s{i}", 0.1) for i in range(200)] + [_row("giant", 40.0)]
    chunks = batch.plan(rows, processes=4, chunk_size=50)
    assert chunks[0] == [200]
    assert all(len(c) <= 50 for c in chunks)
    assert sorted(i for c in chunks for i in c) == list(range(201))


def test_equal_costs_keep_the_order_they_were_read_in() -> None:
    rows = [_row(t, 1.0) for t in "pqrs"]
    chunks = batch.plan(rows, processes=1, chunk_size=10)
    assert [i for c in chunks for i in c] == [0, 1, 2, 3]


def test_a_lot_without_an_area_still_costs_its_floor() -> None:
    rows = [_row("a", 0.0), {"TLID": "b", "area_sqft": None}, {"TLID": "c", "area_sqft": float("nan")}]
    assert {batch.cost(r) for r in rows} == {batch.SECONDS_FLOOR}
    assert {batch.need_gb(r) for r in rows} == {batch.NEED_BASE_GB}
    assert batch.plan([], processes=4, chunk_size=10) == []


def _book(tmp_path: Path, *timings: tuple[str, float, float, float | None]) -> batch.LotBook:
    book = batch.LotBook.open(tmp_path / "book.parquet")
    book.record({"TLID": t, "acres": a, "seconds": s, "peak_mb": p} for t, a, s, p in timings)
    return book


def test_the_book_deals_the_lots_by_what_they_took_last_time(tmp_path) -> None:
    # a small lot that took five minutes goes before a giant that took two
    # seconds; a lot the book lacks is costed from its area between them
    rows = [_row("giant", 30.0), _row("slow", 0.1), _row("new", 5.0)]
    book = _book(tmp_path, ("giant", 30.0, 2.0, 900.0), ("slow", 0.1, 300.0, 4000.0))
    chunks = batch.plan(rows, processes=1, chunk_size=1, book=book)
    assert [rows[c[0]]["TLID"] for c in chunks] == ["slow", "new", "giant"]
    assert batch.need_gb(rows[1], book) == pytest.approx(4000.0 / 1024)
    assert batch.need_gb(rows[2], book) == batch.need_gb(rows[2])


def test_a_lot_whose_area_moved_is_not_read_from_the_book(tmp_path) -> None:
    book = _book(tmp_path, ("a", 1.0, 50.0, 3000.0))
    assert book.seconds(_row("a", 1.01)) == 50.0
    assert book.seconds(_row("a", 1.2)) is None and batch.cost(_row("a", 1.2), book) == batch.cost(_row("a", 1.2))
    assert book.peak_gb(_row("a", 1.2)) is None


def test_the_book_keeps_the_newest_cost_of_each_lot_across_runs(tmp_path) -> None:
    book = _book(tmp_path, ("a", 1.0, 50.0, 3000.0), ("b", 0.2, 1.0, None))
    book.save()
    again = batch.LotBook.open(tmp_path / "book.parquet")
    assert again.seconds(_row("a", 1.0)) == 50.0 and again.peak_gb(_row("b", 0.2)) is None
    again.record([{"TLID": "a", "acres": 1.0, "seconds": 20.0, "peak_mb": 1000.0}])
    again.save()
    last = batch.LotBook.open(tmp_path / "book.parquet")
    assert last.seconds(_row("a", 1.0)) == 20.0 and last.seconds(_row("b", 0.2)) == 1.0
    assert not list(tmp_path.glob(".*.tmp"))


# --- the standing lot times (FOLLOWUPS 286) ----------------------------------------


def _standing(path: Path, *times: tuple, run: str = "earlier") -> batch.LotTimes:
    """Each of ``times`` is (TLID, acres, seconds) or (TLID, acres, seconds, peak MB)."""
    table = batch.LotTimes.open(path)
    table.absorb({t[0]: (t[1], t[2], t[3] if len(t) > 3 else None) for t in times}, run=run)
    return batch.LotTimes.open(path)


def test_a_new_runs_lots_are_dealt_by_the_standing_lot_times(tmp_path) -> None:
    # The run's own book is empty (a new run folder); the standing table says the
    # small lot took five minutes last time, so it goes before the 30-acre one.
    standing = _standing(tmp_path / "times.parquet", ("giant", 30.0, 2.0), ("slow", 0.1, 300.0))
    book = batch.LotBook.open(tmp_path / "run" / "book.parquet", standing=standing)
    rows = [_row("giant", 30.0), _row("slow", 0.1), _row("new", 5.0)]
    chunks = batch.plan(rows, processes=1, chunk_size=1, book=book)
    assert [rows[c[0]]["TLID"] for c in chunks] == ["slow", "new", "giant"]
    assert not book.holds(rows[1]) and book.standing_holds(rows[1]) and not book.standing_holds(rows[2])
    # A lot timed without a peak is admitted on its area, as before.
    assert batch.need_gb(rows[1], book) == batch.need_gb(rows[1])
    # The run's own book wins where it holds the lot.
    book.record([{"TLID": "slow", "acres": 0.1, "seconds": 1.0, "peak_mb": None}])
    assert book.seconds(rows[1]) == 1.0 and not book.standing_holds(rows[1])


def test_a_lot_whose_area_moved_is_not_read_from_the_standing_lot_times(tmp_path) -> None:
    standing = _standing(tmp_path / "times.parquet", ("a", 1.0, 50.0))
    assert standing.seconds(_row("a", 1.01)) == 50.0
    assert standing.seconds(_row("a", 1.2)) is None and standing.seconds(_row("b", 1.0)) is None


def test_the_standing_lot_times_keep_what_another_run_folded_in_meanwhile(tmp_path) -> None:
    path = tmp_path / "times.parquet"
    mine = _standing(path, ("a", 1.0, 50.0), run="first")
    _standing(path, ("b", 0.2, 3.0), run="second")  # another run ends while this one runs
    assert mine.absorb({"a": (1.0, 70.0, None)}, run="first", at=5.0) == 2
    table = pd.read_parquet(path).set_index("TLID")
    assert list(table.columns) == ["acres", "seconds", "peak_mb", "run", "at", "peak_basis"]
    assert table.loc["a", "seconds"] == 70.0 and table.loc["a", "at"] == 5.0
    assert table.loc["b", "run"] == "second"
    assert not list(tmp_path.glob(".*.tmp"))


def test_a_run_folds_the_lots_it_timed_into_the_standing_lot_times(tmp_path, fake_screen) -> None:
    rows = _rows()
    plain, _, _ = _screen(rows, tmp_path, "plain")
    times = tmp_path / "times.parquet"
    first, _, done = _screen(rows, tmp_path, "first", cache=_cache(tmp_path), lot_times=times)
    assert done.standing_lots == 0 and done.meta()["lot_times"] == str(times)
    table = pd.read_parquet(times)
    assert set(table["TLID"]) == {r["TLID"] for r in rows}
    assert list(table.columns) == ["TLID", "acres", "seconds", "peak_mb", "run", "at", "peak_basis"]
    assert set(table["run"]) == {str((tmp_path / "first").resolve())}
    # A new run folder: its own book is empty, every lot is costed from the table,
    # and the answers are the same as a run with neither.
    again, _, later = _screen(rows, tmp_path, "again", cache=_cache(tmp_path / "new"), lot_times=times)
    assert later.booked_lots == 0 and later.standing_lots == len(rows)
    _same(first, plain)
    _same(again, plain)


def test_lots_the_cache_answers_are_not_folded_into_the_standing_lot_times(tmp_path, fake_screen) -> None:
    # A resumed run reads them in no time; their time is the one that screened them.
    rows = _rows()
    times, cache = tmp_path / "times.parquet", _cache(tmp_path)
    _screen(rows, tmp_path, "first", cache=cache, lot_times=times)
    before = pd.read_parquet(times)
    _, _, again = _screen(rows, tmp_path, "resumed", cache=cache, lot_times=times)
    assert again.cached_lots == len(rows) and again.computed_lots == 0
    pd.testing.assert_frame_equal(pd.read_parquet(times), before)


def test_a_new_runs_chunks_are_admitted_on_the_last_runs_peaks(tmp_path) -> None:
    # FOLLOWUPS 287: a 0.3-acre lot that peaked at 6 GB last time is admitted on
    # that (with the margin), not on the 1 GB its area suggests.
    standing = _standing(tmp_path / "times.parquet", ("hungry", 0.3, 40.0, 6144.0), ("plain", 0.3, 2.0, 900.0))
    book = batch.LotBook.open(tmp_path / "run" / "book.parquet", standing=standing)
    hungry, plain = _row("hungry", 0.3), _row("plain", 0.3)
    assert batch.need_gb(hungry) < 1.5
    assert batch.need_gb(hungry, book) == pytest.approx(6.0 * batch.STANDING_PEAK_MARGIN)
    assert batch.need_gb(plain, book) == pytest.approx(900.0 / 1024 * batch.STANDING_PEAK_MARGIN)
    assert batch.make_chunk(0, [0, 1], [plain, hungry], book).need == pytest.approx(6.0 * batch.STANDING_PEAK_MARGIN)
    # The run's own peak wins, without the margin, once it has one.
    book.record([{"TLID": "hungry", "acres": 0.3, "seconds": 41.0, "peak_mb": 5120.0}])
    assert batch.need_gb(hungry, book) == pytest.approx(5.0)
    # A lot whose area moved is a new lot.
    assert batch.need_gb(_row("hungry", 0.5), book.standing and batch.LotBook(None, standing=standing)) == (
        batch.need_gb(_row("hungry", 0.5)))


def test_a_lot_timed_without_a_peak_keeps_the_one_it_had(tmp_path) -> None:
    path = tmp_path / "times.parquet"
    _standing(path, ("a", 1.0, 50.0, 3000.0))
    again = _standing(path, ("a", 1.0, 60.0), ("b", 0.2, 1.0))
    assert again.entries["a"] == (1.0, 60.0, 3000.0) and again.entries["b"] == (0.2, 1.0, None)
    moved = _standing(path, ("a", 2.0, 80.0))  # its area moved: the old peak is not its
    assert moved.entries["a"] == (2.0, 80.0, None)


def test_a_table_written_before_peaks_were_kept_reads_as_holding_none(tmp_path) -> None:
    path = tmp_path / "times.parquet"
    pd.DataFrame({"TLID": ["a"], "acres": [1.0], "seconds": [5.0], "run": ["rel19"], "at": [0.0]}).to_parquet(path)
    old = batch.LotTimes.open(path)
    assert old.entries["a"] == (1.0, 5.0, None) and old.peak_gb(_row("a", 1.0)) is None
    old.absorb({"b": (0.1, 1.0, 800.0)}, run="rel20")
    assert batch.LotTimes.open(path).entries == {"a": (1.0, 5.0, None), "b": (0.1, 1.0, 800.0)}


def test_the_standing_lot_times_are_named_by_the_run_or_the_environment(tmp_path, monkeypatch) -> None:
    assert batch.lot_times_path(None) is None
    monkeypatch.setenv(batch.LOT_TIMES_ENV, str(tmp_path / "env.parquet"))
    assert batch.lot_times_path(None) == tmp_path / "env.parquet"
    assert batch.lot_times_path(tmp_path / "given.parquet") == tmp_path / "given.parquet"


# --- which chunk starts next -------------------------------------------------------


def _chunk(n: int, need: float, solo: bool = False) -> batch.Chunk:
    return batch.Chunk(n, [(n, {})], need, solo)


def _simulate(needs, *, slots, total, solo=(), ticks=None, idle=0.5, grows=1):
    """Run chunks through :func:`batch.choose` on a machine of ``total`` GB.

    An idle worker holds ``idle`` GB; a busy one holds ``idle`` until
    ``grows`` ticks after its chunk started, then the chunk's whole need --
    so a chunk is admitted before it has grown, the case the growth held
    for chunks in flight is for. A chunk runs ``ticks[i]`` ticks (2).
    Returns the start order, the most workers busy at once, and the most
    memory the busy chunks' needs and the idle workers came to while more
    than one chunk ran.
    """
    ticks = ticks or [2] * len(needs)
    waiting = [_chunk(i, need, i in solo) for i, need in enumerate(needs)]
    busy: dict[int, tuple[batch.Chunk, int]] = {}
    started: list[int] = []
    most_busy, most_memory, t = 0, 0.0, 0
    while waiting or busy:
        for slot, (c, start) in list(busy.items()):
            if t >= start + ticks[c.n]:
                del busy[slot]
        held = {slot: (c.need if t >= start + grows else idle) for slot, (c, start) in busy.items()}
        while waiting and len(busy) < slots:
            free = total - sum(held.values()) - idle * (slots - len(busy))
            running = [batch.InFlight(c.need, held[s], c.heavy, c.solo) for s, (c, _) in busy.items()]
            k = batch.choose(waiting, running, free_gb=free, idle_gb=idle)
            if k is None:
                break
            c = waiting.pop(k)
            slot = next(s for s in range(slots) if s not in busy)
            busy[slot] = (c, t)
            held[slot] = idle
            started.append(c.n)
        most_busy = max(most_busy, len(busy))
        if len(busy) > 1:
            most_memory = max(most_memory, sum(c.need for c, _ in busy.values()) + idle * (slots - len(busy)))
        t += 1
    return started, most_busy, most_memory


def test_every_chunk_starts_once_and_no_more_than_the_workers_at_once() -> None:
    started, most_busy, _ = _simulate([0.8] * 30, slots=4, total=64.0)
    assert sorted(started) == list(range(30)) and most_busy == 4


def test_chunks_in_flight_stay_inside_the_machine_even_before_they_grow() -> None:
    needs = [6.0, 5.0, 4.0, 3.0, 2.5, *[0.9] * 12]
    for grows in (0, 1, 3):
        _, _, most_memory = _simulate(needs, slots=5, total=14.0, grows=grows)
        assert most_memory <= 14.0 - batch.RESERVE_GB


def test_a_chunk_bigger_than_the_machine_still_runs_alone() -> None:
    started, _, most_memory = _simulate([20.0, 3.0, 0.8, 0.8], slots=3, total=12.0)
    assert sorted(started) == [0, 1, 2, 3] and most_memory <= 12.0 - batch.RESERVE_GB


def test_a_heavy_chunk_that_must_wait_holds_back_the_heavy_chunks_behind_it() -> None:
    # 0 starts; 1 does not fit beside it and waits; 2 would fit beside 0 but
    # must not jump the queue, or 1 is starved to the end of the run
    started, _, _ = _simulate([3.0, 7.0, 2.5], slots=3, total=12.0)
    assert started == [0, 1, 2]


def _timed(n: int, need: float, seconds: float, solo: bool = False) -> batch.Chunk:
    return batch.Chunk(n, [(n, {})], need, solo, [need], [seconds])


def test_a_heavy_chunk_that_does_not_put_off_the_one_that_waits_passes_it() -> None:
    # FOLLOWUPS 320: 20 GB free, a giant 1,000 s from its end and a short chunk 100 s from its own,
    # each at its peak; 18 GB waits for the short one.
    giant = batch.InFlight(6.0, 6.0, True, left_s=1000.0)
    short = batch.InFlight(3.0, 3.0, True, left_s=100.0)
    waits = _timed(0, 21.0, 300.0)
    at = dict(free_gb=22.0, idle_gb=1.0)
    assert batch.choose([waits, _timed(1, 3.0, 90.0)], [giant, short], **at) == 1  # done by then
    assert batch.choose([waits, _timed(1, 3.0, 900.0)], [giant, short], **at) is None  # in its way then
    # one that never fits beside the giant waits for it, whatever runs meanwhile
    assert batch.choose([_timed(0, 26.0, 300.0), _timed(1, 3.0, 900.0)], [giant, short], **at) == 1
    # a chunk whose time is not known, waiting or in flight, holds back as before
    assert batch.choose([waits, _chunk(1, 3.0)], [giant, short], **at) is None
    assert batch.choose([waits, _timed(1, 3.0, 90.0)], [giant, replace(short, left_s=None)], **at) is None


def test_a_lot_to_run_alone_holds_back_only_the_chunks_that_outlast_the_heavy_ones() -> None:
    giant = batch.InFlight(6.0, 6.0, True, left_s=1000.0)
    alone = _timed(0, 3.0, 300.0, solo=True)
    assert batch.choose([alone, _timed(1, 3.0, 900.0)], [giant], free_gb=60.0) == 1
    assert batch.choose([alone, _timed(1, 3.0, 1100.0)], [giant], free_gb=60.0) is None


def test_how_long_a_chunk_has_left() -> None:
    chunk = batch.Chunk(0, [(i, {}) for i in range(3)], 1.0, costs=[100.0, 20.0, 5.0])
    assert chunk.seconds_left() == 125.0
    assert chunk.seconds_left(1, since=10.0) == 15.0
    assert chunk.seconds_left(2, since=400.0) == 100.0  # outran its booking: a quarter as long again
    assert _chunk(0, 1.0).seconds_left() is None


def test_lots_are_dealt_with_lots_of_their_own_memory() -> None:
    rows = [_row(f"s{k}", 0.1) for k in range(60)] + [_row("big", 0.1), _row("mid", 0.1), _row("giant", 0.1)]
    book = batch.LotBook(None, {r["TLID"]: (0.1, 10.0, 1024.0) for r in rows})
    book.entries["big"] = (0.1, 30.0, 6 * 1024.0)
    book.entries["mid"] = (0.1, 40.0, 2.2 * 1024)
    book.entries["giant"] = (0.1, 5000.0, 1024.0)
    dealt = [[rows[i]["TLID"] for i in c] for c in batch.plan(rows, processes=1, chunk_size=50, book=book, by_need=True)]
    assert dealt[:3] == [["giant"], ["big"], ["mid"]]
    assert sorted(sum(dealt, [])) == sorted(r["TLID"] for r in rows)
    assert [len(c) for c in dealt[3:]] == [50, 10]
    # a run on one machine deals them as it did, costliest first
    plain = batch.plan(rows, processes=1, chunk_size=50, book=book)
    assert [rows[i]["TLID"] for i in sum(plain, [])][:3] == ["giant", "mid", "big"]


def test_light_chunks_pass_a_heavy_chunk_that_waits_for_memory() -> None:
    started, _, _ = _simulate([6.0, 6.0, 0.8, 0.8, 0.8], slots=3, total=12.0, ticks=[4, 4, 1, 1, 1])
    assert started.index(1) > started.index(2)


def test_a_solo_chunk_runs_with_no_other_heavy_chunk_beside_it() -> None:
    needs = [2.5, 2.5, 3.0, 2.5, 0.8, 0.8, 0.8]
    ticks = [2, 2, 3, 2, 1, 1, 1]
    started, _, _ = _simulate(needs, slots=4, total=64.0, solo={2}, ticks=ticks)
    # 0 and 1 start, 2 waits for them and holds back 3; light ones go on
    assert started.index(2) > started.index(1) and started.index(3) > started.index(2)
    waiting = [_chunk(3, 2.5), _chunk(4, 0.8)]
    assert batch.choose(waiting, [batch.InFlight(3.0, 3.0, True, True)], free_gb=60.0) == 1


def test_a_chunks_hungriest_lot_runs_first_and_equal_needs_keep_their_order(tmp_path) -> None:
    rows = [_row("a", 0.1), _row("b", 5.0), _row("c", 0.1), _row("d", 1.0)]
    chunk = batch.make_chunk(7, [0, 1, 2, 3], rows)
    assert [r["TLID"] for _, r in chunk.items] == ["b", "d", "a", "c"]
    assert chunk.need == chunk.needs[0] == batch.need_gb(rows[1])
    assert chunk.needs == sorted(chunk.needs, reverse=True)
    # a small lot that once reached 3 GB goes before a 5-acre lot the book lacks
    book = _book(tmp_path, ("a", 0.1, 1.0, 3072.0))
    assert [r["TLID"] for _, r in batch.make_chunk(0, [0, 1], rows, book).items] == ["a", "b"]


def test_a_chunk_in_flight_is_held_only_to_the_lots_it_has_left() -> None:
    chunk = batch.Chunk(0, [(i, {}) for i in range(3)], 6.0, needs=[6.0, 1.0, 0.9])
    assert [chunk.left(k).need for k in range(4)] == [6.0, 1.0, 0.9, 0.0]
    assert chunk.left(0).heavy and not chunk.left(1).heavy
    waiting = [_chunk(1, 6.0)]
    # its worker holds 1 GB: while its 6 GB lot runs, 5 GB more of the 9 free is spoken for
    assert batch.choose(waiting, [replace(chunk.left(0), rss=1.0)], free_gb=9.0, idle_gb=0.5) is None
    assert batch.choose(waiting, [replace(chunk.left(1), rss=1.0)], free_gb=9.0, idle_gb=0.5) == 0
    solo = batch.Chunk(0, [(0, {})], 4.0, solo=True, needs=[4.0])
    assert solo.left(0).solo and solo.left(0).heavy


def test_memory_a_chunk_in_flight_has_yet_to_reach_is_held_for_it() -> None:
    running = [batch.InFlight(need=10.0, rss=1.0, heavy=True)]
    # free 20, less the 9 GB the running chunk may still take, less the reserve
    # for one heavy chunk in flight (2 GB): 9 GB of room
    assert batch.reserve_for(running) == 2.0
    assert batch.choose([_chunk(0, 9.5)], running, free_gb=20.0, idle_gb=0.5) == 0
    assert batch.choose([_chunk(0, 10.0)], running, free_gb=20.0, idle_gb=0.5) is None
    assert batch.choose([_chunk(0, 9.5)], running, free_gb=20.0, idle_gb=0.5, reserve_gb=3.0) is None


def test_one_worker_takes_the_chunks_in_their_order() -> None:
    started, _, _ = _simulate([5.0, 0.8, 2.5, 0.9], slots=1, total=64.0)
    assert started == [0, 1, 2, 3]


def test_unknown_free_memory_leaves_only_the_workers_as_the_limit() -> None:
    running = [batch.InFlight(50.0, 1.0, True)]
    assert batch.choose([_chunk(0, 40.0)], running, free_gb=None) == 0
    assert batch.choose([], running, free_gb=None) is None


# --- the tail: the reserve, idle workers retired, why a chunk is held (FOLLOWUPS 244) ---


def test_the_reserve_is_small_with_little_in_flight_and_grows_with_the_heavy_chunks() -> None:
    light = batch.InFlight(1.0, 1.0, False)
    heavy = batch.InFlight(5.0, 1.0, True)
    assert batch.reserve_for([]) == batch.RESERVE_FLOOR_GB
    assert batch.reserve_for([light] * 10) == batch.RESERVE_FLOOR_GB
    assert batch.reserve_for([heavy]) == batch.RESERVE_FLOOR_GB + batch.RESERVE_PER_HEAVY_GB
    assert batch.reserve_for([heavy] * 16) == batch.RESERVE_GB


def test_one_heavy_chunk_in_flight_no_longer_holds_the_next_back_with_room_free() -> None:
    # one heavy chunk at its 4 GB peak, 5 GB free: a 3.5 GB chunk on a 1 GB
    # idle worker adds 2.5 GB, which the old 3 GB reserve refused
    running = [batch.InFlight(4.0, 4.0, True)]
    assert batch.choose([_chunk(0, 3.5)], running, free_gb=5.0, idle_gb=1.0) == 0
    assert batch.choose([_chunk(0, 3.5)], running, free_gb=5.0, idle_gb=1.0, reserve_gb=batch.RESERVE_GB) is None


@dataclass
class _Fake:
    """A worker as :func:`batch.dispatch` sees it."""

    pid: int | None = 1
    chunk: batch.Chunk | None = None
    done: list = field(default_factory=list)
    rss: float = 1.0
    idle_since: float | None = 0.0


def test_a_book_from_before_the_own_memory_basis_keeps_its_seconds_not_its_peaks(tmp_path) -> None:
    path = tmp_path / "book.parquet"
    pd.DataFrame({"TLID": ["a"], "acres": [2.0], "seconds": [50.0], "peak_mb": [11_000.0]}).to_parquet(path)
    old = batch.LotBook.open(path)
    assert old.seconds(_row("a", 2.0)) == 50.0 and old.peak_gb(_row("a", 2.0)) is None
    old.record([{"TLID": "b", "acres": 1.0, "seconds": 9.0, "peak_mb": 1536.0}])
    old.save()
    again = batch.LotBook.open(path)
    assert again.peak_gb(_row("b", 1.0)) == 1.5 and again.peak_gb(_row("a", 2.0)) is None


def test_a_lot_on_a_worker_holding_the_parents_freed_pages_books_its_seconds_not_its_peak(
    tmp_path, monkeypatch
) -> None:
    # FOLLOWUPS 244 review: the parent let 10 GB of rows go; the last worker
    # forked with them now holds them alone, so its own memory reads 10 GB
    # more than any lot of its used. Fake readings: 11.5 GB resident,
    # 0.5 GB still shared, 10 GB shared when it was ready.
    monkeypatch.setattr(quadfit, "_work_chunk", lambda rows: _fake_records(rows[0]))
    monkeypatch.setattr(batch, "_reset_peak", lambda: True)
    monkeypatch.setattr(batch, "_peak_mb", lambda: 12_000.0)
    monkeypatch.setattr(batch, "_rss_mb", lambda pid="self": 11_500.0)
    monkeypatch.setattr(batch, "_FRESH_MB", None)
    _, timing = batch.screen_one(0, _row("a", 2.0), shared_mb=500.0, shared_drop_mb=9_500.0)
    assert timing["shared_drop_mb"] == 9_500.0 and timing["peak_mb"] == 11_500.0
    book = batch.LotBook(tmp_path / "book.parquet")
    book.record([timing])
    assert book.seconds(_row("a", 2.0)) == timing["seconds"] and book.peak_gb(_row("a", 2.0)) is None
    # a peak booked before stays; a worker whose shared part barely moved books its peak
    book.record([{**timing, "TLID": "b", "peak_mb": 1_536.0, "shared_drop_mb": 0.0}])
    book.record([{**timing, "TLID": "b"}])
    assert book.peak_gb(_row("b", 2.0)) == 1.5
    book.record([{**timing, "TLID": "c", "peak_mb": 3_072.0, "shared_drop_mb": 300.0}])
    assert book.peak_gb(_row("c", 2.0)) == 3.0
    # and the parent weighs that worker at what it holds of its own: 1 GB, not 11
    assert batch.own_gb(11_500.0, 0.5, 10.0) < 1.5
    assert batch.own_gb(2_048.0, 0.5, 0.5) == pytest.approx(1.5)
    assert batch.own_gb(None, 0.0, 0.0) == 0.0


def test_the_run_guard_stops_a_run_whose_inputs_or_code_moved(tmp_path) -> None:
    package = tmp_path / "flats"
    (package / "config").mkdir(parents=True)
    (package / "tests").mkdir()
    (package / "__pycache__").mkdir()
    (package / "config" / "rules.yaml").write_text("a: 1", encoding="utf-8")
    roads = tmp_path / "roads.parquet"
    roads.write_bytes(b"one")
    guard = batch.RunGuard({"roads": roads, "dem": None}, package=package)
    guard()
    # what a worker writes as it imports, and the tests, are not what it reads
    (package / "__pycache__" / "x.cpython-313.pyc").write_bytes(b"x")
    (package / "tests" / "test_x.py").write_text("x", encoding="utf-8")
    guard()
    roads.write_bytes(b"two!")
    with pytest.raises(RuntimeError, match="roads changed since the run began.*re-launch"):
        guard()
    guard = batch.RunGuard({"roads": roads}, package=package)
    (package / "config" / "rules.yaml").write_text("a: 22", encoding="utf-8")
    with pytest.raises(RuntimeError, match="flats code and config changed"):
        guard()


def test_the_rel16_stall_retires_the_idle_workers_and_the_heavy_tail_runs_side_by_side() -> None:
    # 2026-12-04 on 137: the parent 10 GB, one heavy chunk at its peak,
    # fifteen idle workers at 1 GB each, 3 GB free: nothing could start
    tail = [_chunk(n, 3.0) for n in range(21)]
    busy = _Fake(chunk=tail.pop(0), rss=4.0, idle_since=None)
    idle = [_Fake(rss=1.0, idle_since=0.0) for _ in range(15)]
    workers = [busy, *idle]
    # held, but not long enough yet to retire anyone
    starts, retire, hold = batch.dispatch(tail, workers, free_gb=3.0, processes=16, now=10.0)
    assert starts == [] and retire == [] and hold.why == "memory" and hold.n == 1
    assert hold.words().startswith("held: next chunk needs 4.0 GB, 3.0 GB free, 1 in flight")
    starts, retire, hold = batch.dispatch(
        tail, workers, free_gb=3.0, processes=16, now=batch.RETIRE_AFTER_SECONDS
    )
    assert starts == [] and retire == idle and len(tail) == 20
    # their memory is the machine's again; new workers are spawned for the
    # chunks it has room for, each weighed whole (its own baseline included)
    starts, retire, hold = batch.dispatch(tail, [busy], free_gb=18.0, processes=16, now=61.0)
    assert [w for w, _ in starts] == [None] * 5 and [c.n for _, c in starts] == [1, 2, 3, 4, 5]
    assert sum(c.need for _, c in starts) <= 18.0 - batch.RESERVE_GB
    assert retire == [] and hold.n == 6 and len(tail) == 15


def test_a_busy_or_unheld_pool_retires_no_one() -> None:
    idle = _Fake(rss=1.0, idle_since=0.0)
    # every waiting chunk starts: nothing is held
    starts, retire, hold = batch.dispatch([_chunk(0, 0.8)], [idle], free_gb=20.0, processes=1, now=1e6)
    assert len(starts) == 1 and retire == [] and hold is None
    # nothing waits: an idle worker is not retired either
    assert batch.dispatch([], [_Fake(idle_since=0.0)], free_gb=0.0, processes=2, now=1e6)[1] == []
    # a worker still setting up is not idle
    busy = _Fake(chunk=_chunk(9, 6.0), rss=6.0, idle_since=None)
    setting_up = _Fake(pid=None, idle_since=None)
    _, retire, hold = batch.dispatch([_chunk(0, 6.0)], [busy, setting_up], free_gb=1.0, processes=2, now=1e6)
    assert retire == [] and hold is None


def _pool(needs, *, total, parent, processes, idle=1.0, length=3, retire_after=0.0, init=1):
    """Run chunks through :func:`batch.dispatch` on a machine of ``total``
    GB whose parent holds ``parent`` GB: an idle worker holds ``idle`` GB, a
    busy one its chunk's whole need; a new worker is ready ``init`` ticks
    after it is spawned and a chunk takes ``length`` ticks. Returns the tick
    the last chunk ended, the most chunks running at once, and the most
    memory the machine was asked for (a worker setting up counted at its
    chunk's need)."""
    waiting = [_chunk(i, n) for i, n in enumerate(needs)]
    workers = [_Fake(rss=idle, idle_since=0.0) for _ in range(processes)]
    ends: dict[int, int] = {}
    ready_at: dict[int, int] = {}
    t = most_busy = 0
    most_memory = 0.0
    while waiting or any(w.chunk is not None for w in workers):
        for w in workers:
            if w.pid is None and ready_at[id(w)] <= t:
                w.pid = 1
                if w.chunk is not None:
                    ends[id(w)], w.rss = t + length, w.chunk.need
            elif w.chunk is not None and w.pid is not None and ends[id(w)] <= t:
                w.chunk, w.rss, w.idle_since = None, idle, t
        free = total - parent - sum(w.rss for w in workers)
        starts, retire, _ = batch.dispatch(
            waiting, workers, free_gb=free, processes=processes, now=t, retire_after=retire_after
        )
        for w, chunk in starts:
            if w is None:
                w = _Fake(pid=None, rss=0.0, idle_since=None)
                workers.append(w)
                ready_at[id(w)] = t + init
            w.chunk, w.idle_since = chunk, None
            if w.pid is not None:
                ends[id(w)], w.rss = t + length, chunk.need
        for w in retire:
            workers.remove(w)
        most_busy = max(most_busy, sum(1 for w in workers if w.chunk is not None and w.pid is not None))
        asked = parent + sum(w.rss for w in workers) + sum(w.chunk.need for w in workers if w.pid is None)
        most_memory = max(most_memory, asked)
        t += 1
    return t, most_busy, most_memory


def test_the_heavy_tail_no_longer_runs_one_chunk_at_a_time(monkeypatch) -> None:
    tail = [3.0] * 21
    shape = {"total": 32.0, "parent": 10.0, "processes": 16}
    with monkeypatch.context() as m:  # as before: a flat 3 GB reserve, idle workers kept
        m.setattr(batch, "RESERVE_FLOOR_GB", batch.RESERVE_GB)
        m.setattr(batch, "RESERVE_PER_HEAVY_GB", 0.0)
        before, before_busy, _ = _pool(tail, **shape, retire_after=math.inf)
    assert before_busy == 1 and before >= 21 * 3
    after, after_busy, most_memory = _pool(tail, **shape)
    assert after_busy >= 5 and after * 3 <= before
    assert most_memory <= 32.0 - batch.RESERVE_FLOOR_GB


def test_why_a_chunk_is_held_is_said_once_each_time_it_changes() -> None:
    said = batch.HoldLog()
    hold = batch.Hold(3, "memory", 1, add=2.0, growth=0.5, reserve=2.0, free=3.0)
    assert said.note(hold) == (
        "bridge: held: next chunk needs 4.5 GB, 3.0 GB free, 1 in flight "
        "(its lots 2.0 GB, 0.5 GB the chunks in flight may still take, 2.0 GB reserve)"
    )
    assert said.note(replace(hold, free=2.5)) is None  # free memory moves every second
    assert said.note(replace(hold, in_flight=2)) is not None
    assert said.note(None) is None
    assert said.note(replace(hold, in_flight=2)) is not None


def test_a_hold_names_a_lot_waiting_to_run_alone() -> None:
    heavy = batch.InFlight(3.0, 3.0, True)
    k, hold = batch._pick([_chunk(0, 3.0, solo=True), _chunk(1, 3.0)], [heavy], free_gb=60.0)
    assert k is None and hold.why == "solo" and hold.n == 0 and "run alone" in hold.words()
    k, hold = batch._pick([_chunk(1, 3.0)], [replace(heavy, solo=True)], free_gb=60.0)
    assert k is None and hold.why == "alone" and "runs alone" in hold.words()


def test_the_book_is_saved_as_each_chunk_finishes_not_only_at_the_end(tmp_path, monkeypatch) -> None:
    # 2026-12-04: a killed run kept no costs, and its relaunch costed none of
    # its lots from the book
    monkeypatch.setattr(batch, "BOOK_SAVE_SECONDS", 0.0)
    path = tmp_path / "cache" / "book.parquet"
    on_disk: list[int] = []

    def work_chunk(rows):
        on_disk.append(len(batch.LotBook.open(path).entries) if path.exists() else 0)
        return _fake_records(rows[0])

    monkeypatch.setattr(quadfit, "_work_chunk", work_chunk)
    rows = _rows()
    _screen(rows, tmp_path, "run", cache=_cache(tmp_path), chunk_size=2)
    # before each lot, every lot of the chunks before its own is on disk
    expected: list[int] = []
    for chunk in batch.plan(rows, processes=1, chunk_size=2):
        expected += [len(expected)] * len(chunk)
    assert on_disk == expected


def test_a_run_that_lets_go_of_its_rows_writes_the_same_records(tmp_path, monkeypatch) -> None:
    rows = _rows()
    calls: list[str] = []
    given: list = []

    def work_chunk(chunk):
        calls.append(chunk[0]["TLID"])
        if chunk[0]["TLID"] == "T99":  # the lots the cache answered were let go first
            assert given[: len(rows)] == [None] * len(rows)
        return _fake_records(chunk[0])

    monkeypatch.setattr(quadfit, "_work_chunk", work_chunk)

    def run(name, cache=None):
        parts = tmp_path / name / "parts"
        parts.mkdir(parents=True)
        return batch.screen_rows(
            given, parts, processes=1, chunk_size=2, init=lambda *a: None, initargs=(),
            cache=cache, log=lambda *a: None, release_rows=True,
        )[0]

    given[:] = list(rows)
    cache = _cache(tmp_path)
    _same(run("first", cache), _all_records(rows))
    assert given == [None] * len(rows)
    # a relaunch: every lot but the new one from the cache
    extra = _row("T99", 0.4, zone="R5")
    given[:] = [*rows, extra]
    calls.clear()
    _same(run("again", cache), _all_records([*rows, extra]))
    assert calls == ["T99"] and given == [None] * (len(rows) + 1)
    with pytest.raises(TypeError):
        batch.screen_rows(tuple(rows), tmp_path, processes=1, chunk_size=2, init=lambda *a: None,
                          initargs=(), release_rows=True)


# --- the cache keys ---------------------------------------------------------------


def test_a_row_digest_reads_values_not_their_order_or_container() -> None:
    a = {"TLID": "x", "lot_wkb": b"\x01\x02", "v": 1.5, "arr": np.array([1, 2]), "n": None}
    b = {"n": None, "arr": [1, 2], "v": 1.5, "lot_wkb": b"\x01\x02", "TLID": "x"}
    assert batch.row_digest(a) == batch.row_digest(b)
    assert batch.row_digest({**a, "v": 1.5000000001}) != batch.row_digest(a)
    assert batch.row_digest({**a, "lot_wkb": b"\x01\x03"}) != batch.row_digest(a)
    assert batch.row_digest({**a, "v": np.float64(1.5)}) == batch.row_digest(a)
    assert batch.row_digest({**a, "v": math.nan}) == batch.row_digest({**a, "v": float("nan")})


def _package(tmp_path: Path) -> Path:
    pkg = tmp_path / "flats"
    (pkg / "config").mkdir(parents=True)
    (pkg / "tests").mkdir()
    (pkg / "screen.py").write_text("X = 1\n", encoding="utf-8")
    (pkg / "config" / "rules.yaml").write_text("a: 1\n", encoding="utf-8")
    (pkg / "tests" / "test_x.py").write_text("", encoding="utf-8")
    return pkg


def test_the_run_key_changes_with_the_code_and_config_but_not_the_tests(tmp_path) -> None:
    pkg = _package(tmp_path)
    key = lambda: batch.run_key(step_deg=1.0, inputs={}, package=pkg)  # noqa: E731
    first = key()
    assert key() == first
    (pkg / "tests" / "test_x.py").write_text("assert True\n", encoding="utf-8")
    assert key() == first
    (pkg / "config" / "rules.yaml").write_text("a: 2\n", encoding="utf-8")
    second = key()
    assert second["code"] != first["code"]
    (pkg / "screen.py").write_text("X = 2\n", encoding="utf-8")
    assert key()["code"] != second["code"]
    assert batch.run_key(step_deg=0.5, inputs={}, package=pkg) != key()


def test_the_run_key_changes_with_any_file_in_an_input(tmp_path) -> None:
    pkg = _package(tmp_path)
    snap = tmp_path / "snapshot"
    snap.mkdir()
    (snap / "streets.geojson").write_text("{}", encoding="utf-8")
    key = lambda: batch.run_key(step_deg=1.0, inputs={"sources": snap}, package=pkg)  # noqa: E731
    first = key()
    assert key() == first
    (snap / "curbs.geojson").write_text("{}", encoding="utf-8")
    second = key()
    assert second != first
    (snap / "streets.geojson").write_text('{"a": 1}', encoding="utf-8")
    assert key() != second
    st = (snap / "curbs.geojson").stat()
    third = key()
    os.utime(snap / "curbs.geojson", ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    assert key() != third


# --- one run, cached and not --------------------------------------------------------


def _fake_records(row) -> list[dict]:
    """A lot's records from the fake screen: they depend on the row alone,
    with the shapes the real one writes -- two designs, a number that is
    sometimes None, an int, a string."""
    acres = row["area_sqft"] / ACRE
    return [
        {
            "TLID": row["TLID"],
            "design": design,
            "fit_slack_ft": None if acres < 0.15 else round(acres * 3.5, 6),
            "stalls_seated": int(acres * 10) if acres >= 0.2 else None,
            "colour": "green" if acres > 0.3 else "red",
            "fits": acres > 0.12,
        }
        for design in ("pod56", "pod80")
    ]


@pytest.fixture
def fake_screen(monkeypatch):
    """The worker's screen replaced by :func:`_fake_records`; returns the
    TLIDs it screened, in order."""
    calls: list[str] = []

    def work_chunk(rows):
        out = []
        for row in rows:
            calls.append(row["TLID"])
            out.extend(_fake_records(row))
        return out

    monkeypatch.setattr(quadfit, "_work_chunk", work_chunk)
    return calls


def _rows() -> list[dict]:
    acres = [0.11, 0.5, 12.0, 0.14, 0.2, 0.31, 3.0, 0.12, 0.25, 0.18, 7.5, 0.13]
    return [_row(f"T{i:02d}", a, zone="R5") for i, a in enumerate(acres)]


def _screen(rows, tmp_path: Path, name: str, cache=None, chunk_size=2, lot_times=None):
    parts = tmp_path / name / "parts"
    parts.mkdir(parents=True)
    frame, timings, done = batch.screen_rows(
        rows, parts, processes=1, chunk_size=chunk_size, init=lambda *a: None, initargs=(),
        cache=cache, log=lambda *a: None, lot_times=lot_times,
    )
    return frame, timings, done


def _cache(tmp_path: Path) -> batch.AnswerCache:
    return batch.AnswerCache(tmp_path / "cache", {"format": 1, "code": "abc", "step_deg": 1.0})


def _file_order(rows) -> pd.DataFrame:
    """What the bridge wrote before the batch: one chunk, lots in file order."""
    return pd.DataFrame.from_records(quadfit._work_chunk(rows))


def _written(frame: pd.DataFrame) -> pd.DataFrame:
    """The frame as ``lots.parquet`` holds it and every reader reads it.

    In memory a missing number is None in one chunk's frame and NaN in
    another's, as it always was; the file holds a null either way.
    """
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False)
    buf.seek(0)
    return pd.read_parquet(buf)


def _same(a: pd.DataFrame, b: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(_written(a), _written(b))


def test_the_records_come_out_in_file_order_whatever_order_they_ran(tmp_path, fake_screen) -> None:
    rows = _rows()
    want = _file_order(rows)
    fake_screen.clear()
    frame, timings, done = _screen(rows, tmp_path, "run")
    assert fake_screen[:2] == ["T02", "T10"]  # the 12- and 7.5-acre lots ran first
    assert list(frame["TLID"]) == [r["TLID"] for r in rows for _ in range(2)]
    _same(frame, want)
    assert len(timings) == len(rows) and set(timings["TLID"]) == {r["TLID"] for r in rows}
    assert done.computed_lots == len(rows) and done.cached_lots == 0


def test_a_cached_run_is_the_uncached_run(tmp_path, fake_screen) -> None:
    rows = _rows()
    plain, _, _ = _screen(rows, tmp_path, "plain")
    cache = _cache(tmp_path)
    first, _, _ = _screen(rows, tmp_path, "first", cache=cache)
    fake_screen.clear()
    again, timings, done = _screen(rows, tmp_path, "again", cache=cache)
    assert fake_screen == [] and done.cached_lots == len(rows) and len(timings) == 0
    _same(first, plain)
    _same(again, plain)


def test_part_from_the_cache_and_part_screened_is_the_uncached_run(tmp_path, fake_screen) -> None:
    rows = _rows()
    plain, _, _ = _screen(rows, tmp_path, "plain", chunk_size=5)
    cache = _cache(tmp_path)
    _screen(rows[::3], tmp_path, "some", cache=cache)
    fake_screen.clear()
    mixed, _, done = _screen(rows, tmp_path, "mixed", cache=cache, chunk_size=3)
    assert done.cached_lots == len(rows[::3])
    assert sorted(fake_screen) == sorted(r["TLID"] for i, r in enumerate(rows) if i % 3)
    _same(mixed, plain)


def test_a_changed_row_is_screened_again(tmp_path, fake_screen) -> None:
    rows = _rows()
    cache = _cache(tmp_path)
    _screen(rows, tmp_path, "first", cache=cache)
    moved = [dict(r) for r in rows]
    moved[4]["zone"] = "R2.5"
    fake_screen.clear()
    _, _, done = _screen(moved, tmp_path, "again", cache=cache)
    assert fake_screen == ["T04"] and done.cached_lots == len(rows) - 1


def test_a_cache_under_another_run_key_holds_nothing(tmp_path, fake_screen) -> None:
    rows = _rows()
    _screen(rows, tmp_path, "first", cache=_cache(tmp_path))
    other = batch.AnswerCache(tmp_path / "cache", {"format": 1, "code": "abd", "step_deg": 1.0})
    fake_screen.clear()
    _, _, done = _screen(rows, tmp_path, "again", cache=other)
    assert done.cached_lots == 0 and len(fake_screen) == len(rows)


def test_a_lot_read_twice_comes_out_twice_cached_or_not(tmp_path, fake_screen) -> None:
    rows = _rows()
    twice = [*rows, dict(rows[1])]
    plain, _, _ = _screen(twice, tmp_path, "plain")
    cache = _cache(tmp_path)
    first, _, _ = _screen(twice, tmp_path, "first", cache=cache)
    again, _, _ = _screen(twice, tmp_path, "again", cache=cache)
    assert (plain["TLID"] == "T01").sum() == 4
    _same(first, plain)
    _same(again, plain)


def test_a_run_writes_each_chunk_to_the_cache_as_it_finishes(tmp_path, fake_screen) -> None:
    rows = _rows()
    cache = _cache(tmp_path)
    _, _, done = _screen(rows, tmp_path, "run", cache=cache)
    assert len(list(cache.where.glob("*.parquet"))) == done.chunks
    assert not list(cache.where.glob(".*.tmp"))
    assert (cache.where / "key.json").exists()


def test_prune_drops_the_caches_no_run_has_used(tmp_path) -> None:
    root = tmp_path / "cache"
    old = batch.AnswerCache(root, {"code": "old"}).where
    new = batch.AnswerCache(root, {"code": "new"}).where
    stale = time.time() - 30 * 86_400
    os.utime(old, (stale, stale))
    assert batch.prune(root, keep_days=14) == [old]
    assert new.exists() and not old.exists()




def test_the_book_beside_the_cache_outlives_a_change_of_code(tmp_path, fake_screen) -> None:
    rows = _rows()
    cache = _cache(tmp_path)
    _, _, first = _screen(rows, tmp_path, "first", cache=cache)
    assert first.booked_lots == 0
    book = batch.LotBook.open(tmp_path / "cache" / "book.parquet")
    assert all(book.holds(r) for r in rows)
    other = batch.AnswerCache(tmp_path / "cache", {"format": 1, "code": "abd", "step_deg": 1.0})
    _, _, again = _screen(rows, tmp_path, "again", cache=other)
    assert again.cached_lots == 0 and again.booked_lots == len(rows)
    assert again.meta()["booked_lots"] == len(rows) and again.meta()["worker_deaths"] == []
    stale = time.time() - 30 * 86_400
    os.utime(cache.where, (stale, stale))
    batch.prune(tmp_path / "cache", keep_days=14)
    assert (tmp_path / "cache" / "book.parquet").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a process's peak is read from /proc")
def test_a_lots_peak_is_its_own_not_the_worst_its_worker_saw(tmp_path, monkeypatch) -> None:
    if not batch._reset_peak():
        pytest.skip("this kernel will not reset a process's peak")

    def work_chunk(rows):
        if rows[0]["TLID"] == "big":
            block = b"\x01" * (300 * 2**20)
            assert block[-1] == 1
            del block
        return _fake_records(rows[0])

    monkeypatch.setattr(quadfit, "_work_chunk", work_chunk)
    _, timings, _ = _screen([_row("small", 0.1), _row("big", 5.0)], tmp_path, "run", chunk_size=1)
    peak = dict(zip(timings["TLID"], timings["peak_mb"]))
    assert list(timings["TLID"]) == ["big", "small"]
    assert peak["big"] >= peak["small"] + 200


# --- a worker killed mid-run --------------------------------------------------------


def _dying_init(where: str, deaths: int, tlid: str, error: str = "") -> None:
    """Worker setup in a real process: the fake screen, noting each lot it
    starts in ``where/screened``, except that the worker screening ``tlid``
    dies outright -- as the kernel's OOM killer ends one -- the first
    ``deaths`` times (counted in ``where/died``), or raises ``error``."""

    def work_chunk(rows):
        out = []
        for row in rows:
            # one file per lot started: two workers appending to one file on
            # Windows can lose a line (its O_APPEND is a seek, then a write)
            screened = Path(where) / "screened"
            screened.mkdir(exist_ok=True)
            (screened / f"{row['TLID']}.{os.getpid()}.{time.time_ns()}").write_text("", encoding="ascii")
            if row["TLID"] == tlid:
                if error:
                    raise ValueError(error)
                path = Path(where) / "died"
                died = int(path.read_text()) if path.exists() else 0
                if died < deaths:
                    path.write_text(str(died + 1))
                    os._exit(9)
            out.extend(_fake_records(row))
        return out

    quadfit._work_chunk = work_chunk


def _screen_in_processes(rows, where: Path, deaths: int, tlid: str = "T05", cache=None, error: str = ""):
    parts = where / "parts"
    parts.mkdir(parents=True)
    said: list[str] = []
    got = batch.screen_rows(
        rows, parts, processes=2, chunk_size=2, init=_dying_init, initargs=(str(where), deaths, tlid, error),
        cache=cache, log=said.append,
    )
    return got, said


def _screened(where: Path) -> list[str]:
    return [p.name.split(".")[0] for p in (where / "screened").iterdir()]


def _all_records(rows) -> pd.DataFrame:
    return pd.DataFrame.from_records([r for row in rows for r in _fake_records(row)])


@pytest.fixture
def one_spawner_at_a_time(tmp_path_factory):
    """Let one xdist worker at a time start screening processes.

    Each of these tests launches two or more processes that import pandas and
    shapely. Run with ``-n auto`` beside the memory-hungry census tests, a
    dozen at once starve for memory and CPU; a test that overruns its timeout
    ends its whole xdist worker on Windows ("worker crashed"). The lock is an
    OS file lock, so one held by a dead worker is released with it.
    """
    path = tmp_path_factory.getbasetemp().parent / "spawn.lock"
    with open(path, "a+b") as handle:
        handle.seek(0)
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.5)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                handle.seek(0)
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_a_worker_killed_mid_lot_costs_that_lot_alone(tmp_path) -> None:
    # T05 is the second lot of its chunk, after T01: T01 is kept, not
    # screened again, and T05 runs again on a fresh worker
    rows = _rows()
    (frame, timings, done), said = _screen_in_processes(rows, tmp_path, deaths=1)
    assert (tmp_path / "died").read_text() == "1"
    screened = _screened(tmp_path)
    assert screened.count("T05") == 2
    assert all(screened.count(r["TLID"]) == 1 for r in rows if r["TLID"] != "T05")
    assert done.deaths == ["T05"] and done.meta()["worker_deaths"] == ["T05"]
    assert any("a worker died" in line and "T05" in line for line in said)
    _same(frame, _all_records(rows))
    assert sorted(timings["TLID"]) == sorted(r["TLID"] for r in rows)


@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_a_lot_that_kills_its_worker_again_stops_the_run_and_a_relaunch_resumes(tmp_path) -> None:
    # The smallest lot runs last, so the chunks before it are kept when it
    # stops the run: there is always something to resume from.
    rows = _rows()
    cache = _cache(tmp_path)
    with pytest.raises(RuntimeError, match="T00 at 0.1 acres killed its worker again.*re-launch"):
        _screen_in_processes(rows, tmp_path / "first", deaths=2, tlid="T00", cache=cache)
    (frame, _, done), _ = _screen_in_processes(rows, tmp_path / "again", deaths=0, tlid="T00", cache=cache)
    assert done.cached_lots >= 1 and done.computed_lots >= 1
    _same(frame, _all_records(rows))


@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_a_lot_that_fails_stops_the_run_naming_it(tmp_path) -> None:
    with pytest.raises(RuntimeError, match=r"lot T06 at 3\.0 acres failed in a worker(.|\n)*bad geometry"):
        _screen_in_processes(_rows(), tmp_path, deaths=0, tlid="T06", error="bad geometry")


@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_idle_workers_held_for_memory_are_retired_and_no_answer_moves(tmp_path, monkeypatch) -> None:
    # No memory free: with one chunk in flight nothing else fits, so the idle
    # worker is retired and the rest run one after another on the other.
    monkeypatch.setattr(batch, "available_gb", lambda: 0.0)
    monkeypatch.setattr(batch, "RETIRE_AFTER_SECONDS", 0.0)
    rows = _rows()[:6]
    parts = tmp_path / "parts"
    parts.mkdir()
    said: list[str] = []
    frame, _, done = batch.screen_rows(
        rows, parts, processes=2, chunk_size=2, init=_slow_init, initargs=(str(tmp_path), 1.0), log=said.append,
    )
    _same(frame, _all_records(rows))
    assert sorted(_screened(tmp_path)) == sorted(r["TLID"] for r in rows)
    assert done.retired >= 1 and done.meta()["workers_retired"] == done.retired
    assert any("idle worker(s) retired" in line for line in said)
    assert any(line.startswith("bridge: held: next chunk needs") for line in said)


def _slow_init(where: str, seconds: float) -> None:
    """:func:`_dying_init` with each lot taking ``seconds``, so the second
    worker is ready while the first still screens."""
    _dying_init(where, 0, "")
    fast = quadfit._work_chunk

    def work_chunk(rows):
        time.sleep(seconds)
        return fast(rows)

    quadfit._work_chunk = work_chunk


@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_a_worker_spawned_mid_run_first_checks_the_inputs_have_not_moved(tmp_path, monkeypatch) -> None:
    # No memory free until the idle worker is retired, then plenty: the
    # worker spawned then finds the inputs moved, and the run stops.
    said: list[str] = []
    checked: list[int] = []

    def moved() -> None:
        checked.append(1)
        raise RuntimeError("bridge: roads changed since the run began")

    monkeypatch.setattr(batch, "available_gb", lambda: 64.0 if any("retired" in x for x in said) else 0.0)
    monkeypatch.setattr(batch, "RETIRE_AFTER_SECONDS", 0.0)
    parts = tmp_path / "parts"
    parts.mkdir()
    with pytest.raises(RuntimeError, match="roads changed since the run began"):
        batch.screen_rows(
            _rows()[:6], parts, processes=2, chunk_size=2, init=_slow_init, initargs=(str(tmp_path), 1.0),
            log=said.append, guard=moved,
        )
    assert checked == [1]


def _note_oom_score(where: str) -> None:
    Path(where, f"oom_score_adj.{os.getpid()}").write_text(Path("/proc/self/oom_score_adj").read_text())
    _dying_init(where, 0, "")


@pytest.mark.timeout(900)
@pytest.mark.usefixtures("one_spawner_at_a_time")
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="oom_score_adj is Linux's")
def test_workers_offer_themselves_to_the_oom_killer_before_the_parent(tmp_path) -> None:
    parts = tmp_path / "parts"
    parts.mkdir()
    batch.screen_rows(
        _rows(), parts, processes=2, chunk_size=2, init=_note_oom_score, initargs=(str(tmp_path),),
        log=lambda *a: None,
    )
    noted = [p.read_text().strip() for p in tmp_path.glob("oom_score_adj.*")]
    assert noted and set(noted) == {"1000"}
    assert Path("/proc/self/oom_score_adj").read_text().strip() != "1000"


# --- the command as LXC 137 runs it --------------------------------------------------


@pytest.mark.timeout(1200)
@pytest.mark.usefixtures("one_spawner_at_a_time")
def test_the_command_screens_in_workers_set_up_by_the_module_that_screens(tmp_path) -> None:
    # `python -m flats.ingest.quadfit` runs the file as __main__, a second
    # copy of the module beside the flats.ingest.quadfit the workers screen
    # with. A run that set up __main__'s workers answered every lot with
    # KeyError 'rules' (the 2026-10-07 proof on 137); a test calling run()
    # in-process imports one copy only and never sees it.
    from flats.tests.dem import plane, write_dem
    from flats.tests.test_quadfit_bridge import X0, Y0, _stage_files, row

    s4, s5o = _stage_files(tmp_path, [row(), row(TLID="1S2E20AA  -15200")])
    pd.DataFrame(
        {"TLID": ["1S2E20AA  -15100", "1S2E20AA  -15200"], "triage": ["green", "red"],
         "binding_constraint": ["", "pod_no_fit"], "policy_exclusion": ["", ""]}
    ).to_csv(tmp_path / "lots_results.csv", index=False)
    pd.DataFrame(
        {"name": ["SE TEST ST"], "type": ["1500"], "ftype": ["ST"], "alley": [False],
         "wkb": [shapely.to_wkb(shapely.LineString([(X0 - 100, Y0 - 20), (X0 + 150, Y0 - 20)]))]}
    ).to_parquet(tmp_path / "s1_streets.parquet")
    pd.DataFrame({"TLID": pd.Series([], dtype=str), "wkb": pd.Series([], dtype=object)}).to_parquet(
        tmp_path / "s1_lots.parquet"
    )
    write_dem(tmp_path / "raw" / "dem" / "flat.tif", (X0 - 50, Y0 - 50, X0 + 200, Y0 + 200), plane(1.0))
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    for key in ("curbs_portland", "pave_width_portland", "road_width_multnomah", "street_width_wilsonville",
                "osm_land_use", "rlis_orca"):
        (snapshot / f"{key}.geojson").write_text('{"type": "FeatureCollection", "features": []}', encoding="utf-8")
    out = tmp_path / "bridge"

    def bridge(*more: str) -> dict:
        got = subprocess.run(
            [sys.executable, "-m", "flats.ingest.quadfit", "--s4", str(s4), "--s5o", str(s5o),
             "--results", str(tmp_path / "lots_results.csv"), "--out", str(out), "--processes", "2",
             "--chunk-size", "1", "--step-deg", "30", "--dem", str(tmp_path / "raw"), "--curbs", str(snapshot),
             "--institutional", str(snapshot), *more],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=600,
        )
        assert got.returncode == 0, got.stderr[-3000:]
        frame = pd.read_parquet(out / "lots.parquet")
        assert set(frame["TLID"]) == {"1S2E20AA  -15100", "1S2E20AA  -15200"}
        return json.loads((out / "meta.json").read_text(encoding="utf-8"))["batch"]

    # The command keeps its answers beside --out unasked, so launching it
    # again resumes (FOLLOWUPS 48); --no-cache screens afresh and keeps none.
    first = bridge()
    assert first["computed_lots"] == 2 and Path(first["cache"]).parent == tmp_path / "bridge_cache"
    assert bridge()["cached_lots"] == 2
    afresh = bridge("--no-cache")
    assert afresh["cache"] is None and afresh["computed_lots"] == 2


def test_a_heavy_lot_is_collected_before_the_next_is_booked(monkeypatch) -> None:
    """2026-12-26: the two lots after 1S102BD03800 were booked at its 12 GB."""
    swept = []
    monkeypatch.setattr(quadfit, "_work_chunk", lambda rows: _fake_records(rows[0]))
    monkeypatch.setattr(batch, "_reset_peak", lambda: True)
    monkeypatch.setattr(batch.gc, "collect", lambda: swept.append("collect"))
    monkeypatch.setattr(batch, "_trim", lambda: swept.append("trim"))
    monkeypatch.setattr(batch, "_rss_mb", lambda pid="self": 890.0)
    monkeypatch.setattr(batch, "_FRESH_MB", None)
    for peak, want in ((900.0, []), (1_000.0, ["trim"]), (12_000.0, ["collect", "trim"])):
        swept.clear()
        monkeypatch.setattr(batch, "_peak_mb", lambda peak=peak: peak)
        batch.screen_one(0, _row("a", 0.2))
        assert swept == want


# --- a lot's own memory (FOLLOWUPS 574) ---------------------------------------------


def test_a_lot_is_booked_at_its_own_memory_not_its_workers(monkeypatch) -> None:
    """rel37: lots of under a second were booked at 3.3 GB, for the lots before them had left 2.6."""
    holds = {"now": 1_000.0, "peak": 0.0}
    monkeypatch.setattr(quadfit, "_work_chunk", lambda rows: _fake_records(rows[0]))
    monkeypatch.setattr(batch, "_reset_peak", lambda: True)
    monkeypatch.setattr(batch, "_trim", lambda: None)
    monkeypatch.setattr(batch, "_rss_mb", lambda pid="self": holds["now"])
    monkeypatch.setattr(batch, "_peak_mb", lambda: holds["peak"])
    monkeypatch.setattr(batch, "_FRESH_MB", None)
    booked = []
    for now, peak in ((1_000.0, 1_300.0), (2_600.0, 2_650.0), (900.0, 1_200.0)):
        holds.update(now=now, peak=peak)
        booked.append(batch.screen_one(0, _row("a", 0.2))[1])
    # 300 more than the fresh worker held; 50 more; and a worker that shrank is taken as it is.
    assert [t["peak_mb"] for t in booked] == [1_300.0, 1_050.0, 1_200.0]
    assert [(t["held_mb"], t["fresh_mb"]) for t in booked] == [(1_000.0, 1_000.0), (2_600.0, 1_000.0), (900.0, 1_000.0)]


def test_a_peak_booked_with_its_workers_leavings_is_read_by_the_lots_seconds(tmp_path) -> None:
    path = tmp_path / "times.parquet"
    pd.DataFrame({
        "TLID": ["quick", "plain", "slow", "giant", "own"], "acres": 0.2, "seconds": [0.4, 0.4, 250.0, 900.0, 0.4],
        "peak_mb": [3_300.0, 1_100.0, 6_000.0, 6_000.0, 3_300.0], "run": "rel37", "at": 1.0,
        "peak_basis": [None, None, None, None, batch.LOT_BASIS],
    }).to_parquet(path)
    held = {t: p for t, (_, _, p) in batch.LotTimes.open(path).entries.items()}
    # A quick lot cannot have reached that; one booked below what it can is as booked, and so is a
    # giant's peak, whoever's it was, and a peak known to be the lot's own.
    assert held == {"quick": (batch.FRESH_GB + 0.3) * 1024, "plain": 1_100.0, "slow": (batch.FRESH_GB + 0.8) * 1024, "giant": 6_000.0, "own": 3_300.0}
    # Neither is heavy: two heavy ones filled a laptop.
    assert max(held["quick"], held["slow"]) * batch.STANDING_PEAK_MARGIN < batch.SMALL_GB * 1024
    # Another run's lots folded in: the table keeps what it held, and which peaks are the lots' own.
    batch.LotTimes.open(path).absorb({"new": (0.2, 0.4, 3_000.0), "quick": (0.2, 0.5, None)}, run="rel39")
    table = pd.read_parquet(path).set_index("TLID")
    assert table["peak_mb"].to_dict() == {"quick": 3_300.0, "plain": 1_100.0, "slow": 6_000.0, "giant": 6_000.0,
                                          "own": 3_300.0, "new": 3_000.0}
    assert set(table.index[table["peak_basis"] == batch.LOT_BASIS]) == {"own", "new"}


def test_a_worker_that_has_loaded_keeps_its_maps_out_of_the_collectors_walk(tmp_path) -> None:
    import subprocess
    import sys

    got = subprocess.run(
        [sys.executable, "-c", "import gc; from flats.ingest import batch; maps = [[] for _ in range(9)]; "
         "batch.settle(); print(gc.get_freeze_count() > 9)"],
        capture_output=True, text=True, check=True, cwd=Path(__file__).resolve().parents[2],
    )
    assert got.stdout.strip() == "True"


@pytest.mark.parametrize(("whole", "host_free", "free"), [
    (94.0, 6.0, 2.0),  # 137 on 2026-12-28: 17 GB free by its own word, the host nearly out
    (94.0, 3.0, 0.0),  # nothing starts beside what runs
    (94.0, 40.0, 17.0),  # room on the host: the container's own limit holds
    (42.0, 6.0, 17.0),  # a machine of its own (a laptop): its own word
    (None, 6.0, 17.0),
])
def test_a_container_has_no_more_free_than_its_host(tmp_path, monkeypatch, whole, host_free, free) -> None:
    pages = int(host_free * 2**30 / 4096)
    (tmp_path / "meminfo").write_text(f"MemTotal: {42 * 2**20} kB\nMemFree: 1 kB\nMemAvailable: {17 * 2**20} kB\n")
    (tmp_path / "vmstat").write_text(
        f"nr_free_pages {pages - 300}\nnr_active_file 100\nnr_inactive_file 100\nnr_slab_reclaimable 100\nnr_shmem 9\n")
    monkeypatch.setattr(batch, "_PROC", tmp_path)
    monkeypatch.setattr(batch, "_physical_gb", lambda: whole)
    monkeypatch.setattr(batch.os, "sysconf", lambda name: 4096, raising=False)
    assert batch.available_gb() == pytest.approx(free, abs=0.01)
    (tmp_path / "vmstat").unlink()  # a host that does not say: as before
    assert batch.available_gb() == 17.0
