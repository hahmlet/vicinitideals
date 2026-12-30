"""The machine pool's scheduling (FOLLOWUPS 65), on a fake pool.

The rules under test: every lot's answer is kept exactly once whichever
machine screened it; a machine that leaves costs only time; a worker death
splits its chunk and a lot that kills twice stops the run; a machine whose
stamp differs gets no work; a tail chunk is copied to an idle machine and the
two copies must agree; pool-only packages stay out of the answer cache key.
"""

from __future__ import annotations

import os
import sys
import tomllib
import types
from collections.abc import Sequence
from pathlib import Path

import pytest

from flats.ingest import batch, pool
from flats.ingest.pool import Event, Slot

STAMP = {"format": 1, "code": "c", "packages": "p", "python": "3.14", "inputs": {"dem": "d"}}


@pytest.fixture(autouse=True)
def _the_test_process_does_not_volunteer(monkeypatch: pytest.MonkeyPatch) -> None:
    # A pool worker set up inside the test process would put that process first
    # in line for the OOM killer for good, and test_batch's check that only
    # workers stand there then failed whenever it ran later (FOLLOWUPS 339).
    monkeypatch.setattr(batch, "_volunteer", lambda: None)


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

    def grow(self, refused: set[str], held_back: dict[str, int]) -> list[Slot]:
        out = []
        for name, spec in self.machines.items():
            if name in refused or name in self.lost_machines:
                continue
            have = sum(1 for s in self.slots.values() if s.node == name)
            for _ in range(spec["slots"] - have - held_back.get(name, 0)):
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
        late = []
        for slot in self.fresh:
            if self.now < self.machines[slot.node].get("ready_at", 0.0):
                late.append(slot)  # still setting up
                continue
            theirs = {**STAMP, **self.wrong.get(slot.node, {}), "machine": slot.node}
            out.append(Event("ready", slot, stamp=theirs, free_gb=self.machines[slot.node].get("free")))
        self.fresh = late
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


#: Ray 2's own words for an actor whose process was killed, on 137 2026-12-22.
KILLED = (
    "The actor died unexpectedly before finishing this task. class_name: _Screener ip: 1.2.3.4 The actor is dead "
    "because its worker process has died. Worker exit type: SYSTEM_ERROR Worker exit detail: Worker unexpectedly "
    "exits with a connection error code 2. End of file. If the process was killed by the kernel OOM killer (verifiable "
    "by checking for OOM in dmesg of the OOMing node), consider enabling resource isolation via "
    "--enable-resource-isolation to prevent node deaths by resource contention and significant loss of progress by "
    "uninformed kernel OOM killing.")


@pytest.mark.parametrize("text, kind", [
    (KILLED, "died"), ("The actor died because its node has died. Node Id: ab12", "lost")])
def test_a_worker_the_kernel_killed_died_and_one_whose_node_died_is_lost(monkeypatch, text, kind):
    backend, slot, values, ray = _ray_backend(monkeypatch)
    backend._pending["screen"] = (slot.key, "screen")
    values["screen"] = ray.exceptions.RayActorError(text)
    assert [(e.kind, e.slot) for e in backend.events(0.0)] == [(kind, slot)]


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


def test_an_answered_run_does_not_wait_for_a_slow_second_copy(tmp_path):
    # The laptop needs 5,000 s for its last lot; 137's copy answers it in 1 s.
    fake = FakePool({"137": {"slots": 1, "speed": 1.0}, "laptop": {"slots": 1, "speed": 5000.0}})
    report, order, _, _ = run(fake, rows_of(4), tmp_path, chunk_size=1, tail_min=5.0, tail_factor=2.0, late_copy=45.0)
    assert sorted(order) == list(range(4)) and report.tail_copies == 1
    assert report.cross_checked == 0 and fake.now < 120


