"""One loaded copy of the inputs a machine, its workers forked from it (FOLLOWUPS 320)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from flats.ingest import nest, pool

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="forks, as only the pool's machines do")

LOADED: dict = {}


def load(marks: Path, *_) -> None:
    """The shared part: says that it ran, and holds 60 MB."""
    with open(marks / "loads", "a", encoding="utf-8") as fh:
        fh.write(f"{os.getpid()}\n")
    LOADED["big"] = bytearray(os.urandom(1024)) * (60 * 1024)


def load_open(marks: Path, *_) -> None:
    LOADED["file"] = open(marks / "loads", "a", encoding="utf-8")


def own(marks: Path, *_) -> None:
    LOADED["mine"] = os.getpid()


def screen(i: int, row: dict) -> tuple[list[dict], dict]:
    if row.get("bad"):
        raise ValueError("a lot that raises")
    time.sleep(row.get("sleep", 0.0))
    return [{"_row": i, "TLID": row["TLID"], "size": len(LOADED["big"])}], {"pid": os.getpid(), "mine": LOADED["mine"]}


@pytest.fixture(autouse=True)
def short(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    monkeypatch.setattr(nest, "LINGER_SECONDS", 3.0)
    monkeypatch.setattr(nest.tempfile, "gettempdir", lambda: str(tmp_path))


def spec_of(tmp_path: Path, init: str = "load") -> dict:
    here = "flats.tests.test_nest"
    return {"init": f"{here}:{init}", "initargs": (tmp_path,), "own": f"{here}:own", "screen": f"{here}:screen",
            "inputs": {"dem": None}}


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def wait_for(what, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


def test_two_slots_share_one_loaded_copy_and_open_their_own(tmp_path):
    a, said_a = nest.join("t", spec_of(tmp_path), {})
    b, said_b = nest.join("t", spec_of(tmp_path), {})
    assert len((tmp_path / "loads").read_text().split()) == 1
    assert said_a["pid"] != said_b["pid"]
    assert pool.stamp_mismatch(pool.stamp({"dem": None}), said_a["stamp"]) == []
    for conn, said in ((a, said_a), (b, said_b)):
        conn.send([(0, {"TLID": "x"}), (1, {"TLID": "y"})])
        got = [conn.recv() for _ in range(2)]
        assert [(kind, lot[0], lot[1][0]["TLID"]) for kind, lot in got] == [("lot", 0, "x"), ("lot", 1, "y")]
        assert {lot[2]["mine"] for _, lot in got} == {said["pid"]}
        resident, own_gb = pool.held_gb(said["pid"])
        assert resident > own_gb + 0.05  # the 60 MB is counted in what it holds, and is not its own
    a.close()
    b.close()


def test_a_worker_ends_with_its_slot_in_the_middle_of_a_lot(tmp_path):
    conn, said = nest.join("t", spec_of(tmp_path), {})
    conn.send([(0, {"TLID": "x", "sleep": 600.0})])
    time.sleep(0.3)
    assert alive(said["pid"])
    conn.close()
    assert wait_for(lambda: not alive(said["pid"]))
    again, said = nest.join("t", spec_of(tmp_path), {})  # and the nest goes on
    assert len((tmp_path / "loads").read_text().split()) == 1
    again.close()


def test_a_nest_with_no_worker_left_goes_and_the_next_slot_starts_another(tmp_path):
    conn, _ = nest.join("t", spec_of(tmp_path), {})
    time.sleep(4.0)  # longer than it waits: a slot at work keeps it
    assert (tmp_path / "flats-nest-t").exists()
    conn.close()
    assert wait_for(lambda: not list(tmp_path.glob("flats-nest-*")))
    again, _ = nest.join("t", spec_of(tmp_path), {})
    assert len((tmp_path / "loads").read_text().split()) == 2
    again.close()


def test_a_slot_whose_worker_dies_hears_of_it(tmp_path):
    conn, said = nest.join("t", spec_of(tmp_path), {})
    conn.send([(0, {"TLID": "x", "sleep": 600.0})])
    os.kill(said["pid"], 9)
    with pytest.raises((EOFError, OSError)):
        conn.recv()


def test_a_lot_that_raises_says_so_and_the_worker_goes_on(tmp_path):
    conn, _ = nest.join("t", spec_of(tmp_path), {})
    conn.send([(0, {"TLID": "x", "bad": True}), (1, {"TLID": "y"})])
    kind, text = conn.recv()
    assert kind == "error" and "a lot that raises" in text
    conn.send([(2, {"TLID": "z"})])
    assert conn.recv()[1][0] == 2
    conn.close()


def test_a_nest_with_a_file_open_does_not_serve(tmp_path):
    with pytest.raises(nest.NestFailed, match="files are open"):
        nest.join("t", spec_of(tmp_path, "load_open"), {})


def test_a_shipped_file_that_arrived_wrong_is_in_the_stamp(tmp_path):
    spec = {**spec_of(tmp_path), "initargs": (tmp_path, Path("roads.parquet"))}
    conn, said = nest.join("t", spec, {1: ("roads.parquet", b"cut short", "not its digest")})
    assert pool.stamp_mismatch(pool.stamp({"dem": None}), said["stamp"]) == ["inputs"]
    conn.close()


def test_a_slot_with_a_nest_screens_and_weighs_its_worker(tmp_path):
    spec = spec_of(tmp_path)
    slot = pool._Screener(spec["init"], spec["initargs"], {}, spec["inputs"], spec["screen"],
                          {"token": "t", "own": spec["own"]})
    assert slot._setup_error is None
    assert pool.stamp_mismatch(pool.stamp({"dem": None}), slot._stamp) == []
    done, _, (resident, own_gb) = slot.screen(7, [(3, {"TLID": "x"}), (4, {"TLID": "y"})])
    assert [(i, records[0]["TLID"]) for i, records, _ in done] == [(3, "x"), (4, "y")]
    assert done[0][2]["pid"] == slot._worker_pid != os.getpid()
    assert resident > 0.05 and own_gb > 0.0
    assert slot.meter()[2:] == (7, 2)
    slot._worker.close()


def test_a_slot_whose_nest_loaded_other_inputs_is_refused(tmp_path, monkeypatch):
    conn, said = nest.join("t", spec_of(tmp_path), {})
    conn.close()
    real = pool.stamp
    monkeypatch.setattr(pool, "stamp", lambda *a, **k: {**real(*a, **k), "code": "edited since"})
    spec = spec_of(tmp_path)
    slot = pool._Screener(spec["init"], spec["initargs"], {}, spec["inputs"], spec["screen"],
                          {"token": "t", "own": spec["own"]})
    assert pool.stamp_mismatch({**real({"dem": None})}, slot._stamp) == ["code"]
    assert pool.stamp_mismatch({**real({"dem": None}), "code": "edited since"}, slot._stamp) == ["code"]
    slot._worker.close()


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("FLATS_POOL_RAY_TEST"),
                    reason="starts a real Ray cluster (~1 min); set FLATS_POOL_RAY_TEST=1 to run it")
def test_slots_on_real_ray_share_a_nest_and_take_their_workers_with_them(tmp_path):
    pytest.importorskip("ray")
    from flats.ingest import batch

    spec = spec_of(tmp_path)
    backend = pool.RayBackend(
        "local", spec["init"], spec["initargs"], {"dem": None}, max_slots=2, screen=spec["screen"], own=spec["own"],
        ray_init={"num_cpus": 2, "include_dashboard": False,
                  "runtime_env": {"env_vars": {"PYTHONPATH": os.environ["PYTHONPATH"]}}},
    )
    try:
        slots = backend.grow(set(), {})
        ready: list = []
        assert wait_for(lambda: ready.extend(backend.events(0.5)) or len(ready) == 2, 120.0)
        assert [ev.kind for ev in ready] == ["ready", "ready"], [ev.text for ev in ready]
        assert len((tmp_path / "loads").read_text().split()) == 1

        def events(kind: str) -> list:
            return [ev for ev in backend.events(0.5) if ev.kind == kind]

        def run(slot, n: int, **row):
            backend.submit(slot, batch.make_chunk(n, [0], [{"TLID": "x", **row}], None))

        pids = {}
        for n, slot in enumerate(slots):
            run(slot, n)
            got: list = []
            assert wait_for(lambda got=got: got.extend(events("done")) or got, 30.0)
            pids[slot.key] = got[0].done[0][2]["pid"]
            assert got[0].rss > got[0].own
        # Killed by Ray in the middle of a lot, the slot takes its worker with it ...
        run(slots[0], 2, sleep=600.0)
        time.sleep(1.0)
        backend.kill(slots[0])
        assert wait_for(lambda: not alive(pids[slots[0].key]))
        # ... and a worker that is killed takes its slot: one death.
        run(slots[1], 3, sleep=600.0)
        time.sleep(1.0)
        os.kill(pids[slots[1].key], 9)
        died: list = []
        assert wait_for(lambda: died.extend(events("died")) or died, 60.0)
        assert [ev.slot.key for ev in died] == [slots[1].key]
        # Slots made again are workers of the same nest.
        assert len(backend.grow(set(), {})) == 2
        ready.clear()
        assert wait_for(lambda: ready.extend(events("ready")) or len(ready) == 2, 120.0)
        assert len((tmp_path / "loads").read_text().split()) == 1
    finally:
        backend.close()


def test_what_the_quadfit_workers_share_is_what_each_would_load(monkeypatch):
    """The nest loads what a worker does, and reads ahead only maps a worker reads when it is asked (FOLLOWUPS 574)."""
    from flats.ingest import quadfit, stream_setback

    said: list = []
    monkeypatch.setattr(quadfit, "_load_shared", lambda *a: said.append(("shared", a)))
    monkeypatch.setattr(quadfit, "_open_terrain", lambda *a: said.append(("terrain", a)))
    quadfit._init_worker(1.0, None, None, None)
    args = (1.0, None, None, None, None, None, None)
    assert said == [("shared", args), ("terrain", args)]
    said.clear()
    quadfit._load_to_share(*args)
    assert said == [("shared", args)]
    assert stream_setback.held.cache_info().currsize == 1 and quadfit._washington_snr.cache_info().currsize == 1
    assert quadfit.load_edged_area.cache_info().currsize >= len({t.file for t in quadfit.TRACED})
