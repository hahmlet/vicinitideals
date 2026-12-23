"""The PDF sandbox: outside PDFs are read in a child process with a memory
and time limit, and a file that breaks either fails alone.

- a normal PDF reads exactly as it did in-process (text, boxes, pages, PNG)
- a child that sleeps past its time limit, or eats past its memory limit
  (Linux only: Windows has no cap), or cannot parse the file, raises
  ``PdfUnreadable`` with a plain-English reason, and nothing else breaks
- each caller turns that into its old "could not read" answer
"""

from __future__ import annotations

import sys

import pytest

from app.services import om_pages
from app.services.pdf_sandbox import UNREADABLE, PdfUnreadable, run
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def om_pdf() -> bytes:
    return make_pdf(SAMPLE_OM)


def _in_process_pages(pdf: bytes) -> list[om_pages.PageText]:
    """The pages as the old in-process reader gave them (trusted test file)."""
    doc = om_pages._open(pdf)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                out.append(om_pages._page_text(page))
            finally:
                page.close()
        return out
    finally:
        doc.close()


def test_normal_pdf_reads_exactly_as_in_process(om_pdf):
    reader = om_pages.PdfPages()
    assert reader.load(om_pdf) == 3
    for n, want in enumerate(_in_process_pages(om_pdf), start=1):
        got = reader(om_pdf, n)
        assert got == want  # same squashed text, same boxes to the last bit
    assert reader(om_pdf, 9) is None
    assert om_pages.page_count(om_pdf) == 3


def test_a_pdf_is_read_once_per_reader(om_pdf, monkeypatch):
    from app.services import pdf_sandbox

    calls = []
    real = pdf_sandbox.run
    monkeypatch.setattr(pdf_sandbox, "run", lambda *a, **k: calls.append(a[0]) or real(*a, **k))
    reader = om_pages.PdfPages()
    for n in (1, 2, 3, 2, 1):
        reader(om_pdf, n)
    assert calls == ["pages"]


def test_a_page_is_still_found_and_boxed(om_pdf):
    page = om_pages.read_page(om_pdf, 2)
    assert om_pages.locate(page, "$2,450,000")


def test_not_a_pdf_fails_politely():
    with pytest.raises(PdfUnreadable) as err:
        om_pages.page_count(b"not a pdf")
    assert err.value.reason == UNREADABLE
    assert "count" in err.value.why
    reader = om_pages.PdfPages()
    assert reader(b"not a pdf", 1) is None  # a lookup never raises
    assert reader.failed


def test_a_child_past_its_time_limit_is_stopped():
    with pytest.raises(PdfUnreadable) as err:
        run("_sleep", b"", {"seconds": 30}, timeout=1.5)
    assert "longer than 1.5 s" in err.value.why
    assert err.value.reason == "the PDF could not be read safely: it is too large or damaged"


@pytest.mark.skipif(sys.platform == "win32", reason="the memory cap is Linux only (RLIMIT_AS)")
def test_a_child_past_its_memory_limit_is_stopped():
    with pytest.raises(PdfUnreadable) as err:
        run("_eat_memory", b"", {"mb": 1024}, memory_mb=300)
    assert "memory" in err.value.why
    assert run("_eat_memory", b"", {"mb": 10}, memory_mb=300) == 10 * 1024 * 1024


def test_too_much_text_out_fails_politely(om_pdf):
    with pytest.raises(PdfUnreadable) as err:
        run("text", om_pdf, max_output_mb=0)
    assert "too large" in err.value.why


def test_render_is_drawn_in_the_sandbox(om_pdf):
    png = om_pages.render_png(om_pdf, 2, scale=0.5)
    assert png == om_pages.local_render_png(om_pdf, 2, scale=0.5)
    assert om_pages.render_png(om_pdf, 9) is None
    with pytest.raises(PdfUnreadable):
        om_pages.render_png(b"not a pdf", 1)


def test_batch_head_and_about(om_pdf):
    from app.services import om_batch

    head, about = om_batch.head_and_about(om_pdf, 1)
    assert om_pages.local_page_count(head) == 1
    assert about == om_batch.local_about_pdf(om_pdf)
    assert om_batch.head_and_about(b"not a pdf") == (None, "")


def test_county_statement_text(om_pdf):
    from app.services.om_county_facts import pdf_to_text

    text = pdf_to_text(om_pdf)
    assert "Asking Price: $2,450,000" in text
    with pytest.raises(PdfUnreadable):
        pdf_to_text(b"not a pdf")


def test_pro_forma_pages_and_markdown(om_pdf):
    import io

    pdfplumber = pytest.importorskip("pdfplumber")  # via markitdown[all]; not on every runner

    from app.tasks.proforma_parse import _markitdown_to_text, _pdf_pages_to_text

    with pdfplumber.open(io.BytesIO(om_pdf)) as pdf:
        want = "\n\n".join(t for t in (pdf.pages[i].extract_text() or "" for i in (1, 2)) if t)
    assert _pdf_pages_to_text(om_pdf, [1, 2]) == want
    assert _pdf_pages_to_text(b"not a pdf", [0]) == ""
    assert "Brittany Place Apartments" in _markitdown_to_text(om_pdf, "om.pdf")