def test_two_copies_that_disagree_fail_the_run(tmp_path):
    fake = FakePool({"137": {"slots": 1, "speed": 30.0}, "odd": {"slots": 1, "speed": 1.0, "garble": True}})
    # 137 is slow; its tail chunk is copied to "odd", which answers differently.
    fake.machines["odd"]["slots"] = 0  # joins late, after the queue is empty
    rows = rows_of(1)

    def late_join(refused, held_back, orig=fake.grow):
        if fake.now > 10:
            fake.machines["odd"]["slots"] = 1
        return orig(refused, held_back)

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
    assert screener.meter()[2:] == (None, 0)
    rows = rows_of(3)
    done, _, held = screener.screen(7, list(enumerate(rows)))
    assert len(done) == 3
    resident, own = held
    assert resident >= own >= 0.0
    assert screener.meter()[2:] == (7, 3)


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


# --- memory hogs to the main server (FOLLOWUPS 292) -------------------------------------


class WatchedPool(FakePool):
    """A fake pool that remembers which lots each machine was given."""

    def __init__(self, machines: dict, **kw):
        super().__init__(machines, **kw)
        self.given: list[tuple[str, list[int]]] = []

    def submit(self, slot: Slot, chunk) -> None:
        super().submit(slot, chunk)
        self.given.append((slot.node, [i for i, _ in chunk.items]))


#: About 40 acres: a lot the area estimate puts past :data:`pool.HOG_GB`.
HOG_AREA = 40 * 43560.0


def hogs_and_small(hogs: int, small: int) -> list[dict]:
    return ([{"TLID": f"H{i}", "area_sqft": HOG_AREA} for i in range(hogs)]
            + [{"TLID": f"S{i}", "area_sqft": 4000.0} for i in range(small)])


def test_a_forty_acre_lot_is_a_memory_hog_and_a_small_one_is_not():
    rows = hogs_and_small(1, 1)
    assert batch.make_chunk(0, [0], rows).need >= pool.HOG_GB > batch.make_chunk(1, [1], rows).need


def test_memory_hogs_go_only_to_the_machines_named_for_them(tmp_path):
    rows = hogs_and_small(4, 40)
    fake = WatchedPool({"137": {"slots": 1, "speed": 1.0}, "laptop": {"slots": 3, "speed": 1.0}})
    report, order, _, _ = run(fake, rows, tmp_path, chunk_size=2, hogs=("137",))
    assert sorted(order) == list(range(len(rows)))  # every lot kept once
    hog_lots = {i for i, r in enumerate(rows) if r["TLID"].startswith("H")}
    assert {node for node, lots in fake.given if hog_lots & set(lots)} == {"137"}
    # the laptop was kept busy on the small lots meanwhile ...
    assert any(node == "laptop" for node, _ in fake.given)
    # ... and the server joined them once its hogs were done
    assert any(node == "137" and not hog_lots & set(lots) for node, lots in fake.given)


def test_hogs_wait_for_a_hog_machine_still_setting_up(tmp_path):
    # rel22 (2026-12-19): a laptop was ready first and took a 4.8 GB chunk
    # before 137's slots had reported.
    rows = hogs_and_small(3, 20)
    fake = WatchedPool({"137": {"slots": 1, "speed": 1.0, "ready_at": 30.0},
                        "laptop": {"slots": 3, "speed": 1.0}})
    _, order, _, _ = run(fake, rows, tmp_path, chunk_size=2, hogs=("137",))
    assert sorted(order) == list(range(len(rows)))
    hog_lots = {i for i, r in enumerate(rows) if r["TLID"].startswith("H")}
    assert {node for node, lots in fake.given if hog_lots & set(lots)} == {"137"}
    # the laptop screened small lots while 137 set up
    assert fake.given[0][0] == "laptop"


def test_without_a_hog_machine_in_the_pool_any_machine_takes_the_hogs(tmp_path):
    rows = hogs_and_small(2, 6)
    fake = WatchedPool({"laptop": {"slots": 2, "speed": 1.0}})
    _, order, _, _ = run(fake, rows, tmp_path, chunk_size=2, hogs=("137",))
    assert sorted(order) == list(range(len(rows)))


