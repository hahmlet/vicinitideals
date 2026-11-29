"""Cited batch reads (FOLLOWUPS 230): every trusted answer points into the text we sent."""

from __future__ import annotations

import pytest

from flats.provenance.repoint import line_map
from flats.watch.cited_read import (
    Stranded,
    answer_lines,
    code_change_request,
    cost_usd,
    estimate_usd,
    findings,
    line_document,
    window,
)

pytestmark = pytest.mark.unit

OLD = ["4.118 Standards", "", "A. Height: 35 feet.", "B. Lot coverage: 45 percent.", "", "4.119 Waivers"]
NEW = ["4.118 Standards", "", "A. Height: 40 feet.", "B. Lot coverage: 45 percent.", "", "4.119 Waivers"]


def cite(doc: int, start: int, end: int, text: str = "") -> dict:
    return {"type": "content_block_location", "document_index": doc,
            "start_block_index": start, "end_block_index": end, "cited_text": text}


def test_blank_lines_are_not_blocks_but_keep_their_numbers() -> None:
    doc = line_document("NEW x", dict(enumerate(OLD, 1)))
    texts = [b["text"] for b in doc.block["source"]["content"]]
    assert texts[1] == "[L3] A. Height: 35 feet."
    assert doc.numbers == (1, 3, 4, 6)
    assert doc.span(1, 3) == (3, 4), "block range (end exclusive) -> line range"


def test_a_window_is_bounded_by_where_the_surviving_neighbours_landed() -> None:
    mapping = {n: n + 100 for n in range(1, 50)} | {n: n + 102 for n in range(53, 200)}
    lines, clipped = window([(50, 52)], mapping, 400, margin=5)
    assert (lines[0], lines[-1]) == (149 - 5, 155 + 5)
    assert not clipped
    lines, clipped = window([(50, 52)], {}, 5000, margin=5, cap=100)
    assert len(lines) == 100 and clipped


def test_a_quote_citing_two_far_apart_places_gets_both_and_nothing_between() -> None:
    # Wilsonville 11-28: a value citing L1783 and L15218 was clipped at 2,000 lines
    # from the first span, so the second was never sent.
    mapping = {n: n + 9 for n in range(1, 20_000) if n not in (1783, 15218)}
    lines, clipped = window([(1783, 1783), (15218, 15218)], mapping, 20_100, margin=10)
    assert not clipped
    assert 1792 in lines and 15227 in lines
    assert 5000 not in lines and len(lines) < 100


def test_a_citation_across_several_lines_drops_every_line_marker() -> None:
    doc = line_document("NEW x", dict(enumerate(OLD, 1)))
    content = [{"type": "text", "text": "x", "citations": [cite(0, 1, 3, "[L3] A. Height:\n[L4] B. Lot")]}]
    (ln,) = answer_lines(content, [doc])
    assert ln.refs == [(0, 3, 4, "A. Height: B. Lot")]


def request_for_height():
    mapping = line_map(OLD, NEW)
    item = Stranded(("or/x", "R-7", "max_height", ()), 35, "4.118.A", "or/x/4.txt#L3", ((3, 3),))
    return code_change_request("doc-000", "or/x/4.txt", OLD, NEW, [item], mapping)


def test_a_code_change_request_carries_old_lines_new_window_and_no_tools() -> None:
    request, old, new, clipped = request_for_height()
    params = request["params"]
    assert "tools" not in params and params["model"] == "claude-opus-5-5"
    assert old.numbers == (3,), "only the cited old lines"
    assert 3 in new.numbers and clipped == [False]
    prompt = params["messages"][0]["content"][-1]["text"]
    assert "ITEM 1: or/x/R-7/max_height = 35" in prompt


def test_a_cited_verdict_is_trusted_and_lands_on_new_line_numbers() -> None:
    _request, old, new, _ = request_for_height()
    content = [
        {"type": "text", "text": "ITEM 1: changed\nNEW: "},
        {"type": "text", "text": "Height: 40 feet", "citations": [cite(1, 1, 2, "[L3] A. Height: 40 feet.")]},
        {"type": "text", "text": "\nOLD: "},
        {"type": "text", "text": "35 feet", "citations": [cite(0, 0, 1, "[L3] A. Height: 35 feet.")]},
        {"type": "text", "text": "\nEFFECT: looser -- taller\nDOCUMENT: amendment -- one number"},
    ]
    (f,), rest = findings(answer_lines(content, [old, new]))
    assert f.verdict == "changed" and f.trusted
    assert f.refs(1) == [(1, 3, 3, "A. Height: 40 feet.")]
    assert rest[0].text.startswith("DOCUMENT")


@pytest.mark.parametrize("verdict", ["unchanged", "changed"])
def test_an_uncited_verdict_about_the_new_text_is_not_trusted(verdict: str) -> None:
    _request, old, new, _ = request_for_height()
    content = [{"type": "text", "text": f"ITEM 1: {verdict}\nNEW: Height: 40 feet"},
               {"type": "text", "text": "\nOLD: x", "citations": [cite(0, 0, 1)]}]
    (f,), _ = findings(answer_lines(content, [old, new]))
    assert not f.trusted and f.verdict == "cannot_tell (uncited)", "a quote into the OLD text is not enough"


def test_cost_is_priced_at_batch_rates_and_the_ceiling_covers_it() -> None:
    assert cost_usd({"input_tokens": 1_000_000, "output_tokens": 100_000}) == 3.0
    request, *_ = request_for_height()
    assert estimate_usd([request]) >= 16_000 * 10 / 1e6
