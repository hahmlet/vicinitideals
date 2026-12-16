"""The machine pool's scheduling (FOLLOWUPS 65), on a fake pool.

The rules under test: every lot's answer is kept exactly once whichever
machine screened it; a machine that leaves costs only time; a worker death
splits its chunk and a lot that kills twice stops the run; a machine whose
stamp differs gets no work; a tail chunk is copied to an idle machine and the
two copies must agree; pool-only packages stay out of the answer cache key.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import pytest

from flats.ingest import batch, pool
from flats.ingest.pool import Event, Slot

STAMP = {"format": 1, "code": "c", "packages": "p", "python": "3.14", "inputs": {"dem": "d"}}


def answer(index: int, row: dict) -> list[dict]:
    return [{"TLID": row["TLID"], "design": "pod", "colour": "green" if index % 2 else "red", "_row": index}]


class FakePool:
    """Machines with slots, simulated time, scripted failures."""

    def __init__(self, machines: dict, *, die_once: set[int] = frozenset(), die_always: set[int] = frozenset(),
                 lose: tuple[str, float] | None = None, wrong: dict | None = None):
        self.machines = machines
        self.now = 0.0
        self.die_once = set(die_once)
        self.die_always = set(die_always)
        self.lose = lose
        self.lost_machines: set[str] = set()
        self.wrong = wrong or {}
        self.slots: dict[str, Slot] = {}
        self.fresh: list[Slot] = []
        self.work: dict[str, tuple[float, object]] = {}
        self.submitted: list[tuple[str, int]] = []
        self.count = 0

    def clock(self) -> float:
        return self.now

    def grow(self, refused: set[str]) -> list[Slot]:
        out = []
        for name, spec in self.machines.items():
            if name in refused or name in self.lost_machines:
                continue
            have = sum(1 for s in self.slots.values() if s.node == name)
            for _ in range(spec["slots"] - have):
                self.count += 1
                slot = Slot(f"{name}#{self.count}", machine=name, node=name)
                self.slots[slot.key] = slot
                self.fresh.append(slot)
                out.append(slot)
        return out

    def submit(self, slot: Slot, chunk) -> None:
        speed = self.machines[slot.node]["speed"]
        self.work[slot.key] = (self.now + speed * len(chunk.items), chunk)
        self.submitted.append((slot.node, chunk.n))

    def events(self, timeout: float) -> list[Event]:
        self.now += timeout
        out: list[Event] = []
        for slot in self.fresh:
            theirs = {**STAMP, **self.wrong.get(slot.node, {}), "machine": slot.node}
            out.append(Event("ready", slot, stamp=theirs, free_gb=self.machines[slot.node].get("free")))
        self.fresh = []
        if self.lose and self.now >= self.lose[1] and self.lose[0] not in self.lost_machines:
            gone = self.lose[0]
            self.lost_machines.add(gone)
            for key, slot in list(self.slots.items()):
                if slot.node == gone:
                    self.work.pop(key, None)
                    del self.slots[key]
                    out.append(Event("lost", slot))
        for key, (finish, chunk) in list(self.work.items()):
            slot = self.slots[key]
            indices = [i for i, _ in chunk.items]
            killer = next((i for i in indices if i in self.die_always or i in self.die_once), None)
            if killer is not None:
                self.die_once.discard(killer)
                del self.work[key]
                del self.slots[key]
                out.append(Event("died", slot))
                continue
            if self.now >= finish:
                del self.work[key]
                done = [(i, answer(i, row), {"TLID": row["TLID"], "acres": 0.1, "seconds": 1.0, "peak_mb": 100.0})
                        for i, row in chunk.items]
                if slot.node in self.machines and self.machines[slot.node].get("garble"):
                    done = [(i, [{**r, "colour": "yellow"} for r in recs], t) for i, recs, t in done]
                out.append(Event("done", slot, done=done, free_gb=self.machines[slot.node].get("free")))
        return out

    def kill(self, slot: Slot) -> None:
        self.work.pop(slot.key, None)
        self.slots.pop(slot.key, None)

    def close(self) -> None:
        pass


def rows_of(n: int) -> list[dict]:
    return [{"TLID": f"T{i}", "Shape_Area": 4000.0} for i in range(n)]


def run(fake: FakePool, rows: list[dict], tmp_path: Path, *, chunk_size: int = 5, **kw):
    kept: dict[int, list] = {}
    order: list[int] = []
    timings: list[dict] = []

    def keep(n, need, done):
        assert n not in kept, f"chunk {n} kept twice"
        kept[n] = done
        for i, _, t in done:
            order.append(i)
            timings.append(t)

    def chunk_of(n, indices, solo=False):
        return batch.make_chunk(n, indices, rows, None, solo)

    planned = batch.plan(rows, processes=4, chunk_size=chunk_size)
    chunks = [chunk_of(n, c) for n, c in enumerate(planned)]
    b = batch.Batch(lots=len(rows))
    report = pool.run_pool(chunks, rows, fake, STAMP, keep, chunk_of, iter(range(len(chunks), 10**9)), b,
                           where=tmp_path, clock=fake.clock, poll=1.0, grow_every=5.0, log=lambda *_: None, **kw)
    return report, order, timings, b


def test_every_lot_kept_once_across_machines(tmp_path):
    fake = FakePool({"137": {"slots": 3, "speed": 1.0, "free": 20.0}, "laptop": {"slots": 2, "speed": 2.0, "free": 10.0}})
    rows = rows_of(40)
    report, order, timings, _ = run(fake, rows, tmp_path)
    assert sorted(order) == list(range(40))
    assert set(report.machines) == {"137", "laptop"}
    assert sum(report.machines.values()) == 40
    assert {t["machine"] for t in timings} == {"137", "laptop"}
    lines = (tmp_path / "pool.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len({n for _, n in fake.submitted})


def test_a_machine_that_leaves_costs_time_not_answers(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}, "laptop": {"slots": 2, "speed": 1.0}}, lose=("laptop", 3.0))
    rows = rows_of(30)
    report, order, _, b = run(fake, rows, tmp_path)
    assert sorted(order) == list(range(30))
    assert report.lost >= 1
    assert b.deaths == []  # leaving is not a lot's fault


def test_a_death_splits_the_chunk_and_the_lot_runs_alone(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}}, die_once={7})
    rows = rows_of(20)
    report, order, _, b = run(fake, rows, tmp_path)
    assert sorted(order) == list(range(20))
    assert report.died >= 1


def test_a_lot_that_kills_twice_stops_the_run(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}}, die_always={3})
    with pytest.raises(RuntimeError, match="T3 .*killed its worker again"):
        run(fake, rows_of(12), tmp_path)


class CrowdedPool(FakePool):
    """A lot in ``crowded`` dies whenever another chunk is on its machine (the
    machine ran out of memory); with a machine to itself it finishes, unless it
    is in ``never``."""

    def __init__(self, machines: dict, *, crowded: set[int], never: set[int] = frozenset()):
        super().__init__(machines)
        self.crowded, self.never = crowded, never
        self.died_on: list[str] = []
        self.beside: list[int] = []

    def events(self, timeout: float) -> list[Event]:
        dead = []
        for key, (finish, chunk) in list(self.work.items()):
            node = self.slots[key].node
            beside = sum(1 for k in self.work if k != key and self.slots[k].node == node)
            lots = {i for i, _ in chunk.items}
            if lots & self.never or (lots & self.crowded and beside):
                dead.append(key)
                if len(lots) == 1:
                    self.died_on.append(node)
                    self.beside.append(beside)
        out = []
        for key in dead:
            del self.work[key]
            out.append(Event("died", self.slots.pop(key), text="killed: its machine was nearly out of memory"))
        return out + super().events(timeout)


def test_a_lot_lost_to_a_crowded_machine_does_not_stop_the_run(tmp_path):
    # Light chunks run beside a lot that "runs alone"; a machine full of them is
    # not that lot's fault. It ends with the roomiest machine to itself.
    fake = CrowdedPool({"137": {"slots": 4, "speed": 1.5, "free": 20.0}, "laptop": {"slots": 3, "speed": 1.0, "free": 9.0}},
                       crowded={3})
    report, order, timings, b = run(fake, rows_of(60), tmp_path)
    assert sorted(order) == list(range(60))
    assert b.deaths.count("T3") >= 2  # the old rule stopped here
    assert all(fake.beside)
    assert set(fake.died_on[1:]) == {"137"}  # after a death, only where there is most room
    assert next(t["machine"] for t in timings if t["TLID"] == "T3") == "137"


def test_a_lot_that_dies_with_a_machine_to_itself_stops_the_run(tmp_path):
    fake = CrowdedPool({"137": {"slots": 4, "speed": 1.5, "free": 20.0}, "laptop": {"slots": 3, "speed": 1.0, "free": 9.0}},
                       crowded=set(), never={3})
    with pytest.raises(RuntimeError, match="T3 .*killed its worker again"):
        run(fake, rows_of(60), tmp_path)
    assert fake.beside[-1] == 0 and len(fake.died_on) <= 3


def _ray_backend(monkeypatch):
    """A RayBackend over a Ray that is only its exceptions, with one busy slot."""
    import sys
    import types

    class Ray(types.SimpleNamespace):
        pass

    class RayError(Exception): ...
    class RayTaskError(RayError): ...
    class RayActorError(RayError): ...
    class ObjectLostError(RayError): ...
    class OutOfMemoryError(RayError): ...

    values: dict = {}

    def get(ref):
        if isinstance(values[ref], Exception):
            raise values[ref]
        return values[ref]

    ray = Ray(init=lambda **kw: None, remote=lambda **kw: (lambda cls: cls), put=lambda obj: obj, get=get,
              wait=lambda refs, num_returns, timeout: ([r for r in refs if r in values], []),
              nodes=lambda: [{"NodeID": "n1", "Alive": True}], kill=lambda handle, no_restart: None,
              exceptions=types.SimpleNamespace(RayTaskError=RayTaskError, RayActorError=RayActorError,
                                               ObjectLostError=ObjectLostError, OutOfMemoryError=OutOfMemoryError))
    monkeypatch.setitem(sys.modules, "ray", ray)
    monkeypatch.setattr(pool.time, "sleep", lambda _: None)
    backend = pool.RayBackend("auto", "x:init", (), {"dem": None})
    slot = Slot("laptop#1", machine="laptop", node="n1")
    backend._slots[slot.key], backend._handles[slot.key] = slot, object()
    return backend, slot, values, ray


@pytest.mark.parametrize("calls", [("screen",), ("meter",), ("hello",), ("screen", "meter"), ("meter", "screen")])
def test_a_worker_ray_kills_for_memory_died_on_a_live_machine_once(monkeypatch, calls):
    backend, slot, values, ray = _ray_backend(monkeypatch)
    for what in calls:
        backend._pending[what] = (slot.key, what)
        # Ray's own words, which name the node beside "killed" and "failed"
        values[what] = ray.exceptions.OutOfMemoryError(
            "Memory on the node (IP: 1.2.3.4, ID: n1) was 12.97GB / 13.65GB (0.95); the task failed, its worker is dead")
    events = backend.events(0.0)
    assert [(e.kind, e.slot) for e in events] == [("died", slot)]
    assert "memory" in events[0].text
    assert not backend._pending and not backend._slots
    assert backend.events(0.0) == []


def test_a_worker_killed_for_memory_on_a_machine_that_left_is_lost(monkeypatch):
    backend, slot, values, ray = _ray_backend(monkeypatch)
    ray.nodes = lambda: []
    backend._pending["screen"] = (slot.key, "screen")
    values["screen"] = ray.exceptions.OutOfMemoryError("full")
    assert [e.kind for e in backend.events(0.0)] == ["lost"]


def test_a_machine_with_other_code_gets_no_work(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}, "stale": {"slots": 4, "speed": 0.1}},
                    wrong={"stale": {"code": "old"}})
    report, order, _, _ = run(fake, rows_of(20), tmp_path)
    assert sorted(order) == list(range(20))
    assert report.refused == {"stale": ["code"]}
    assert all(node == "137" for node, _ in fake.submitted)


def test_a_machine_with_other_inputs_is_refused(tmp_path):
    fake = FakePool({"137": {"slots": 1, "speed": 1.0}, "laptop": {"slots": 1, "speed": 1.0}},
                    wrong={"laptop": {"inputs": {"dem": "other"}}})
    report, _, _, _ = run(fake, rows_of(6), tmp_path)
    assert report.refused == {"laptop": ["inputs"]}


def test_a_slow_tail_chunk_is_copied_and_checked(tmp_path):
    # One lot per chunk, the laptop 100x slower: its last chunk is copied to 137.
    fake = FakePool({"137": {"slots": 1, "speed": 1.0}, "laptop": {"slots": 1, "speed": 400.0}})
    report, order, _, _ = run(fake, rows_of(4), tmp_path, chunk_size=1, tail_min=5.0, tail_factor=2.0)
    assert sorted(order) == list(range(4))
    assert report.tail_copies >= 1


def test_two_copies_that_disagree_fail_the_run(tmp_path):
    fake = FakePool({"137": {"slots": 1, "speed": 30.0}, "odd": {"slots": 1, "speed": 1.0, "garble": True}})
    # 137 is slow; its tail chunk is copied to "odd", which answers differently.
    fake.machines["odd"]["slots"] = 0  # joins late, after the queue is empty
    rows = rows_of(1)

    def late_join(refused, orig=fake.grow):
        if fake.now > 10:
            fake.machines["odd"]["slots"] = 1
        return orig(refused)

    fake.grow = late_join
    with pytest.raises(RuntimeError, match="not identical"):
        run(fake, rows, tmp_path, chunk_size=1, tail_min=5.0, tail_factor=1.0)


class CountingBook(batch.LotBook):
    def __init__(self, path):
        super().__init__(path)
        self.saves: list[int] = []

    def save(self) -> None:
        super().save()
        self.saves.append(len(self.entries))


def test_the_book_is_written_during_the_run_not_only_at_its_end(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}})
    book = CountingBook(tmp_path / "book.parquet")
    run(fake, rows_of(40), tmp_path, book=book, book_every=3.0)
    assert len(book.saves) >= 2
    assert book.saves[0] < 40  # a save mid-run, holding only what had finished
    assert book.saves[-1] == 40
    assert len(batch.LotBook.open(tmp_path / "book.parquet").entries) == 40


def test_a_run_that_dies_keeps_what_its_book_learned(tmp_path):
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}}, die_always={30})
    book = CountingBook(tmp_path / "book.parquet")
    with pytest.raises(RuntimeError, match="killed its worker again"):
        run(fake, rows_of(40), tmp_path, book=book, book_every=10**9)
    held = batch.LotBook.open(tmp_path / "book.parquet").entries
    assert 0 < len(held) < 40 and "T30" not in held


def test_an_empty_pool_stops_with_the_finished_chunks_kept(tmp_path):
    fake = FakePool({"137": {"slots": 0, "speed": 1.0}})
    with pytest.raises(RuntimeError, match="no machine has been ready"):
        run(fake, rows_of(3), tmp_path, idle_limit=10.0)


def test_screen_rows_hands_its_chunks_to_the_pool(tmp_path):
    rows = rows_of(12)
    fake = FakePool({"137": {"slots": 2, "speed": 1.0}, "laptop": {"slots": 2, "speed": 1.0}})

    def hook(chunks, rows_, keep, chunk_of, numbers, b, book):
        return pool.run_pool(chunks, rows_, fake, STAMP, keep, chunk_of, numbers, b, where=tmp_path,
                             clock=fake.clock, poll=1.0, log=lambda *_: None)

    parts = tmp_path / "parts"
    parts.mkdir()
    frame, timings, b = batch.screen_rows(rows, parts, processes=4, chunk_size=3, init=lambda: None, initargs=(),
                                          pool=hook, log=lambda *_: None)
    assert list(frame["TLID"]) == [r["TLID"] for r in rows]  # row order, whoever screened it
    assert set(timings["machine"]) == {"137", "laptop"}
    assert b.meta()["pool"]["lots_by_machine"] == {"137": 6, "laptop": 6} or sum(
        b.meta()["pool"]["lots_by_machine"].values()) == 12


def test_records_digest_ignores_timings():
    a = [(1, [{"x": 1.0}], {"seconds": 1})]
    b = [(1, [{"x": 1.0}], {"seconds": 9})]
    c = [(1, [{"x": 1.0000001}], {"seconds": 1})]
    assert pool.records_digest(a) == pool.records_digest(b) != pool.records_digest(c)


def test_stamp_mismatch_names_the_keys():
    assert pool.stamp_mismatch(STAMP, {**STAMP, "machine": "x"}) == []
    assert pool.stamp_mismatch(STAMP, {**STAMP, "python": "3.13", "code": "z"}) == ["code", "python"]


def _closure(packages: dict, roots: set[str]) -> set[str]:
    seen: set[str] = set()
    todo = list(roots)
    while todo:
        name = todo.pop()
        if name in seen or name not in packages:
            continue
        seen.add(name)
        todo.extend(packages[name])
    return seen


def test_pool_only_packages_all_come_with_ray():
    root = Path(__file__).resolve().parents[2]
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    packages = {p["name"]: [d["name"] for d in p.get("dependencies", [])] for p in lock["package"]}
    me = next(p for p in lock["package"] if p["name"] == "vicinitideals")
    with_ray = _closure(packages, {d["name"] for d in me["optional-dependencies"]["pool"]})
    assert {batch._norm(n) for n in batch.POOL_ONLY_PACKAGES} <= {batch._norm(n) for n in with_ray}


def test_no_screen_code_imports_a_pool_only_package():
    import re

    modules = {"ray", "msgpack", "filelock", "jsonschema", "jsonschema_specifications", "referencing", "rpds",
               "google.protobuf", "psutil", "colorama"}
    pattern = re.compile(r"^\s*(?:import|from)\s+(" + "|".join(re.escape(m) for m in modules) + r")\b", re.M)
    root = Path(__file__).resolve().parents[1]
    users = sorted(
        str(p.relative_to(root)) for p in root.rglob("*.py")
        if "tests" not in p.parts and p.name != "pool.py" and pattern.search(p.read_text(encoding="utf-8"))
    )
    assert users == []  # an answer must never depend on a package the cache key leaves out


def test_pool_only_packages_stay_out_of_the_cache_key(monkeypatch):
    from importlib import metadata

    site = Path("/venv/lib/python3.14/site-packages")

    class Dist:
        def __init__(self, name, version, where=site):
            self.metadata = {"Name": name}
            self.version = version
            self.where = where

        def locate_file(self, path):
            return self.where / path

    vendored = site / "ray" / "thirdparty_files"
    monkeypatch.setattr(metadata, "distributions", lambda: [Dist("numpy", "2.0"), Dist("ray", "2.60.1"),
                                                            Dist("msgpack", "1"), Dist("rpds_py", "1"), Dist("Shapely", "2.1"),
                                                            Dist("pydantic_core", "2.46"),
                                                            Dist("psutil", "7.2.2", vendored), Dist("colorama", "0.4.6", vendored)])
    # pool-only names left out (spelled either way), and Ray's own vendored copies,
    # which appear on the path of any process that imported Ray (seen 2026-12-04:
    # every slot refused); the rest spelled as installed
    assert batch._packages() == ["numpy==2.0", "pydantic_core==2.46", "shapely==2.1"]


def test_a_real_psutil_still_counts(monkeypatch):
    from importlib import metadata

    class Dist:
        metadata = {"Name": "psutil"}
        version = "7.2.2"

        def locate_file(self, path):
            return Path("/venv/lib/python3.14/site-packages") / path

    monkeypatch.setattr(metadata, "distributions", lambda: [Dist()])
    assert batch._packages() == ["psutil==7.2.2"]


# --- a real Ray cluster of one machine ------------------------------------------------


def fake_init(shipped_path, *paths) -> None:
    import os

    # the bridge's own init joins paths (``sources / "manifest.json"``): it must get Paths
    for p in (shipped_path, *paths):
        assert isinstance(p, Path), f"{p!r} reached the slot as {type(p).__name__}"
    os.environ["FLATS_POOL_TEST_SHIPPED"] = Path(shipped_path).read_text(encoding="utf-8")


def fake_screen(index: int, row: dict) -> tuple[list[dict], dict]:
    import os
    import time

    time.sleep(float(row.get("sleep", 0.0)))
    return ([{"TLID": row["TLID"], "shipped": os.environ.get("FLATS_POOL_TEST_SHIPPED"), "_row": index}],
            {"TLID": row["TLID"], "acres": 0.1, "seconds": 0.01, "peak_mb": None})


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("FLATS_POOL_RAY_TEST"),
                    reason="starts a real Ray cluster (~1 min); set FLATS_POOL_RAY_TEST=1 to run it")
def test_ray_backend_screens_on_a_real_cluster(tmp_path):
    pytest.importorskip("ray")
    shipped = tmp_path / "fire_roads.parquet"
    shipped.write_text("roads-v1", encoding="utf-8")
    inputs = {"dem": None}
    ours = pool.stamp(inputs)
    backend = pool.RayBackend(
        "local", "flats.tests.test_pool:fake_init", (shipped, tmp_path), inputs, shipped=(0,), max_slots=2,
        screen="flats.tests.test_pool:fake_screen",
        ray_init={"num_cpus": 2, "include_dashboard": False,
                  "runtime_env": {"env_vars": {"PYTHONPATH": str(Path(__file__).resolve().parents[2])}}},
    )
    rows = rows_of(9)
    kept: list = []

    def chunk_of(n, indices, solo=False):
        return batch.make_chunk(n, indices, rows, None, solo)

    chunks = [chunk_of(n, c) for n, c in enumerate(batch.plan(rows, processes=2, chunk_size=2))]
    report = pool.run_pool(chunks, rows, backend, ours, lambda n, need, done: kept.extend(done), chunk_of,
                           iter(range(100, 10**6)), batch.Batch(), where=tmp_path, log=lambda *_: None,
                           idle_limit=300.0)
    assert sorted(i for i, _, _ in kept) == list(range(9))
    assert {r[0]["shipped"] for _, r, _ in kept} == {"roads-v1"}
    assert sum(report.machines.values()) == 9


def test_a_slot_gets_its_init_arguments_as_given(tmp_path, monkeypatch):
    """What RayBackend hands each actor, run through the actor's own setup (no Ray):
    paths stay Paths, as the bridge's _init_worker needs."""
    import pickle
    import sys
    import types

    calls = []
    ray = types.SimpleNamespace(
        init=lambda **kw: None,
        remote=lambda **kw: (lambda cls: cls),
        put=lambda obj: obj,
    )
    monkeypatch.setitem(sys.modules, "ray", ray)
    shipped = tmp_path / "fire_roads.parquet"
    shipped.write_text("roads-v1", encoding="utf-8")
    backend = pool.RayBackend("auto", "flats.tests.test_pool:fake_init", (shipped, tmp_path / "SRC16"),
                              {"dem": None}, shipped=(0,))
    sent = pickle.loads(pickle.dumps(backend._initargs))  # as Ray would carry them
    monkeypatch.setattr(pool, "_import", lambda name: (lambda *a: calls.append(a)) if "init" in name else None)
    screener = pool._Screener(backend._init, sent, backend._shipped, backend._inputs)
    assert screener._setup_error is None
    assert all(isinstance(a, Path) for a in calls[0])
    fake_init(*calls[0])  # the real check, as the slot would run it