def test_with_no_hog_machines_named_any_machine_takes_the_hogs(tmp_path):
    rows = hogs_and_small(3, 0)
    fake = WatchedPool({"137": {"slots": 1, "speed": 50.0}, "laptop": {"slots": 3, "speed": 1.0}})
    run(fake, rows, tmp_path, chunk_size=1)
    assert any(node == "laptop" for node, _ in fake.given)


def test_a_slow_hog_is_not_copied_to_a_machine_that_may_not_take_it(tmp_path):
    rows = hogs_and_small(1, 0)
    fake = WatchedPool({"137": {"slots": 1, "speed": 1000.0}, "laptop": {"slots": 2, "speed": 1.0}})
    report, order, _, _ = run(fake, rows, tmp_path, chunk_size=1, hogs=("137",), tail_min=1.0)
    assert order == [0]
    assert report.tail_copies == 0
    assert [node for node, _ in fake.given] == ["137"]


# --- busy slots: what waits, and idle memory handed back (FOLLOWUPS 320, 299) ------------


class RoomyPool(FakePool):
    """Machines of ``total`` GB whose every slot holds ``base`` GB from set-up
    and grows to its running lot's ``gb``; each lot takes its ``secs``. Counts
    the most memory a machine ever used, and says what each slot holds."""

    base = 1.0

    def __init__(self, machines: dict, rows: list[dict]):
        super().__init__(machines)
        self.rows = rows
        self.asked: list[Slot] = []
        self.homes: list[str] = []
        self.starts: list[tuple[float, str, list[str]]] = []
        self.most_used: dict[str, float] = {}

    def used(self, node: str) -> float:
        got = 0.0
        for key, slot in self.slots.items():
            if slot.node == node:
                lot = self.lot(key)
                got += max(self.base, self.rows[lot]["gb"] if lot is not None else 0.0)
        return got

    def lot(self, key: str) -> int | None:
        if key not in self.work:
            return None
        finish, chunk = self.work[key]
        left = finish - self.now
        for i, row in reversed(chunk.items):
            left -= row["secs"]
            if left <= 0:
                return i
        return chunk.items[0][0]

    def submit(self, slot: Slot, chunk) -> None:
        self.work[slot.key] = (self.now + sum(r["secs"] for _, r in chunk.items), chunk)
        self.submitted.append((slot.node, chunk.n))
        self.starts.append((self.now, slot.node, [r["TLID"] for _, r in chunk.items]))

    def meter(self, slot: Slot) -> None:
        self.asked.append(slot)

    def events(self, timeout: float) -> list[Event]:
        asked, self.asked = self.asked, []
        out = super().events(timeout)
        for name in self.machines:
            self.most_used[name] = max(self.most_used.get(name, 0.0), self.used(name))
        for ev in out:
            if ev.kind == "done":
                ev.rss = ev.own = self.base
        for slot in asked:
            if slot.key not in self.slots:
                continue
            lot = self.lot(slot.key)
            held = max(self.base, self.rows[lot]["gb"]) if lot is not None else self.base
            chunk = self.work[slot.key][1] if lot is not None else None
            done = [i for i, _ in chunk.items].index(lot) if chunk is not None else 0
            out.append(Event("memory", slot, rss=held, own=held, chunk_n=chunk.n if chunk else None, finished=done))
        for ev in out:
            if ev.slot.node in self.machines:
                ev.free_gb = self.machines[ev.slot.node]["total"] - self.used(ev.slot.node)
        return out

    def kill(self, slot: Slot) -> None:
        if slot.key in self.slots:
            self.homes.append(slot.node)
        super().kill(slot)


