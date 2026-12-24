"""Set-up readings made faster, answering as they did (FOLLOWUPS 509)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from flats.ingest import batch
from flats.provenance.store import INDEX, ProvenanceError, ProvenanceStore, sha256

pytestmark = pytest.mark.unit


def _slow_tampered(store: ProvenanceStore) -> list[str]:
    """Every document loaded whole, its book with it."""
    bad = []
    for path in sorted(set(store.documents()) | store.proofs()):
        try:
            doc = store.load(path)
        except ProvenanceError:
            bad.append(path)
            continue
        if sha256(doc.text) != doc.sha256:
            bad.append(path)
    return bad


def _cut(root: Path, book: str) -> ProvenanceStore:
    store = ProvenanceStore(root)
    store.save(f"or/x/{book}.txt", url="u", text="one\ntwo\n", retrieved=date(2026, 1, 1))
    folder = root / "or" / "x" / book
    folder.mkdir()
    rows = []
    for n, words in enumerate(("one\n", "two\n"), start=1):
        (folder / f"{n}.txt").write_text(words, encoding="utf-8", newline="")
        rows.append([str(n), n, n, f"{book}/{n}.txt", sha256(words), []])
    index = root / "or" / "x" / INDEX
    held = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else {"documents": {}}
    held["documents"][f"{book}.txt"] = {"sections": rows}
    index.write_text(json.dumps(held), encoding="utf-8")
    return ProvenanceStore(root)


def test_a_changed_section_or_book_is_still_found(tmp_path) -> None:
    for book in ("a", "b", "c"):
        store = _cut(tmp_path, book)
    assert store.tampered() == _slow_tampered(store) == []
    (tmp_path / "or/x/a/1.txt").write_text("0ne\n", encoding="utf-8", newline="")
    (tmp_path / "or/x/b.txt").write_text("one\ntw0\n", encoding="utf-8", newline="")
    (tmp_path / "or/x/c.txt.meta.json").unlink()
    (tmp_path / "or/x/loose.txt").write_text("no sidecar", encoding="utf-8")
    store = ProvenanceStore(tmp_path)
    assert store.tampered() == _slow_tampered(store)
    # The altered section; the altered book, not its sections; the book that
    # does not load, with every section of it; and the document with no hash.
    assert set(store.tampered()) == {
        "or/x/a/1.txt", "or/x/b.txt", "or/x/c.txt", "or/x/c/1.txt", "or/x/c/2.txt", "or/x/loose.txt",
    }


def test_the_package_digest_is_the_one_it_was(tmp_path) -> None:
    for name in ("a.py", "a/z.py", "a-b/c.py", "a.b/c.py", "a/__pycache__/z.pyc", "tests/t.py", "x/tests/t.py", "x/y.pyc"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(name, encoding="utf-8")
    h = hashlib.sha256()
    for path in sorted(p for p in tmp_path.rglob("*") if p.is_file()):
        rel = path.relative_to(tmp_path)
        if rel.parts[0] == "tests" or "__pycache__" in rel.parts or path.suffix == ".pyc":
            continue
        h.update(rel.as_posix().encode("utf-8") + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    assert batch._package_digest(tmp_path) == h.hexdigest()
    stamp = batch._package_stamp(tmp_path)
    (tmp_path / "tests/t.py").write_text("other", encoding="utf-8")
    assert batch._package_stamp(tmp_path) == stamp
    (tmp_path / "a.py").write_text("other", encoding="utf-8")
    assert batch._package_stamp(tmp_path) != stamp