def _proof():
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "scripts" / "pool" / "proof.py"
    spec = importlib.util.spec_from_file_location("pool_proof", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_proof_says_same_only_for_identical_records():
    import math

    import pandas as pd

    proof = _proof()
    a = pd.DataFrame({"TLID": ["A", "B", "C"], "design": ["pod"] * 3, "slack": [1.5, math.nan, 2.0], "_row": [0, 1, 2]})
    sub = a.iloc[[0, 1]].drop(columns="_row")
    assert proof.same(a, sub)[0]  # a proof scope is a subset; NaN equals NaN
    moved = sub.assign(slack=[1.5000001, math.nan])
    ok, notes = proof.same(a, moved)
    assert not ok and any("slack" in n for n in notes)
    assert not proof.same(a, pd.DataFrame({"TLID": ["Z"], "design": ["pod"], "slack": [1.0]}))[0]


def test_screen_rows_with_released_rows_on_the_pool(tmp_path, monkeypatch):
    # quadfit hands the pool its rows with release_rows (FOLLOWUPS 244): a
    # kept lot's row is let go, a dead chunk's rows still run again, the
    # answers match a run that holds its rows, and each lot is booked once
    # (by the pool; screen_rows' own keep books only off the pool).
    booked: list[str] = []
    orig = batch.LotBook.record

    def counting(self, timings):
        timings = list(timings)
        booked.extend(str(t.get("TLID")) for t in timings)
        return orig(self, timings)

    monkeypatch.setattr(batch.LotBook, "record", counting)

    def go(where: Path, release: bool):
        rows = rows_of(24)
        fake = FakePool({"137": {"slots": 2, "speed": 1.0}, "laptop": {"slots": 2, "speed": 1.0}}, die_once={7})

        def hook(chunks, rows_, keep, chunk_of, numbers, b, book):
            return pool.run_pool(chunks, rows_, fake, STAMP, keep, chunk_of, numbers, b, where=where,
                                 clock=fake.clock, poll=1.0, log=lambda *_: None, book=book)

        cache = batch.AnswerCache(where / "cache", {"format": 1, "code": "abc", "step_deg": 1.0})
        parts = where / "parts"
        parts.mkdir(parents=True)
        frame, _, b = batch.screen_rows(rows, parts, processes=4, chunk_size=3, init=lambda: None, initargs=(),
                                        cache=cache, pool=hook, log=lambda *_: None, release_rows=release)
        return frame, rows, b

    held, _, _ = go(tmp_path / "held", False)
    booked.clear()
    freed, rows, b = go(tmp_path / "freed", True)
    assert held.drop(columns=[c for c in held if c.startswith("_")], errors="ignore").equals(
        freed.drop(columns=[c for c in freed if c.startswith("_")], errors="ignore"))
    assert all(r is None for r in rows)
    assert b.deaths == ["T7"]
    assert sorted(booked) == sorted(f"T{i}" for i in range(24))


class MeteredPool(FakePool):
    """One machine whose free memory falls by what its busy slots hold, each
    holding its chunk's whole need from the start; ``metered`` slots say so.
    ``most_at_once`` counts chunks in flight once the first has finished: the
    first burst starts on the empty machine's word alone."""

    def __init__(self, machines: dict, *, metered: bool):
        super().__init__(machines)
        self.held: dict[str, float] = {}
        self.asked: list[Slot] = []
        self.most_at_once = 0
        self.settled = False
        if not metered:
            self.meter = None  # a backend that cannot be asked

    def free(self, node: str) -> float:
        return self.machines[node]["total"] - sum(self.held.values())

    def submit(self, slot: Slot, chunk) -> None:
        super().submit(slot, chunk)
        finish, _ = self.work[slot.key]
        self.work[slot.key] = (finish + 7.0 * len(self.held), chunk)  # staggered, so they finish one by one
        self.held[slot.key] = chunk.need
        if self.settled:
            self.most_at_once = max(self.most_at_once, len(self.held))

    def meter(self, slot: Slot) -> None:
        self.asked.append(slot)

    def events(self, timeout: float) -> list[Event]:
        out = []
        for ev in super().events(timeout):
            if ev.kind == "done":
                self.held.pop(ev.slot.key, None)
                self.settled = True
            if ev.kind in ("ready", "done"):
                ev.free_gb = self.free(ev.slot.node)
            out.append(ev)
        for slot in self.asked:
            work = self.work.get(slot.key)
            out.append(Event("memory", slot, free_gb=self.free(slot.node), rss=self.held.get(slot.key, 0.0),
                             chunk_n=work[1].n if work else None, finished=0))
        self.asked = []
        return out


def _heavy_run(fake: MeteredPool, tmp_path: Path) -> None:
    from dataclasses import replace

    rows = rows_of(30)
    chunks = [replace(batch.make_chunk(n, c, rows, None), need=3.0, needs=[])
              for n, c in enumerate(batch.plan(rows, processes=4, chunk_size=5))]
    kept: list = []
    pool.run_pool(chunks, rows, fake, STAMP, lambda n, need, done: kept.extend(done),
                  lambda n, idx, solo=False: batch.make_chunk(n, idx, rows, None, solo),
                  iter(range(100, 10**6)), batch.Batch(lots=30), where=tmp_path, clock=fake.clock, poll=1.0,
                  grow_every=5.0, meter_every=1.0, log=lambda *_: None)
    assert sorted(i for i, _, _ in kept) == list(range(30))


def test_running_memory_is_counted_once(tmp_path):
    """FOLLOWUPS 265: a 14 GB machine, 3 GB chunks, a 3 GB reserve and the machine's
    own 2 GB -- three fit. Counting what the running chunks already hold a second
    time let only two run."""
    fake = MeteredPool({"laptop": {"slots": 6, "speed": 20.0, "total": 14.0}}, metered=True)
    _heavy_run(fake, tmp_path)
    assert fake.most_at_once == 3


def test_a_slot_that_cannot_say_what_it_holds_is_weighed_as_holding_nothing(tmp_path):
    fake = MeteredPool({"laptop": {"slots": 6, "speed": 20.0, "total": 14.0}}, metered=False)
    _heavy_run(fake, tmp_path)
    assert fake.most_at_once == 2


def test_each_machine_keeps_memory_free_below_rays_kill_line(tmp_path):
    """rel20, 2026-12-15: a 13.65 GB laptop was filled to 12.97 GB, where Ray kills."""
    fake = MeteredPool({"laptop": {"slots": 6, "speed": 20.0, "total": 13.65}}, metered=True)
    _heavy_run(fake, tmp_path)
    assert 13.65 - 3.0 * fake.most_at_once >= 0.05 * 13.65 + pool.MACHINE_RESERVE_GB


def test_a_screener_says_how_far_its_chunk_has_got(monkeypatch):
    import sys
    import types

    monkeypatch.setitem(sys.modules, "ray", types.SimpleNamespace())
    monkeypatch.setattr(pool, "_import", lambda name: (lambda *a: None) if "init" in name else
                        (lambda i, row: (answer(i, row), {"TLID": row["TLID"]})))
    screener = pool._Screener("x:init", (), {}, {"dem": None})
    assert screener.meter()[2:] == (None, 0, 0.0)
    assert screener.so_far() == (None, [])
    rows = rows_of(3)
    done, _, held = screener.screen(7, list(enumerate(rows)))
    assert len(done) == 3 and held >= 0.0
    assert screener.meter()[2:] == (7, 3, 0.0)
    assert screener.so_far() == (7, done)


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("FLATS_POOL_RAY_TEST"),
                    reason="starts a real Ray cluster (~1 min); set FLATS_POOL_RAY_TEST=1 to run it")