def roomy(tmp_path: Path, slots: int, total: float, lots: Sequence[tuple[float, float]], *, chunk_size: int = 1,
          booked: float = 1.0):
    """Run lots of ``(GB, seconds)`` on one RoomyPool machine, their memory
    booked right and the seconds of all but the first two ``booked`` times
    what they take."""
    rows = [{"TLID": f"L{k}", "area_sqft": 4356.0, "gb": gb, "secs": secs} for k, (gb, secs) in enumerate(lots)]
    book = batch.LotBook(None, {r["TLID"]: (0.1, r["secs"] * (booked if k > 1 else 1.0), r["gb"] * 1024)
                                for k, r in enumerate(rows)})
    fake = RoomyPool({"m": {"slots": slots, "speed": 1.0, "total": total}}, rows)
    kept: list[int] = []

    def chunk_of(n, indices, solo=False):
        return batch.make_chunk(n, indices, rows, book, solo)

    planned = batch.plan(rows, processes=slots, chunk_size=chunk_size, book=book, by_need=True)
    chunks = [chunk_of(n, c) for n, c in enumerate(planned)]
    report = pool.run_pool(chunks, rows, fake, STAMP, lambda n, need, done: kept.extend(i for i, _, _ in done), chunk_of,
                           iter(range(len(chunks), 10**6)), batch.Batch(lots=len(rows)), where=tmp_path,
                           clock=fake.clock, poll=1.0, log=lambda *_: None)
    assert sorted(kept) == list(range(len(rows)))
    assert fake.most_used["m"] <= total - pool.MACHINE_RESERVE_GB  # nothing was let past the reserve
    return fake, report


def test_a_big_chunk_that_must_wait_no_longer_empties_the_machine_beside_a_giant(tmp_path):
    # rel26, 2026-12-21: 137 ran a 14-hour lot and nothing else for hours, 15 GB free, because the
    # 12.6 GB chunk next in line did not fit beside it and held back every chunk of 2 GB or more.
    fake, report = roomy(tmp_path, 4, 20.0, [(6.0, 5000.0), (14.0, 60.0), *[(2.4, 100.0)] * 20])
    started = {name: t for t, _, names in fake.starts for name in names}
    assert max(started[f"L{k}"] for k in range(2, 22)) < 5000.0  # all done beside the giant ...
    assert started["L1"] >= 5000.0  # ... and the one that did not fit there followed it


@pytest.mark.parametrize("gb", [2.4, 1.5])
@pytest.mark.parametrize("booked", [0.05, 1.0, 2.0])
def test_a_big_chunk_gets_its_turn_when_what_it_waited_for_ends(tmp_path, gb, booked):
    # The 12 GB lot waits for the giant. Whatever passes it meanwhile, and however wrong the smaller
    # lots' booked times are, only what is in flight when the giant ends may still be in its way.
    fake, _ = roomy(tmp_path, 4, 20.0, [(6.0, 1000.0), (12.0, 60.0), *[(gb, 100.0)] * 150], booked=booked)
    started = {name: t for t, _, names in fake.starts for name in names}
    assert sum(t < 1000.0 for t in started.values()) > 15  # it was passed ...
    assert 1000.0 <= started["L1"] <= 1000.0 + 100.0 + 30.0  # ... but not left to the end
    assert max(started.values()) > 1500.0


def test_idle_slots_hand_their_memory_back_and_are_made_again(tmp_path):
    # Beside a 6 GB lot the idle slots hold what the next lots need (FOLLOWUPS 299): some go, others
    # work, and with the 6 GB lots done they are made again.
    fake, report = roomy(tmp_path, 8, 18.0, [(6.0, 300.0), (6.0, 300.0), *[(1.5, 100.0)] * 60])
    assert report.retired >= 1 and report.made_again >= 1
    assert len(fake.homes) >= report.retired
    assert (report.meta()["slots_retired"], report.meta()["slots_made_again"]) == (report.retired, report.made_again)


def test_idle_slots_make_room_for_the_one_lot_left(tmp_path):
    fake, report = roomy(tmp_path, 8, 24.0, [(6.0, 900.0), (6.0, 900.0)])
    assert report.retired >= 1
    assert max(t for t, _, _ in fake.starts) < 100.0  # beside the other, not after its 900 s


