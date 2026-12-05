"""The local-definitions detector, on real stored passages (FOLLOWUPS 222)."""

from __future__ import annotations

from flats.encode.definitions import DOCS
from flats.encode.glossary import Entry
from flats.encode.local_definitions import Local, against, scan


def _scan(rel: str) -> list[Local]:
    lines = (DOCS / rel).read_text(encoding="utf-8").splitlines()
    return scan(lines, jurisdiction=rel.rsplit("/", 2)[0], doc=rel)


def _by_term(rows: list[Local]) -> dict[str, Local]:
    return {r.key: r for r in rows}


def test_scoped_sentence_with_bare_term() -> None:
    # "As used in this section, a limited use means a use that is allowed ..."
    rel = "or/clackamas/estacada/16.54/16.54.050.txt"
    row = _by_term(_scan(rel))["limited use"]
    assert (row.kind, row.line, row.scope) == ("scoped", 5, "16.54.050")
    assert row.ref == f"{rel}#L5"


def test_scoped_sentence_with_term_first() -> None:
    # '"Farming practice" as used in this subsection shall have the meaning set out in ORS 30.930.'
    rows = _by_term(_scan("or/clackamas/happy-valley/16.34/16.34.030.txt"))
    assert rows["farming practice"].kind == "scoped"
    assert rows["farming practice"].line == 21
    assert rows["farm use"].line == 22


def test_chapter_local_definitions_section() -> None:
    # Gladstone 17.25.030 "Definitions." -- "A. Bankfull Stage: The stage or elevation ..."
    rows = _by_term(_scan("or/clackamas/gladstone/17.25/17.25.030.txt"))
    assert rows["bankfull stage"].kind == "block"
    # eCode360 print since 2026-11-29 (FOLLOWUPS 218): "A." on its own line.
    assert rows["bankfull stage"].line == 7
    assert rows["building footprint"].line == 12
    assert rows["building footprint"].text.startswith("The area that is covered by buildings")


def test_marked_against_the_main_chapter() -> None:
    row = Local("Building Footprint", "j", "d.txt", 1, "s", "block", "The area that is covered by buildings or other roofed structures.")
    same = Entry("j", "m.txt", 9, "Building footprint", "The area that is covered by buildings or other roofed structures.")
    other = Entry("j", "m.txt", 9, "Building footprint", "The horizontal area of a building measured at the outside of its walls.")
    assert against(row, {("j", "building footprint"): [same]}).main == "same"
    marked = against(row, {("j", "building footprint"): [other]})
    assert (marked.main, marked.main_ref) == ("differs", "m.txt#L9")
    assert against(row, {}).main == "none"