def test_a_busy_screener_says_what_it_holds_before_its_chunk_ends(tmp_path):
    """FOLLOWUPS 265 on real Ray: `meter` runs in its own concurrency group, so it
    answers while `screen` is still working, with that chunk's number."""
    pytest.importorskip("ray")
    shipped = tmp_path / "fire_roads.parquet"
    shipped.write_text("roads-v1", encoding="utf-8")
    backend = pool.RayBackend(
        "local", "flats.tests.test_pool:fake_init", (shipped, tmp_path), {"dem": None}, shipped=(0,), max_slots=1,
        screen="flats.tests.test_pool:fake_screen",
        ray_init={"num_cpus": 1, "include_dashboard": False,
                  "runtime_env": {"env_vars": {"PYTHONPATH": str(Path(__file__).resolve().parents[2])}}},
    )
    try:
        [slot] = backend.grow(set())
        assert any(ev.kind == "ready" for ev in backend.events(120.0))
        rows = [{"TLID": f"T{i}", "Shape_Area": 4000.0, "sleep": 3.0} for i in range(3)]
        chunk = batch.make_chunk(42, [0, 1, 2], rows, None)
        backend.submit(slot, chunk)
        import time

        time.sleep(1.0)
        backend.meter(slot)
        seen = []  # polled as run_pool polls: each call returns what is ready by then
        deadline = time.monotonic() + 60.0
        while not any(ev.kind == "done" for ev in seen) and time.monotonic() < deadline:
            seen += backend.events(0.5)
        assert [ev.kind for ev in seen] == ["memory", "done"]
        assert seen[0].chunk_n == 42 and seen[0].finished < 3 and seen[0].rss is not None
        assert len(seen[1].done) == 3
    finally:
        backend.close()