def test_slots_sent_home_are_not_started_again_at_once(tmp_path, monkeypatch):
    seen: list[tuple[float, dict]] = []
    grow = RoomyPool.grow

    def watched(self, refused, held_back):
        seen.append((self.now, dict(held_back)))
        return grow(self, refused, held_back)

    monkeypatch.setattr(RoomyPool, "grow", watched)
    fake, report = roomy(tmp_path, 8, 24.0, [(6.0, 600.0), (6.0, 600.0), (6.0, 600.0)])
    assert report.retired >= 1
    # Only the 6 GB lots are left to run: the regular look for new machines (every 30 s) must not undo it.
    assert any(held for _, held in seen)
    assert fake.count == 8 + report.made_again


def test_hogs_side_by_side_keep_room_for_what_they_may_outgrow(tmp_path):
    # Three 5 GB lots fit 25 GB by the reserves alone; with a share of each hog
    # kept beside them two run at a time, and the small lots still fill in round them.
    fake, _ = roomy(tmp_path, 4, 25.0, [*[(5.0, 100.0)] * 6, *[(1.05, 20.0)] * 60])
    first = [names[0] for t, _, names in fake.starts if t < 90.0]
    assert sum(name in {f"L{k}" for k in range(6)} for name in first) == 2
    assert len(first) > 6


@pytest.mark.parametrize(("total", "beside"), [(24.0, False), (30.0, True)])
def test_a_hog_starts_only_with_its_own_spare_free(tmp_path, total, beside):
    # An 8 GB lot fits 24 GB beside a 6 GB one as booked; if it outgrows that, the machine is full.
    fake, _ = roomy(tmp_path, 2, total, [(6.0, 100.0), (8.0, 100.0)])
    assert (max(t for t, _, _ in fake.starts) < 100.0) is beside


def test_a_machine_of_small_lots_works_every_slot(tmp_path):
    # A laptop at 8 slots: 14 GB, each slot 1 GB idle and at most 1.1 busy. FOLLOWUPS 299: 1.0 to 3.7 worked.
    fake, report = roomy(tmp_path, 8, 13.0, [(1.05, 50.0)] * 160)
    assert report.busy["m"] > 7.0
    assert report.retired == 0


def test_the_ray_backend_leaves_the_slots_held_back_unstarted(monkeypatch):
    backend, slot, _, ray = _ray_backend(monkeypatch)
    backend._count = 1
    ray.nodes = lambda: [{"NodeID": "n1", "Alive": True, "NodeManagerHostname": "laptop", "Resources": {"CPU": 4.0}}]
    started: list[str] = []

    class Handle:
        class hello:
            @staticmethod
            def remote():
                started.append("x")
                return f"ref{len(started)}"

    class Actor:
        @staticmethod
        def options(**kw):
            return Actor

        @staticmethod
        def remote(*args):
            return Handle

    backend._actor = Actor
    strategies = types.SimpleNamespace(NodeAffinitySchedulingStrategy=lambda node, soft: node)
    monkeypatch.setitem(sys.modules, "ray.util", types.SimpleNamespace(scheduling_strategies=strategies))
    monkeypatch.setitem(sys.modules, "ray.util.scheduling_strategies", strategies)
    assert len(backend.grow(set(), {"n1": 2})) == 1  # 4 CPUs, one slot up, two sent home
    assert len(backend.grow(set(), {"n1": 2})) == 0
    assert len(backend.grow(set(), {})) == 2


def test_screen_rows_cuts_the_chunks_for_the_slots_the_pool_offers(tmp_path):
    # rel21b (2026-12-18): planned for one process, its costliest fifty lots
    # were one chunk of 23 hours on one worker.
    rows = rows_of(200)
    seen: list[int] = []
    fake = FakePool({"137": {"slots": 4, "speed": 1.0}})

    def hook(chunks, rows_, keep, chunk_of, numbers, b, book):
        seen.append(len(chunks))
        return pool.run_pool(chunks, rows_, fake, STAMP, keep, chunk_of, numbers, b, where=tmp_path,
                             clock=fake.clock, poll=1.0, log=lambda *_: None)

    hook.slots = lambda: 16
    parts = tmp_path / "parts"
    parts.mkdir()
    frame, _, _ = batch.screen_rows(rows, parts, processes=1, chunk_size=50, init=lambda: None, initargs=(),
                                    pool=hook, log=lambda *_: None)
    assert len(frame) == 200
    assert seen == [len(batch.plan(rows, processes=16, chunk_size=50))]
    assert seen[0] > len(batch.plan(rows, processes=1, chunk_size=50))


