"""The proof panel (FOLLOWUPS 300, step 0): the stored list is well formed, and lots are chosen for what they show."""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from flats.ingest import panel

ROOT = Path(__file__).resolve().parents[2]


def _proof():
    spec = importlib.util.spec_from_file_location("panel_proof", ROOT / "scripts" / "pool" / "panel_proof.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass looks its module up by name
    spec.loader.exec_module(module)
    return module


proof = _proof()


def test_the_stored_panel_is_well_formed():
    with open(panel.PANEL, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["TLID", "why"]
    lots = [r[0] for r in rows[1:]]
    assert all(len(r) == 2 and r[1].strip() for r in rows[1:]), "a lot without a reason"
    assert 1500 <= len(lots) <= 2300
    assert lots == sorted(set(lots)), "sorted, each lot once"
    # Exact spellings: Multnomah's has two spaces before its dash, and none is trimmed.
    odd = [t for t in lots if not re.fullmatch(r"[0-9A-Z]+(?: *-\d{5}| +\d{5})?", t)]
    assert odd == []
    assert any("  -" in t for t in lots)
    # No lot twice under two spellings.
    assert len({re.sub(r"\s", "", t) for t in lots}) == len(lots)


def test_both_readers_of_the_panel_agree_on_it():
    from flats.ingest.answers_diff import listed

    assert list(panel.read_panel()) == listed(panel.PANEL) == proof.tlids(panel.PANEL)


def test_an_answer_names_what_it_shows():
    row = {
        "TLID": "x", "jurisdiction": "canby", "zone": "R-1", "colour": "yellow", "tier": "corner",
        "reasons": "A,B", "if_signed_reasons": "", "side_street_lane": True, "head": float("nan"),
        "flags": json.dumps([{"code": "SAG", "by": "EDGE"}]), "binds": json.dumps([{"check": "fit_ft"}]),
        "observed": json.dumps({"alley_at_rear": False}), "access_json": None,
        "drawing": json.dumps({"fits": True, "lane": [[0, 0]], "court_shape": "L"}),
        "foundation_cap": json.dumps({"state": "fits", "words": "free text", "stair_room": {"hits": [{"hits": "court"}]}}),
    }
    got = panel.facets(row)
    assert {"place:canby", "zone:canby/R-1", "place+colour:canby/yellow", "reason:A", "reason:B", "flag:SAG|EDGE",
            "check:fit_ft", "fact:alley_at_rear=False", "doors:foundation.state=fits",
            "doors:foundation.stair_room.hits.hits=court", "drive:side street, straight lane, L, fits"} <= got
    assert not [f for f in got if "free text" in f or f.startswith("head") or f.endswith(":")]


def test_every_facet_is_held_twice_or_by_every_lot_that_has_it():
    shows = {f"lot{i}": {"all", f"half{i % 2}", *(["rare"] if i == 7 else [])} for i in range(20)}
    taken, why = panel.choose(shows, {"lot3": 50.0}, first=["lot3", "not a candidate"])
    held = [f for lot in taken for f in shows[lot]]
    assert taken[0] == "lot3" and "lot7" in taken and held.count("half0") >= 2 and held.count("half1") >= 2
    assert len(taken) <= 5 and "rare" in why["lot7"]


def test_the_choice_keeps_to_its_budget_and_prefers_cheap_lots():
    shows = {"dear": {"a", "b"}, "cheap": {"a", "b"}, "cheap2": {"a", "b"}}
    assert panel.choose(shows, {"dear": 100.0, "cheap": 1.0, "cheap2": 1.0})[0] == ["cheap", "cheap2"]
    assert panel.choose({"dear": {"a"}}, {"dear": 100.0}, budget=50.0)[0] == []


def test_the_proof_reads_its_machines_from_the_pools_own_file(tmp_path):
    source = (ROOT / "scripts" / "pool" / "panel_proof.py").read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", source), "an address in the code"
    config = tmp_path / "machines.json"
    config.write_text(json.dumps({"machines": [
        {"name": "server", "host": "head", "address": "local"}, {"name": "l", "host": "helper", "address": "there"}]}))
    assert proof.machines(config) == ("head", {"helper": "there"})
    command = proof.bridge(Path("/c"), Path("/o"), Path("/l"), Path("/k"), Path("/t"), ["head", "helper"], {"head": 2},
                           proof.Inputs())
    assert "--pool-slots=head=2" in command and "--pool-slots=helper=1" in command


def test_a_proof_waits_for_scans_and_takes_one_trial_slot(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    lock, wants = tmp_path / "heavy.lock", tmp_path / "scan_wants"
    slots = [(tmp_path / "slot.1", {"a": 1}), (tmp_path / "slot.2", {"a": 2})]

    class Waited(Exception):
        pass

    def turn(monkey):
        monkey.setattr(proof.time, "sleep", lambda _: (_ for _ in ()).throw(Waited()))
        return proof.pool_turn(5, lock, wants, slots, tmp_path / "wait")

    with pytest.MonkeyPatch.context() as monkey:
        with turn(monkey) as first, turn(monkey) as second:
            assert (first, second) == ({"a": 1}, {"a": 2})
            with pytest.raises(Waited), turn(monkey):
                pass
            with open(lock, "a") as scan, pytest.raises(BlockingIOError):
                fcntl.flock(scan, fcntl.LOCK_EX | fcntl.LOCK_NB)
        wants.touch()
        with pytest.raises(Waited), turn(monkey):
            pass
        wants.unlink()
        with open(lock, "a") as scan:
            fcntl.flock(scan, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with pytest.raises(Waited), turn(monkey):
                pass
        with turn(monkey) as again:
            assert again == {"a": 1}


def test_the_shortest_waiting_list_goes_first_and_a_long_wait_before_any(tmp_path):
    mine, other, now = tmp_path / "0", tmp_path / str(proof.os.getpid()), int(proof.time.time())
    mine.write_text(f"900 {now}")
    assert proof._first(tmp_path, mine)
    other.write_text(f"40 {now}")
    if Path("/proc", other.name).exists():
        assert not proof._first(tmp_path, mine)
        mine.write_text(f"900 {now - proof.PATIENCE - 9}")
        assert proof._first(tmp_path, mine)
        (tmp_path / "99999999").write_text(f"1 {now}")  # its process is gone
        mine.write_text(f"30 {now}")
        assert proof._first(tmp_path, mine) and not (tmp_path / "99999999").exists()


def test_a_long_list_is_screened_in_parts_none_over_the_cap():
    lots = [f"lot{i}" for i in range(1906)]
    parts = proof.parts_of(lots)
    assert [len(p) for p in parts] == [953, 953] and sorted(sum(parts, [])) == sorted(lots)
    assert proof.parts_of(lots[:1000]) == [lots[:1000]]


def test_a_code_copy_removed_during_a_screen_is_no_proof(tmp_path, monkeypatch):
    pd = pytest.importorskip("pandas")
    code, taken = tmp_path / "wt", []

    def screened(at, out, lots, *_, **__):
        out.mkdir()
        for table in ("lots.parquet", "timings.parquet"):
            pd.DataFrame({"TLID": lots}).to_parquet(out / table)
        for name in ("meta.json", "run.log"):
            (out / name).write_text("{}")
        if taken:
            code.rename(tmp_path / "gone")
            code.mkdir()  # made again: the same place, another copy

    code.mkdir()
    monkeypatch.setattr(proof, "checked_out", lambda name: (name, code))
    monkeypatch.setattr(proof, "pool_turn", lambda n: proof.contextlib.nullcontext({}))
    monkeypatch.setattr(proof, "screen", screened)
    monkeypatch.setattr(proof, "MOST_LOTS", 2)
    ask = dict(trace=False, fresh_roads=False)
    proof.screen_all("sha", tmp_path / "out", ["a", "b", "c"], "2026-12-23", proof.Inputs(), **ask)
    assert sorted(pd.read_parquet(tmp_path / "out" / "lots.parquet")["TLID"]) == ["a", "b", "c"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "wt"]
    with pytest.raises(proof.NoProof):  # no list is the whole county to the screen
        proof.screen_all("sha", tmp_path / "out0", [], "2026-12-23", proof.Inputs(), **ask)
    taken.append(True)
    with pytest.raises(proof.NoProof):
        proof.screen_all("sha", tmp_path / "out2", ["a"], "2026-12-23", proof.Inputs(), **ask)
    assert not (tmp_path / "out2").exists()


def test_kept_answers_are_not_used_once_what_made_them_moved(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a").write_text("1")
    first = proof.stamp([tmp_path / "in"], ["x"], "2026-12-22", "p=1")
    assert first == proof.stamp([tmp_path / "in"], ["x"], "2026-12-22", "p=1")
    others = [proof.stamp([tmp_path / "in"], ["x", "y"], "2026-12-22", "p=1"),
              proof.stamp([tmp_path / "in"], ["x"], "2027-01-01", "p=1"),
              proof.stamp([tmp_path / "in"], ["x"], "2026-12-22", "p=2")]
    (tmp_path / "in" / "a").write_text("22")
    others.append(proof.stamp([tmp_path / "in"], ["x"], "2026-12-22", "p=1"))
    assert len({first, *others}) == 5


def test_no_proof_is_never_mistaken_for_an_answer():
    with pytest.raises(SystemExit) as stopped:
        raise proof.NoProof("why")
    assert stopped.value.code == 3