# --- a machine short of memory (FOLLOWUPS 277) ---------------------------------------


def test_a_short_dip_is_let_be_and_a_long_one_is_not():
    watch = pool.MemoryWatch(total_gb=13.65)
    assert [watch.see(gb, t) for t, gb in ((0, 5.0), (5, 1.5), (30, 1.5), (34, 2.5), (40, 1.5), (65, 1.5))] == [False] * 6
    assert watch.see(1.5, 70)  # thirty seconds since 40, not since 5
    watch.acted(70)
    assert not watch.see(1.5, 75)  # the memory takes a moment to show
    assert not watch.see(1.5, 99)
    assert watch.see(1.5, 100)
    assert watch.lowest_gb == 1.5


def test_nearly_out_of_memory_does_not_wait():
    watch = pool.MemoryWatch(total_gb=13.65)
    assert watch.see(0.9, 0)
    # A big machine's floor stands clear of where Ray kills on it (5% of 32 GB).
    assert pool.floor_gb(32.0) > 0.05 * 32.0
    assert pool.MemoryWatch(total_gb=32.0).see(1.8, 0)
    assert not pool.MemoryWatch(total_gb=13.65).see(1.8, 0)


class GrowingPool(FakePool):
    """Machines whose workers hold what their current lot takes: 0.5 GB, and
    the row's ``gb`` once ``after`` of its ``secs`` seconds are spent, at once
    or climbing to it ``over`` some seconds. Ray's
    part is played too: under 5% free it kills the worker that started last."""

    def __init__(self, machines: dict, *, can_set_aside: bool = True):
        super().__init__(machines)
        self.asked: list[tuple[str, Slot]] = []
        self.ray_kills = 0
        self.lowest = {m: spec["total"] for m, spec in machines.items()}
        self.begun: dict[str, float] = {}
        self.most_busy = 0
        self.screened: list[int] = []
        if not can_set_aside:
            self.so_far = None

    def submit(self, slot: Slot, chunk) -> None:
        self.work[slot.key] = (0.0, chunk)
        self.begun[slot.key] = self.now
        self.submitted.append((slot.node, chunk.n))
        self.most_busy = max(self.most_busy, len(self.work))

    def meter(self, slot: Slot) -> None:
        self.asked.append(("memory", slot))

    def so_far(self, slot: Slot) -> None:
        self.asked.append(("so_far", slot))

    def at(self, key: str) -> tuple[int, float, float]:
        """Lots finished, seconds on the current one, and GB held."""
        ran = self.now - self.begun[key]
        for n, (_, row) in enumerate(self.work[key][1].items):
            if ran < row["secs"]:
                climbed = min(1.0, max(0.0, ran - row["after"]) / row["over"]) if row["over"] else float(ran >= row["after"])
                return n, ran, 0.5 + (row["gb"] - 0.5) * climbed
            ran -= row["secs"]
        return len(self.work[key][1].items), 0.0, 0.5

    def free(self, node: str) -> float:
        held = sum(self.at(s.key)[2] if s.key in self.work else 0.5 for s in self.slots.values() if s.node == node)
        return self.machines[node]["total"] - held

    def lots(self, key: str, upto: int) -> list:
        return [(i, answer(i, row), {"TLID": row["TLID"], "acres": 0.1, "seconds": row["secs"], "peak_mb": 100.0})
                for i, row in self.work[key][1].items[:upto]]

    def events(self, timeout: float) -> list[Event]:
        self.now += timeout
        out: list[Event] = []
        for slot in self.fresh:
            theirs = {**STAMP, "machine": slot.node, "memory_gb": self.machines[slot.node]["total"]}
            out.append(Event("ready", slot, stamp=theirs, free_gb=self.free(slot.node)))
        self.fresh = []
        for node, spec in self.machines.items():
            self.lowest[node] = min(self.lowest[node], self.free(node))
            while self.free(node) < 0.05 * spec["total"]:
                key = max((k for k in self.work if self.slots[k].node == node), key=lambda k: self.begun[k])
                out.append(Event("died", self.slots[key], text="killed"))
                self.ray_kills += 1
                self.kill(self.slots[key])
        for key in list(self.work):
            _, chunk = self.work[key]
            finished, _, _ = self.at(key)
            if finished == len(chunk.items):
                done = self.lots(key, finished)
                del self.work[key]
                out.append(Event("done", self.slots[key], done=done, free_gb=self.free(self.slots[key].node), rss=0.5))
        for what, slot in self.asked:
            if slot.key not in self.slots:
                continue
            finished, on_lot, held = self.at(slot.key) if slot.key in self.work else (0, 0.0, 0.5)
            n = self.work[slot.key][1].n if slot.key in self.work else None
            if what == "memory":
                out.append(Event("memory", slot, free_gb=self.free(slot.node), rss=held, chunk_n=n,
                                 finished=finished, lot_seconds=on_lot))
            else:
                out.append(Event("so_far", slot, chunk_n=n, done=self.lots(slot.key, finished) if n is not None else []))
        self.asked = []
        return out


