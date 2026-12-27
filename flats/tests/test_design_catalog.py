"""The design-standards catalog (FOLLOWUPS 20) holds its shape and its quotes.

flats/config/design_catalog.yaml is a catalog for an architect, not a screen
input: every row must quote the stored code it rests on, in the code's own
words at the cited lines, and nothing that decides a lot's colour may read it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from flats.encode import design_catalog as dc

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def catalog() -> dict:
    return dc.load()


def test_every_row_is_sound_and_quoted_at_its_lines(catalog: dict) -> None:
    problems = dc.validate(catalog["rules"])
    assert not problems, "\n".join(problems[:40])


def test_markdown_summary_is_current(catalog: dict) -> None:
    # Regenerate with: uv run python -m flats.encode.design_catalog --write
    assert dc.MARKDOWN.read_text(encoding="utf-8") == dc.render(catalog)


def test_every_topic_steph_named_is_catalogued(catalog: dict) -> None:
    topics = {r["topic"] for r in catalog["rules"]}
    named = {
        "glazing",
        "entry",
        "garage",
        "materials",
        "roof",
        "articulation",
        "eaves",
        "porch",
        "height_transition",
    }
    assert named <= topics, sorted(named - topics)


def test_all_three_counties_are_catalogued(catalog: dict) -> None:
    counties = {r["jurisdiction"].split("/")[1] for r in catalog["rules"]}
    assert counties == {"multnomah", "washington", "clackamas"}


def test_nothing_that_screens_reads_the_catalog() -> None:
    # The catalog changes no lot's colour (rulings.yaml
    # 2026-10-14-unchecked-design-details): only its own module and the tests
    # may name it, and the window table for the architect, which no screen reads
    # (2026-12-27, FOLLOWUPS 560).
    allowed = {ROOT / "flats" / "encode" / name for name in ("design_catalog.py", "window_needs.py")}
    readers = [
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "flats").rglob("*.py")
        if p not in allowed
        and "tests" not in p.relative_to(ROOT / "flats").parts
        and re.search(r"design_catalog", p.read_text(encoding="utf-8"))
    ]
    assert readers == []


def test_a_paraphrase_fails_the_quote_check() -> None:
    row = {
        "id": "or/multnomah/gresham:test",
        "jurisdiction": "or/multnomah/gresham",
        "zones": ["LDR-5"],
        "path": ["quadplex"],
        "topic": "glazing",
        "kind": "must",
        "wall": "every_other",
        "rule": "x",
        "cite": "GDC 7.0420(I)(2)",
        "quote": "or/multnomah/gresham/7/7.0420.txt#L162",
        "text": "glass shall cover at least five percent of the other walls",
        "pod_today": "open",
    }
    problems = dc.validate([row])
    assert any("is not in" in p for p in problems), problems
    row["text"] = (
        "Clear glass in windows and/or doors shall occupy a minimum of 5 percent of all other facades"
    )
    assert dc.validate([row]) == []


def test_a_menu_needs_its_pick_and_size() -> None:
    row = {
        "id": "or/multnomah/gresham:menu",
        "jurisdiction": "or/multnomah/gresham",
        "zones": ["all"],
        "path": ["quadplex"],
        "topic": "articulation",
        "kind": "menu",
        "wall": "street",
        "rule": "x",
        "cite": "x",
        "quote": "or/multnomah/gresham/7/7.0420.txt#L162",
        "text": "5 percent of all other facades",
        "pod_today": "open",
    }
    assert any("menu" in p for p in dc.validate([row]))