def test_the_ray_backend_counts_the_slots_its_machines_offer(monkeypatch):
    backend, _, _, ray = _ray_backend(monkeypatch)
    ray.nodes = lambda: [
        {"NodeID": "a", "Alive": True, "NodeManagerHostname": "lot-analysis", "Resources": {"CPU": 14.0}},
        {"NodeID": "b", "Alive": True, "NodeManagerHostname": "pool-laptop", "Resources": {"CPU": 14.0}},
        {"NodeID": "c", "Alive": False, "NodeManagerHostname": "treehouse", "Resources": {"CPU": 6.0}},
    ]
    backend._caps = {"lot-analysis": 7}
    assert backend.offered() == 7 + 14
    backend._max = 10
    assert backend.offered() == 10


@pytest.mark.parametrize("argv, hogs", [
    ([], None),  # the driver's own machine
    (["--pool-hogs", "lot-analysis", "--pool-hogs", "r720"], ["lot-analysis", "r720"]),
    (["--pool-hogs", "any"], []),  # every machine
])
def test_the_bridge_names_the_machines_the_memory_hogs_go_to(tmp_path, monkeypatch, argv, hogs):
    from flats.ingest import quadfit

    seen: dict = {}
    monkeypatch.setattr(quadfit, "run", lambda out, **kw: seen.update(kw))
    assert quadfit.main(["--out", str(tmp_path / "new"), "--pool", "auto", "--no-cache", *argv]) == 0
    assert seen["pool_hogs"] == hogs


def test_a_shipped_file_is_kept_once_however_many_workers_ask(tmp_path, monkeypatch):
    monkeypatch.setattr(pool.tempfile, "gettempdir", lambda: str(tmp_path))
    a, b = pool._keep("roads.parquet", b"one"), pool._keep("roads.parquet", b"one")
    other = pool._keep("roads.parquet", b"two")
    assert a == b != other and other.read_bytes() == b"two"
    a.write_bytes(b"cut")
    assert pool._keep("roads.parquet", b"one").read_bytes() == b"one"
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["roads.parquet"] * 2


# --- workers that stay small (FOLLOWUPS 574) ------------------------------------------------


class HoardingPool(RoomyPool):
    """Workers that hold 1 GB when new and keep ``keeps`` GB more of every
    chunk they do; each lot takes its ``gb`` over whatever its worker holds."""

    keeps = 0.3

    def __init__(self, machines: dict, rows: list[dict]):
        super().__init__(machines, rows)
        self.kept_gb: dict[str, float] = {}

    def holds(self, key: str) -> float:
        lot = self.lot(key)
        return self.base + self.kept_gb.get(key, 0.0) + (self.rows[lot]["gb"] - self.base if lot is not None else 0.0)

    def used(self, node: str) -> float:
        return sum(self.holds(key) for key, slot in self.slots.items() if slot.node == node)

    def events(self, timeout: float) -> list[Event]:
        out = super().events(timeout)
        for ev in out:
            key = ev.slot.key
            if ev.kind == "done":
                self.kept_gb[key] = self.kept_gb.get(key, 0.0) + self.keeps
            if ev.kind in ("ready", "done", "memory"):
                ev.rss = ev.own = self.holds(key)
            if ev.slot.node in self.machines:
                ev.free_gb = self.machines[ev.slot.node]["total"] - self.used(ev.slot.node)
        return out