def _grow_run(fake: GrowingPool, rows: list[dict], chunks: list[list[int]], tmp_path: Path, *, need: float = 1.0):
    """Every lot is booked at ``need`` GB, whatever it goes on to take."""
    from dataclasses import replace

    parts: dict[int, list] = {}

    def chunk_of(n, indices, solo=False):
        return replace(batch.make_chunk(n, indices, rows, None, solo), need=need, needs=[])

    def keep(n, _need, done):
        assert n not in parts
        parts[n] = done

    b = batch.Batch(lots=len(rows))
    report = pool.run_pool([chunk_of(n, c) for n, c in enumerate(chunks)], rows, fake, STAMP, keep, chunk_of,
                           iter(range(len(chunks), 10**9)), b, where=tmp_path, clock=fake.clock, poll=1.0,
                           grow_every=5.0, meter_every=5.0, tail_min=1e9, log=lambda *_: None)
    records = {i: recs for done in parts.values() for i, recs, _ in done}
    assert sum(len(done) for done in parts.values()) == len(records) == len(rows)  # each lot kept once
    assert records == {i: answer(i, row) for i, row in enumerate(rows)}  # and the answers are the lot's own
    return report, parts, b


def lot(i: int, gb: float, secs: float, after: float = 0.0, over: float = 0.0) -> dict:
    return {"TLID": f"T{i}", "Shape_Area": 4000.0, "gb": gb, "secs": secs, "after": after, "over": over}


