"""The 3D home viewer's public folder holds the viewer and nothing about the home.

``app/static/`` is served to anyone, signed in or not. A home's parts, sizes and stock codes, and any
price, may come only through the signed-in data route. So the folder holds the files its own list
names, unchanged since Factory-Sim built them, and the script and styles written there name nothing
of the home. The three.js drawing library is somebody else's public code: it is held to its hash and
its version, not read for words.

The rules are proved on planted leaks as well, since a rule that finds nothing may be a rule that
cannot find anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "app" / "static"
FOLDER = STATIC / "home-viewer"
FIXTURES = ROOT / "tests" / "fixtures" / "factory"
SAMPLE = json.loads((FIXTURES / "viewer-home-small.json").read_text(encoding="utf-8"))
OURS = {"README.md", ".gitattributes"}  # written here, beside what Factory-Sim built
LIBRARY = re.compile(r"three-[a-z0-9.-]*\.(js|txt)")

RULES = {
    "a price": re.compile(r"\$\s?\d[\d,]*\.\d\d(?!\d)|\$\s?\d{2,}|\$\s?\d{1,3}(,\d{3})+|\bUSD\b"),
    "a word about money": re.compile(  # also inside unit_price and unitPrice; "margin" is a style's word
        r"(?<![A-Za-z])(?i:prices?|costs?|suppliers?|quotes?|dollars?|wages?)(?![a-z])"
        r"|(?<=[a-z])(Price|Cost|Supplier|Quote|Dollar|Wage)s?(?![a-z])"
    ),
    "an e-mail address": re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}"),
    "a stock code": re.compile(r"\b[A-Z]{3}-\d\d\b"),
    "a plan's key": re.compile(r"\bpod\d+x\d+|\b[a-z]\w*@\d+\b"),
    "a home size": re.compile(r"\b\d{2,3}(\.\d+)?x\d{2,3}(\.\d+)?\b"),
    "a run of numbers": re.compile(r"(-?\d*\.?\d+\s*,\s*){11,}-?\d"),
}


def _texts(v) -> set[str]:
    if isinstance(v, dict):
        return set().union(*map(_texts, v.values()))
    if isinstance(v, list):
        return set().union(*map(_texts, v)) if v else set()
    return {v} if isinstance(v, str) else set()


# What the home itself says: every name, measure and note long enough to be its own.
HOME_WORDS = {t for t in _texts(SAMPLE) if len(t) >= 12}


def leaks(text: str) -> list[str]:
    """What this text gives away, by rule."""
    found = [f"{name}: {m.group(0)[:60]}" for name, rule in RULES.items() if (m := rule.search(text))]
    return found + [f"the home's own words: {w[:60]}" for w in sorted(HOME_WORDS) if w in text]


def faults(folder: Path) -> list[str]:
    """Everything wrong with a viewer folder; empty for one that is safe to serve to anyone."""
    here = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    listing = here.get("home-viewer.json")
    built = json.loads(listing.read_text(encoding="utf-8")).get("files", {}) if listing else {}
    named = OURS | set(built) | ({"home-viewer.json"} if listing else set())
    out = [f"{n}: not in the list" for n in sorted(set(here) - named)]
    out += [f"{n}: in the list, not here" for n in sorted(set(built) - set(here))]
    for name, path in sorted(here.items()):
        raw = path.read_bytes()
        if name in built and hashlib.sha256(raw).hexdigest() != built[name]:
            out.append(f"{name}: not as Factory-Sim built it")
        if not LIBRARY.fullmatch(name):
            out += [f"{name}: {leak}" for leak in leaks(raw.decode("utf-8"))]
    return out


def test_the_public_folder_holds_no_price_and_nothing_of_the_home():
    assert faults(FOLDER) == []


def test_no_other_public_file_holds_a_home():
    for path in STATIC.rglob("*"):
        if path.is_file() and FOLDER not in path.parents:
            text = path.read_text(encoding="utf-8", errors="replace")
            assert not [w for w in HOME_WORDS if w in text], path.name


def _folder(tmp_path: Path, script: str) -> Path:
    raw = script.encode()
    (tmp_path / "home-viewer.x.js").write_bytes(raw)
    files = {"home-viewer.x.js": hashlib.sha256(raw).hexdigest()}
    (tmp_path / "home-viewer.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    return tmp_path


CLEAN = 'const at = [1, 2, 3], w = 900; el.textContent = `Not sent. ${why} ${1}`; s.replace(/a/, "$1");'


def test_plain_viewer_code_is_let_through(tmp_path):
    assert faults(_folder(tmp_path, CLEAN)) == []


@pytest.mark.parametrize("leak", [
    '"$4.25"', '"$12,500"', '"$ 180"', "unit_price: 4", "o.unitPrice = 4", "const cost = 4", '"USD"',
    '"someone@example.com"', '"LUM-01"', '"pod80x25"', '"othr@3"', '"238.25x356.9375"',
    "[[0,3,1,12.5,0,96,1.5,5.5,92.75,0,1,2,7]]", json.dumps(next(t for t in HOME_WORDS if "Header over" in t)),
])
def test_a_planted_leak_is_found(tmp_path, leak):
    assert len(faults(_folder(tmp_path, f"{CLEAN}\n{leak};"))) >= 1


def test_a_stray_or_altered_file_is_found(tmp_path):
    folder = _folder(tmp_path, CLEAN)
    (folder / "today.json").write_text("{}")
    assert faults(folder) == ["today.json: not in the list"]
    (folder / "today.json").unlink()
    (folder / "home-viewer.x.js").write_text(CLEAN + " ")
    assert faults(folder) == ["home-viewer.x.js: not as Factory-Sim built it"]
    (folder / "home-viewer.x.js").unlink()
    assert faults(folder) == ["home-viewer.x.js: in the list, not here"]
