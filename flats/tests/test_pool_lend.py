"""Lending idle pool machines to Factory-Sim (FOLLOWUPS 529): its queue and its keep-off rule."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("fcntl")  # runs on Linux machines only
LEND = Path(__file__).resolve().parents[2] / "scripts" / "pool" / "lend"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"lend_{name}", LEND / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def q(tmp_path, monkeypatch):
    mod = load("q")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "MACHINE_MAX", (8.0, 10.0))
    return mod


def job(**kw) -> dict:
    base = {"commit": "c" * 40, "command": "x", "cores": 4, "mem_gb": 4, "priority": "normal"}
    return {**base, "machines": [], **kw}


def test_urgent_first_and_old_background_moves_up(q):
    old = q.add(job(priority="background"), 0.0)
    normal = q.add(job(), 90000.0)
    urgent = q.add(job(priority="urgent"), 90001.0)
    order = [q.claim("m", 8, 10, 90002.0)["id"] for _ in range(3)]
    assert order == [urgent, old, normal]


def test_nothing_overtakes_a_job_whose_turn_it_is(q):
    big = q.add(job(cores=8), 0.0)
    q.add(job(cores=1), 1.0)
    assert q.claim("m", 4, 10, 2.0) is None
    assert q.claim("m", 8, 10, 2.0)["id"] == big


def test_a_job_that_never_fits_here_does_not_block_the_machine(q):
    q.add(job(mem_gb=50), 0.0)
    q.add(job(machines=["other"]), 0.5)
    small = q.add(job(), 1.0)
    assert q.claim("m", 8, 10, 2.0)["id"] == small


def test_a_stopped_job_is_queued_again_with_the_reason_kept(q):
    i = q.add(job(), 0.0)
    q.claim("m", 8, 10, 1.0)
    assert q.end(i, 1, {"outcome": "stopped: a scan"}, 2.0) == "queued"
    again = q.claim("m", 8, 10, 3.0)
    assert [a["outcome"] for a in again["attempts"]] == ["stopped: a scan", None]
    assert q.end(i, 1, {"outcome": "done"}, 4.0) == "ignored"  # the old attempt has no say
    assert q.end(i, 2, {"outcome": "failed"}, 5.0) == "failed"
    assert q.claim("m", 8, 10, 6.0) is None  # a failure is never retried


def test_a_lost_machine_gives_its_job_up_and_is_told_to_stop(q):
    i = q.add(job(), 0.0)
    q.claim("m", 8, 10, 1.0)
    assert q.beat(i, 1, 60.0) == "go"
    assert q.claim("n", 8, 10, 60.0 + q.LOST_S + 1)["id"] == i
    assert q.beat(i, 1, 700.0) == "stop"


@pytest.mark.parametrize("bad", ["", "../x", "1;id", "1225-1\n", "a'b", "1 2"])
def test_a_job_number_or_commit_that_could_be_a_path_or_a_command_is_refused(q, bad):
    with pytest.raises(SystemExit):
        q.path(bad)
    with pytest.raises(SystemExit):
        q.add(job(commit=bad), 0.0)


def test_a_job_name_is_only_ever_text(q):
    i = q.add(job(name="Steph's $(id); rm"), 0.0)
    assert q.load(i)["name"] == "Steph's $(id); rm"


RAYLET = (0, 140, "/root/x/raylet/raylet --raylet_socket_name")
AGENT = (0, 60, "ray::RuntimeEnvAgent")


@pytest.mark.parametrize(
    ("procs", "off"),
    [
        ([RAYLET, AGENT], None),
        ([RAYLET, AGENT, (0, 50, "ray::Slot.run")], "scan"),
        ([RAYLET, AGENT, (0, 900, "python -m flats.ingest.quadfit")], "job"),
        ([RAYLET, AGENT, (999, 900, "python -m factory_sim")], None),
        ([AGENT], "cannot tell"),
        ([], "cannot tell"),
    ],
)
def test_factory_keeps_off_whenever_flats_is_here_or_it_cannot_tell(procs, off):
    why = load("runner").flats_here(procs)
    assert (why is None) if off is None else (off in why)