def hoarding(tmp_path, monkeypatch, lots, *, slots: int, total: float, keeps: float, restart: bool):
    monkeypatch.setattr(HoardingPool, "keeps", keeps)
    if not restart:
        monkeypatch.setattr(pool, "RESTART_GREW_GB", float("inf"))
    rows = [{"TLID": f"L{k}", "area_sqft": 4356.0, "gb": gb, "secs": secs} for k, (gb, secs) in enumerate(lots)]
    book = batch.LotBook(None, {r["TLID"]: (0.1, r["secs"], r["gb"] * 1024) for r in rows})
    fake = HoardingPool({"m": {"slots": slots, "speed": 1.0, "total": total}}, rows)
    kept: list[int] = []
    said: list[str] = []

    def chunk_of(n, indices, solo=False):
        return batch.make_chunk(n, indices, rows, book, solo)

    chunks = [chunk_of(n, c) for n, c in enumerate(batch.plan(rows, processes=slots, chunk_size=1, book=book, by_need=True))]
    report = pool.run_pool(chunks, rows, fake, STAMP, lambda n, need, done: kept.extend(i for i, _, _ in done), chunk_of,
                           iter(range(len(chunks), 10**6)), batch.Batch(lots=len(rows)), where=tmp_path,
                           clock=fake.clock, poll=1.0, log=said.append)
    assert sorted(kept) == list(range(len(rows)))  # every lot kept once, whoever was started again
    return fake, report, said


def test_a_worker_that_has_come_to_hold_too_much_is_started_again(tmp_path, monkeypatch):
    lots = [(1.2, 400.0)] * 120
    fake, report, said = hoarding(tmp_path, monkeypatch, lots, slots=6, total=13.0, keeps=0.3, restart=True)
    assert report.restarted >= 4 and report.meta()["workers_started_again"] == report.restarted
    assert any("started again" in line for line in said)
    assert report.died == 0
    (tmp_path / "b").mkdir()
    _, without, _ = hoarding(tmp_path / "b", monkeypatch, lots, slots=6, total=13.0, keeps=0.3, restart=False)
    assert report.busy["m"] > without.busy["m"] + 0.5


def test_a_worker_is_not_started_again_with_nothing_left_to_do_or_just_after_it_was_new(tmp_path, monkeypatch):
    _, report, _ = hoarding(tmp_path, monkeypatch, [(1.2, 1000.0)] * 2, slots=2, total=13.0, keeps=2.0, restart=True)
    assert report.restarted == 0  # the last chunks
    (tmp_path / "b").mkdir()
    _, report, _ = hoarding(tmp_path / "b", monkeypatch, [(1.2, 20.0)] * 12, slots=2, total=30.0, keeps=1.0, restart=True)
    assert report.restarted == 0  # under RESTART_AFTER_SECONDS


def test_what_a_worker_holds_from_before_is_no_room_for_its_next_lot(tmp_path, monkeypatch):
    """A lot booked at 3 GB takes 2 GB over a fresh worker, and over one that holds 2.5 GB as well."""
    lots = [(1.5, 50.0)] * 8 + [(3.0, 50.0)] * 8
    fake, _, _ = hoarding(tmp_path, monkeypatch, lots, slots=4, total=16.0, keeps=0.4, restart=False)
    assert fake.most_used["m"] <= 16.0 - pool.MACHINE_RESERVE_GB


def test_a_new_worker_says_what_it_holds(monkeypatch):
    backend, slot, _, ray = _ray_backend(monkeypatch)
    backend._pending = {"r": (slot.key, "hello")}
    ray.wait = lambda refs, num_returns, timeout: (list(refs), [])
    ray.get = lambda ref: (None, dict(STAMP), 9.0, "n1", 1.02)
    [ev] = backend.events(0.0)
    assert (ev.kind, ev.rss, ev.free_gb) == ("ready", 1.02, 9.0)


def test_a_shared_slot_is_never_asked_for_the_second_building(capsys) -> None:
    """A shared slot starts without the second building's own start: it would answer with the colour."""
    from flats.ingest import quadfit

    with pytest.raises(SystemExit):
        quadfit.main(["--second-building", "--pool-share", "--tlid", "1S1E01AA00100"])
    assert "cannot be asked together" in capsys.readouterr().err