def test_a_burst_sets_nothing_aside(tmp_path):
    # Two grow to 5.2 GB each for the last 15 s of their lot: 1.6 GB free of 12, then back.
    rows = [lot(0, 5.2, 60.0, 45.0), lot(1, 5.2, 60.0, 45.0)] + [lot(i, 0.5, 10.0) for i in range(2, 12)]
    fake = GrowingPool({"laptop": {"slots": 2, "total": 12.0}})
    report, _, _ = _grow_run(fake, rows, [[0], [1], list(range(2, 7)), list(range(7, 12))], tmp_path)
    assert 1.0 < fake.lowest["laptop"] < pool.MACHINE_RESERVE_GB
    assert report.set_aside == report.idle_closed == 0


def test_a_long_dip_sets_one_chunk_aside_and_keeps_its_finished_lots(tmp_path):
    import json

    rows = [lot(0, 5.0, 600.0, 60.0), lot(1, 5.0, 600.0, 60.0)] + [lot(i, 0.5, 20.0) for i in range(2, 6)] + [
        lot(6, 1.0, 200.0)]
    fake = GrowingPool({"laptop": {"slots": 3, "total": 12.0}})
    report, parts, b = _grow_run(fake, rows, [[0], [1], [2, 3, 4, 5, 6]], tmp_path)
    assert report.set_aside == 1 and report.died == 0 and fake.ray_kills == 0 and b.deaths == []
    [line] = [json.loads(x) for x in (tmp_path / "pool_memory.jsonl").read_text(encoding="utf-8").splitlines()]
    assert line["machine"] == "laptop" and line["free_gb"] < pool.MACHINE_RESERVE_GB
    # Lot 6 had run least of the three: it is the one put back, its chunk's four finished lots kept.
    assert line["lot"] == "T6" and line["kept"] == report.set_aside_kept == 4
    assert sorted(len(p) for p in parts.values()) == [1, 1, 1, 4]


