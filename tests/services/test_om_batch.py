"""OM batches (FOLLOWUPS 272): sorting files by property, the board, the reply.

- Claude's grouping lines are read; a file it leaves out or doubles still ends
  up in exactly one group
- the fallback when the grouping call fails is one job per PDF
- only the first pages of each PDF are sent for grouping
- the board's badge and the one reply to a split email
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.services import om_batch
from tests.services.om_fixtures import SAMPLE_OM, make_pdf


def _files(*names):
    return [om_batch.BatchFile(n=i, filename=n, task_id=f"t{i}") for i, n in enumerate(names, 1)]


def test_groups_are_read_from_claudes_lines():
    text = (
        "Here you go.\n"
        "property | 110 NW 15th Ave, Gresham | 1, 3\n"
        "property | Division Street Apartments | 2\n"
    )
    groups = om_batch.parse_groups(text, [1, 2, 3])
    assert [(g.label, g.members) for g in groups] == [
        ("110 NW 15th Ave, Gresham", [1, 3]),
        ("Division Street Apartments", [2]),
    ]


def test_a_file_left_out_or_doubled_still_lands_in_one_group():
    text = "property | A | 1, 2, 9\nproperty | B | 2, 3\n"
    groups = om_batch.parse_groups(text, [1, 2, 3, 4])
    assert [g.members for g in groups] == [[1, 2], [3], [4]]
    assert groups[-1].label == ""


def test_older_versions_are_set_apart():
    def read(text, n):
        return [(g.members, g.older) for g in om_batch.parse_groups(text, range(1, n + 1))]

    assert read("property | 928 Fir St S | Salem | 1, 2, 3 | older: 2", 3) == [([1, 3], [2])]
    assert read("property | A | 1, 3 | older: 2", 3) == [([1, 3], [2])]  # listed only as older
    assert read("property | A | 1, 2 | older: none", 2) == [([1, 2], [])]
    assert read("property | A | 1 | older: 1", 1) == [([1], [])]  # never nothing left to read


def test_about_pdf_gives_pages():
    assert om_batch.about_pdf(make_pdf(SAMPLE_OM)).endswith(" pages") or \
        "file dated" in om_batch.about_pdf(make_pdf(SAMPLE_OM))
    assert om_batch.about_pdf(b"not a pdf") == ""


def test_nothing_readable_means_every_file_on_its_own():
    groups = om_batch.parse_groups("I could not tell.", [1, 2])
    assert [g.members for g in groups] == [[1], [2]]


def test_fallback_is_one_job_per_pdf_with_spreadsheets_on_the_first():
    groups = om_batch.one_each(_files("a.pdf", "model.xlsx", "b.PDF"))
    assert [g.members for g in groups] == [[1, 2], [3]]


def test_first_pages_cuts_a_long_pdf():
    import pypdfium2 as pdfium

    long_pdf = make_pdf(SAMPLE_OM * 3)
    assert len(pdfium.PdfDocument(long_pdf)) > 2
    head = om_batch.first_pages(long_pdf)
    assert head is not None and len(pdfium.PdfDocument(head)) == 2
    assert om_batch.first_pages(b"not a pdf") is None


def _client(reply_text):
    sent: list[dict] = []

    class _Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(stop_reason="end_turn",
                                   content=[SimpleNamespace(type="text", text=reply_text)])

    def _stream(**kwargs):
        sent.append(kwargs)
        return _Stream()

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=_stream))), sent


def test_group_files_sends_each_pdf_head_and_names_the_rest():
    files = _files("OM.pdf", "T12.pdf", "model.xlsx")
    files[0].head = b"%PDF-head-1"
    files[1].head = b"%PDF-head-2"
    client, sent = _client("property | Fran-Mar | 1, 2, 3\n")
    groups, reply = om_batch.group_files(files, api_key="x", model="m", client=client)
    assert [g.members for g in groups] == [[1, 2, 3]]
    content = sent[0]["messages"][0]["content"]
    assert [c["title"] for c in content if c["type"] == "document"] == ["File 1: OM.pdf", "File 2: T12.pdf"]
    assert "File 3: model.xlsx  (not shown: only its name)" in content[-1]["text"]
    assert sent[0]["output_config"] == {"effort": "low"}
    assert sent[0]["fallbacks"] == "default"


def test_badge_follows_the_status_and_the_checks():
    assert om_batch.job_status("processing", None) == ("Reading", "busy")
    assert om_batch.job_status("pending_review", {"complete": True}) == ("Complete", "good")
    assert om_batch.job_status("pending_review", {"complete": False}) == ("Needs a look", "look")
    assert om_batch.job_status("failed", None) == ("Could not read", "bad")
    assert om_batch.busy(["pending_review", "pending"])
    assert not om_batch.busy(["pending_review", "failed"])


def _job(subject, status, checks=None, error=None):
    return SimpleNamespace(id=uuid.uuid4(), subject=subject, status=status,
                           om_checks=checks, error_message=error)


_OK = {"version": 1, "second_look": False, "missing": [],
       "checks": [{"key": "noi", "label": "NOI", "outcome": "ties", "severity": "ask", "detail": ""}]}
_OFF = {"version": 1, "second_look": True, "missing": ["Property taxes"],
        "checks": [{"key": "noi", "label": "NOI", "outcome": "off", "severity": "ask", "detail": "x"},
                   {"key": "units", "label": "Units", "outcome": "ties", "severity": "note", "detail": ""}]}


def test_one_reply_lists_every_property_with_its_link():
    parent = SimpleNamespace(subject="Fwd: three OMs", sender_email="s@x.com")
    jobs = [
        (_job("Fran-Mar", "pending_review", _OK),
         SimpleNamespace(address="110 NW 15th Ave", asking_price=3250000.0)),
        (_job("Division", "pending_review", _OFF), SimpleNamespace(address=None, asking_price=None)),
        (_job("Broken.pdf", "failed", error="boom"), SimpleNamespace(address=None, asking_price=None)),
    ]
    subject, body = om_batch.batch_reply(parent, jobs, "https://viciniti.deals")
    assert subject == "Re: Fwd: three OMs"
    assert body.startswith("Read 3 properties from this email:")
    assert "1. 110 NW 15th Ave, asking $3,250,000: complete, all 1 checks tie." in body
    assert "2. Division: needs a look (1 of 2 checks tie). Not in the OM: Property taxes." in body
    assert "3. Broken.pdf: could not be read (boom)." in body
    for job, _info in jobs:
        assert f"https://viciniti.deals/ui/deals/email/{job.id}/review" in body
    assert body.endswith("All of them: https://viciniti.deals/ui/email-inbox")
