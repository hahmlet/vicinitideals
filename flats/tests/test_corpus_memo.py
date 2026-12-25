"""The suites' memory of the shipped corpus (corpus_memo.py, FOLLOWUPS 321).

A remembered answer that differs from the real one would let every other test in the
suite pass on a corpus that is not there. So: same answer as the real code, one copy per
caller, and never an answer older than the files.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest
import yaml

from flats.encode import footnotes
from flats.provenance import store as store_module
from flats.provenance.store import STORE_ROOT, ProvenanceStore, frozen
from flats.rules import loader
from flats.tests import corpus_memo as memo


def test_a_remembered_rule_file_is_what_the_loader_reads() -> None:
    for path in sorted(loader.CONFIG_ROOT.rglob("*.yaml")):
        for _ in range(2):  # worked out, then remembered
            said: list[str] = []
            real: list[str] = []
            assert loader.load_layer(path, loader.CONFIG_ROOT, said) == memo._real_load_layer(
                path, loader.CONFIG_ROOT, real
            ), path
            assert said == real, path


def test_every_caller_gets_a_rule_set_of_its_own() -> None:
    one, two = loader.load_rules(), loader.load_rules()
    name = next(k for k, layer in one.items() if layer.zones)
    one[name].zones.clear()
    assert two[name].zones and loader.load_rules()[name].zones


def _shipped(monkeypatch: pytest.MonkeyPatch, root: Path) -> Path:
    """A one-file rule tree standing where the shipped one does."""
    root.mkdir()
    monkeypatch.setattr(loader, "CONFIG_ROOT", root)
    return root / "or.yaml"


def test_a_rule_file_edited_in_place_is_read_again(tmp_path, monkeypatch) -> None:
    path = _shipped(monkeypatch, tmp_path / "jurisdictions")
    path.write_text("label: Before\nkind: state\n", encoding="utf-8")
    stamp = path.stat()
    before: list[str] = []
    loader.load_layer(path, loader.CONFIG_ROOT, before)
    path.write_text("label: Before\nkind: stale\n", encoding="utf-8")  # same length
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))  # and the same date
    after: list[str] = []
    real: list[str] = []
    got = loader.load_layer(path, loader.CONFIG_ROOT, after)
    assert got == memo._real_load_layer(path, loader.CONFIG_ROOT, real)
    assert after == real


def test_a_tests_own_areas_are_never_answered_from_memory(tmp_path, monkeypatch) -> None:
    ran = []
    monkeypatch.setattr(memo, "_real_load_layer", lambda *a: ran.append(a))
    monkeypatch.setattr(loader, "AREAS_ROOT", tmp_path)
    path = next(iter(sorted(loader.CONFIG_ROOT.rglob("*.yaml"))))
    loader.load_layer(path, loader.CONFIG_ROOT, [])
    loader.load_layer(path, loader.CONFIG_ROOT, [])
    assert len(ran) == 2


def test_an_altered_document_is_still_found(tmp_path, monkeypatch) -> None:
    from datetime import date

    monkeypatch.setattr(memo, "STORE_ROOT", tmp_path)
    monkeypatch.setattr(store_module, "STORE_ROOT", tmp_path)
    store = ProvenanceStore()
    store.save("or/x/1.txt", url="https://example.com", text="a 10 ft yard\n", retrieved=date(2026, 1, 1))
    assert store.tampered() == [] == store.tampered()
    path = tmp_path / "or/x/1.txt"
    path.write_text("a 15 ft yard\n", encoding="utf-8", newline="")
    # The edit is the same length, and the disk's clock ticks every few ms: date it a tick later.
    later = path.stat().st_mtime_ns + 1_000_000_000
    os.utime(path, ns=(later, later))
    assert store.tampered() == ["or/x/1.txt"]


def test_the_stores_check_runs_for_real_when_its_reader_is_replaced(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(memo, "_real_tampered", lambda self: calls.append(self) or ["real"])
    monkeypatch.setattr(ProvenanceStore, "load", lambda self, path: None)
    assert ProvenanceStore().tampered() == ["real"]
    monkeypatch.undo()
    monkeypatch.setattr(memo, "_real_tampered", lambda self: calls.append(self) or ["real"])
    with frozen():
        assert ProvenanceStore().tampered() == ["real"]
    assert ProvenanceStore(STORE_ROOT / "or").tampered() == ["real"]
    assert len(calls) == 3


def test_yaml_is_the_same_object_shape_and_nobody_elses() -> None:
    text = "a: &x [1, 2.5, yes, null, 2026-01-02, '08']\nb: *x\n" + "# pad\n" * memo.SMALL
    real = memo._real_safe_load(text)
    one, two = yaml.safe_load(text), yaml.safe_load(text)
    assert one == two == real and [type(v) for v in one["a"]] == [type(v) for v in real["a"]]
    assert one["a"] is one["b"]
    one["a"].clear()
    assert two["a"] and yaml.safe_load(text)["a"]


def test_yaml_that_does_not_parse_still_raises_every_time() -> None:
    bad = "a: [1, 2\n" + "b: 1\n" * memo.SMALL
    for _ in range(2):
        with pytest.raises(yaml.YAMLError):
            yaml.safe_load(bad)


def test_a_remembered_census_is_the_real_one() -> None:
    store = ProvenanceStore()
    longest = sorted(store.documents()[::40], key=lambda p: -len(store.load(p).text))[:12]
    for doc in longest:
        text = store.load(doc).text
        real = memo._real_census(text, layer="l", doc=doc)
        assert footnotes.census(text, layer="l", doc=doc) == real
        assert footnotes.census(text, layer="l", doc=doc) == real
        assert footnotes.census(text, layer="l", doc="other.txt").doc == "other.txt"


def test_the_tree_signature_sees_an_edit_a_new_file_and_a_deletion(tmp_path) -> None:
    (tmp_path / "a").mkdir()
    file = tmp_path / "a" / "x.txt"
    file.write_text("one", encoding="utf-8")
    seen = {memo.tree(tmp_path)}
    file.write_text("three", encoding="utf-8")
    seen.add(memo.tree(tmp_path))
    (tmp_path / "a" / "y.txt").write_text("", encoding="utf-8")
    seen.add(memo.tree(tmp_path))
    file.unlink()
    seen.add(memo.tree(tmp_path))
    assert len(seen) == 4


def test_the_census_fixture_watches_the_stored_documents(qualified_rows, monkeypatch) -> None:
    """Its key once named a folder that no longer exists, so an edited document was missed."""
    looked = []
    real = memo.tree
    monkeypatch.setattr(memo, "tree", lambda *roots: looked.extend(roots) or real(*roots))
    qualified_rows()
    assert STORE_ROOT in looked and all(Path(root).is_dir() for root in looked)


def test_a_batched_ledger_says_what_the_ledger_says_and_keeps_nothing(tmp_path) -> None:
    from datetime import date

    from flats.encode import crossrefs

    store = ProvenanceStore(tmp_path)
    store.save("or/x/1.txt", url="https://example.com", text="a\n", retrieved=date(2026, 1, 1))
    seen = []

    @memo._batched
    def ledger(boom: bool = False) -> str:
        seen.append(store_module._FROZEN is not None)
        if boom:
            raise ValueError
        return store.load("or/x/1.txt").text

    assert ledger() == "a\n"
    store.save("or/x/1.txt", url="https://example.com", text="b\n", retrieved=date(2026, 1, 1))
    assert ledger() == "b\n"
    with pytest.raises(ValueError):
        ledger(boom=True)
    assert seen == [True] * 3 and store_module._FROZEN is None and not memo._batching
    with memo._switch:  # another thread's batch is open: read for real, and leave it be
        assert ledger() == "b\n"
    assert seen[-1] is False and store_module._FROZEN is None
    layer = min(loader.load_rules().values(), key=lambda layer: -len(layer.zones))
    assert crossrefs.dangling(layer) == crossrefs.dangling.__wrapped__(layer)


def test_every_batched_ledger_is_still_there() -> None:
    for module, names in memo.BATCHES.items():
        for name in names:
            assert hasattr(getattr(importlib.import_module(module), name), "__wrapped__")