def test_no_worker_comes_back_until_the_memory_does(tmp_path):
    rows = [lot(0, 5.0, 600.0, 60.0), lot(1, 5.0, 600.0, 60.0), lot(2, 0.5, 10.0), lot(3, 1.0, 700.0)]
    fake = GrowingPool({"laptop": {"slots": 3, "total": 12.0}})
    started: list[tuple[float, int]] = []
    grow = fake.grow

    def noting(refused):
        out = grow(refused)
        started.extend((fake.now, len(fake.slots)) for _ in out)
        return out

    fake.grow = noting
    report, _, _ = _grow_run(fake, rows, [[0], [1], [2, 3]], tmp_path)
    assert report.set_aside == 1
    again = [t for t, _ in started if t > 10.0]
    assert again and min(again) >= 600.0  # when the two giants are through, not before


def test_memory_running_out_is_met_before_ray_kills(tmp_path):
    # Three lots climb past the machine's end together, 15 MB a second each.
    rows = [lot(i, 5.0, 500.0, 40.0 + 12.0 * i, 300.0) for i in range(3)] + [lot(i, 0.5, 5.0) for i in range(3, 9)]
    chunks = [[0], [1], [2], [3, 4, 5, 6, 7, 8]]
    spec = {"laptop": {"slots": 4, "total": 13.65}}
    with_rule = GrowingPool(spec)
    report, _, _ = _grow_run(with_rule, rows, chunks, tmp_path)
    without = GrowingPool(spec, can_set_aside=False)
    (tmp_path / "without").mkdir()
    blunt, _, _ = _grow_run(without, rows, chunks, tmp_path / "without")
    assert without.ray_kills >= 1 and blunt.set_aside == 0
    assert with_rule.ray_kills == 0 and report.died == 0 and report.set_aside + report.idle_closed >= 1


