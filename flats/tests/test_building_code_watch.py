"""The monthly building-code watch (FOLLOWUPS 210/217): what moved, and nothing else."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from flats.watch.building_codes import (
    Report,
    Watched,
    check_documents,
    check_rulings,
    reading_markdown,
    reading_requests,
    write_run,
)

pytestmark = pytest.mark.unit

PAGE = b"<html><body><h1>Residential</h1><p>The 2026 ORSC is not yet published.</p></body></html>"
PAGE_REFLOWED = b"<html><body><h1>Residential</h1>\n\n<p>The 2026   ORSC is not yet\npublished.</p></body></html>"
PAGE_NEW = b"<html><body><h1>Residential</h1><p>The 2026 ORSC is now on sale.</p></body></html>"
W = (Watched("bcd-residential", "https://x.gov/res.aspx", "page", why="ORSC"),)


def no_wait(_s: float) -> None:
    pass


def test_the_first_copy_is_a_baseline_and_the_second_is_quiet(tmp_path: Path) -> None:
    first = check_documents(W, lambda _u: PAGE, watch_dir=tmp_path, sleep=no_wait)
    assert [c.status for c in first] == ["baseline"]

    second = check_documents(W, lambda _u: PAGE_REFLOWED, watch_dir=tmp_path, sleep=no_wait)
    assert [c.status for c in second] == ["unchanged"], "re-flowed whitespace is not a change"


def test_a_changed_page_carries_old_and_new_text(tmp_path: Path) -> None:
    check_documents(W, lambda _u: PAGE, watch_dir=tmp_path, sleep=no_wait)
    (c,) = check_documents(W, lambda _u: PAGE_NEW, watch_dir=tmp_path, sleep=no_wait)

    assert c.status == "changed"
    assert "not yet published" in c.old_text and "now on sale" in c.new_text


def test_one_failed_fetch_does_not_stop_the_watch(tmp_path: Path) -> None:
    two = W + (Watched("osfm", "https://x.gov/fire.aspx", "page"),)

    def get(url: str) -> bytes:
        if "fire" in url:
            raise OSError("HTTP 503")
        return PAGE

    out = check_documents(two, get, watch_dir=tmp_path, sleep=no_wait)
    assert [c.status for c in out] == ["baseline", "failed"]


def row(file: str, body: bytes, kind: str = "Code interpretation") -> dict:
    return {"file": file, "type": kind, "number": "26-02", "title": "Vents",
            "url": f"https://x.gov/{file}", "sha256": hashlib.sha256(body).hexdigest(),
            "status": "ok"}


def test_a_new_row_in_the_state_list_is_reported(tmp_path: Path) -> None:
    inv = [row("a.pdf", b"A")]
    listed = [("26-02", "Vents", "https://x.gov/a.pdf"), ("26-03", "Stairs", "https://x.gov/B.pdf")]

    out = check_rulings(listed, inv, lambda _u: b"A", books=tmp_path, sleep=no_wait)
    assert [(c.slug, c.status) for c in out][:1] == [("b.pdf", "new_row")]


def test_an_unread_list_claims_nothing_about_rows(tmp_path: Path) -> None:
    # The list needs a browser; when it could not be read, no row is "gone".
    out = check_rulings(None, [row("a.pdf", b"A")], lambda _u: b"A", books=tmp_path, sleep=no_wait)
    assert [c.status for c in out] == ["checked"]
    assert "list not read" in out[0].note


def test_a_row_gone_from_a_public_view_is_reported_but_not_an_appeal(tmp_path: Path) -> None:
    inv = [row("a.pdf", b"A"), row("appeal.pdf", b"P", kind="Appeal decision")]

    out = check_rulings([], inv, lambda u: b"P" if "appeal" in u else b"A", books=tmp_path,
                        sleep=no_wait)
    assert [(c.slug, c.status) for c in out][:1] == [("a.pdf", "gone_row")]


def test_a_changed_page_is_sent_as_one_cited_request_and_a_new_row_is_not(tmp_path: Path) -> None:
    from flats.watch.building_codes import Change

    check_documents(W, lambda _u: PAGE, watch_dir=tmp_path, sleep=no_wait)
    report = Report(check_documents(W, lambda _u: PAGE_NEW, watch_dir=tmp_path, sleep=no_wait))
    report.changes.append(Change("b.pdf", "https://x.gov/B.pdf", "new_row", "26-03 Stairs"))
    run = write_run(report, "2027-01-01", watch_dir=tmp_path)
    assert (run / "bcd-residential.new.txt").exists()

    sent = reading_requests(report)
    assert len(sent) == 1, "a new row has no old text to compare"
    request, change, old, new = sent[0]
    params = request["params"]
    assert "tools" not in params, "fetched web text is given nothing to run"
    docs = [b for b in params["messages"][0]["content"] if b["type"] == "document"]
    assert all(d["citations"] == {"enabled": True} for d in docs)
    assert any("now on sale" in blk["text"] for blk in docs[1]["source"]["content"])

    answer = {request["custom_id"]: {"content": [
        {"type": "text", "text": "CHANGE: the book is on sale",
         "citations": [{"type": "content_block_location", "document_index": 1,
                        "start_block_index": 0, "end_block_index": 1,
                        "cited_text": "[L1] Residential"}]},
        {"type": "text", "text": "\nCHANGE: a made-up claim\nBEARING: none"},
    ]}}
    md = reading_markdown("2027-01-01", sent, answer, report)
    assert "`bcd-residential#L1`" in md
    assert "a made-up claim **(uncited -- not trusted)**" in md
    assert "BEARING: none\n" in md, "only CHANGE lines need a citation"
    assert "26-03 Stairs" in md and "fetch the PDF" in md
