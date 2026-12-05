"""Every stored proof document is cut at intake or explicitly accounted for."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

FLATS = Path(__file__).resolve().parents[1]
DOCS = FLATS / "provenance" / "docs"
ALLOWLIST = FLATS / "config" / "uncut_documents.yaml"


def _inventory(root: Path) -> tuple[set[str], set[str]]:
    """Collect proof-copy names and indexed names, never section-file contents."""
    stored: set[str] = set()
    cut: set[str] = set()
    states = (p for p in root.iterdir() if p.is_dir())
    for state in states:
        counties = [p for p in state.iterdir() if p.is_dir()]
        cities = [p for county in counties for p in county.iterdir() if p.is_dir()]
        for folder in [state, *counties, *cities]:
            stored.update(p.relative_to(root).as_posix() for p in folder.glob("*.txt") if p.is_file())
            index = folder / "sections.json"
            if index.is_file():
                documents = json.loads(index.read_text(encoding="utf-8"))["documents"]
                cut.update((folder / name).relative_to(root).as_posix() for name in documents)
    return stored, cut


def _differences(root: Path, allowed: set[str]) -> tuple[set[str], set[str]]:
    stored, cut = _inventory(root)
    return stored - cut - allowed, allowed - (stored - cut)


def test_stored_documents_are_cut_or_explicitly_allowed() -> None:
    allowed = yaml.safe_load(ALLOWLIST.read_text(encoding="utf-8"))
    assert isinstance(allowed, dict), "The uncut document allow-list must be a mapping."
    assert all(
        isinstance(path, str)
        and isinstance(reason, str)
        and re.fullmatch(r"[a-z]+(?:-[a-z0-9]+)*", reason)
        for path, reason in allowed.items()
    ), "Each allow-list entry needs a document path and a one-word reason."
    missing, stale = _differences(DOCS, set(allowed))
    assert not (missing or stale), (
        "Cut documents at intake (python -m flats.encode.recut / the section cutter) "
        "or list them in flats/config/uncut_documents.yaml with a reason; "
        "remove stale entries when a document is gone or cut.\n"
        f"Unlisted: {sorted(missing)}\nStale: {sorted(stale)}"
    )


def test_guard_detects_new_and_stale_documents(tmp_path: Path) -> None:
    state = tmp_path / "or"
    city = state / "county" / "city"
    chapter = city / "chapter"
    chapter.mkdir(parents=True)
    for path in [
        state / "state.txt",
        city / "new.txt",
        city / "already-cut.txt",
        city / "known.txt",
        chapter / "section.txt",
        city / "new.meta.json",
        city / "new.pages.json",
    ]:
        path.touch()
    (city / "sections.json").write_text(
        json.dumps({"documents": {"already-cut.txt": {}}}), encoding="utf-8"
    )
    missing, stale = _differences(
        tmp_path,
        {"or/county/city/known.txt", "or/county/city/already-cut.txt", "or/county/city/gone.txt"},
    )
    assert missing == {"or/state.txt", "or/county/city/new.txt"}
    assert stale == {"or/county/city/already-cut.txt", "or/county/city/gone.txt"}