def test_the_last_chunk_running_is_never_set_aside(tmp_path):
    rows = [lot(0, 10.5, 400.0, 10.0)]
    fake = GrowingPool({"laptop": {"slots": 1, "total": 12.0}})
    report, _, _ = _grow_run(fake, rows, [[0]], tmp_path)
    assert report.set_aside == 0 and fake.lowest["laptop"] < pool.MACHINE_RESERVE_GB


def test_a_lot_is_set_aside_once_at_most(tmp_path):
    import json
    from collections import Counter

    rows = [lot(i, 4.5, 500.0, 60.0, 300.0) for i in range(12)]
    fake = GrowingPool({"laptop": {"slots": 5, "total": 13.65}, "137": {"slots": 4, "total": 16.0}})
    report, _, _ = _grow_run(fake, rows, [[i] for i in range(12)], tmp_path)
    lines = [json.loads(x) for x in (tmp_path / "pool_memory.jsonl").read_text(encoding="utf-8").splitlines()]
    asides = Counter(x["lot"] for x in lines if "lot" in x)
    assert asides and max(asides.values()) == 1
    assert report.set_aside == sum(asides.values())


def test_a_machine_with_an_idle_worker_closes_it_first(tmp_path):
    # 12 GB less 5.0, 4.8 and the idle 0.5: 1.7 free, and 2.2 once it is closed.
    rows = [lot(0, 5.0, 300.0, 60.0), lot(1, 4.8, 300.0, 60.0)]
    fake = GrowingPool({"laptop": {"slots": 3, "total": 12.0}})
    report, _, _ = _grow_run(fake, rows, [[0], [1]], tmp_path)
    assert report.idle_closed == 1 and report.set_aside == 0


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("FLATS_POOL_RAY_TEST"),
                    reason="starts a real Ray cluster (~1 min); set FLATS_POOL_RAY_TEST=1 to run it")
def test_a_busy_screener_hands_over_its_finished_lots_on_real_ray(tmp_path):
    """``so_far`` answers while ``screen`` works on, and the worker can then be stopped."""
    pytest.importorskip("ray")
    import time

    shipped = tmp_path / "fire_roads.parquet"
    shipped.write_text("roads-v1", encoding="utf-8")
    backend = pool.RayBackend(
        "local", "flats.tests.test_pool:fake_init", (shipped, tmp_path), {"dem": None}, shipped=(0,), max_slots=1,
        screen="flats.tests.test_pool:fake_screen",
        ray_init={"num_cpus": 1, "include_dashboard": False,
                  "runtime_env": {"env_vars": {"PYTHONPATH": str(Path(__file__).resolve().parents[2])}}},
    )
    try:
        [slot] = backend.grow(set())
        assert any(ev.kind == "ready" for ev in backend.events(120.0))
        rows = [{"TLID": f"T{i}", "Shape_Area": 4000.0, "sleep": 2.0} for i in range(4)]
        backend.submit(slot, batch.make_chunk(42, [0, 1, 2, 3], rows, None))
        time.sleep(3.0)
        backend.meter(slot)
        backend.so_far(slot)
        seen: list[Event] = []
        deadline = time.monotonic() + 30.0
        while len(seen) < 2 and time.monotonic() < deadline:
            seen += backend.events(0.5)
        got = {ev.kind: ev for ev in seen}
        assert set(got) == {"memory", "so_far"}
        assert got["memory"].lot_seconds > 0.0
        assert got["so_far"].chunk_n == 42 and 1 <= len(got["so_far"].done) < 4
        backend.kill(slot)
        assert backend.events(0.5) == []
        deadline = time.monotonic() + 60.0  # and its place can be taken by a new worker
        fresh: list[Slot] = []
        while not fresh and time.monotonic() < deadline:
            fresh = backend.grow(set())
        ready: list[Event] = []
        while not ready and time.monotonic() < deadline:
            ready = backend.events(1.0)
        assert [ev.kind for ev in ready] == ["ready"]
    finally:
        backend.close()
