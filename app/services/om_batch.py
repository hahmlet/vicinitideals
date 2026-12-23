"""OM batches: sort files sent together by property, and the board's rows.

Steph sends several OMs at once (FOLLOWUPS 272), by one email with many
attachments or by dropping PDFs onto the OM inbox page. Brokers also send one
property as several files (the OM, a T12, a rent roll), so the files are not
one job each: Claude sees the first pages of every PDF and groups them by
property, and each group becomes one job (a child ``InboundEmail``) that is
read, checked and reviewed on its own.

The grouping is one small call. If it fails, every PDF is its own job: a T12
split from its OM shows as a half-empty row Steph can see, where five OMs
read as one property would mix their numbers silently.

Two versions of one OM in a batch would mix the same way, so the call also
names the older ones; they are set aside, not read (FOLLOWUPS 275).
"""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

#: Pages of each PDF shown for grouping; the property is named up front.
HEAD_PAGES = 2

#: Most files one batch takes (the grouping call's page limit, and sense).
MAX_FILES = 40

GROUP_SYSTEM = (
    "You sort commercial real estate files by property. Answer only in the "
    "line form asked for."
)


@dataclass
class BatchFile:
    """One staged file of a batch: its number in the prompt, name and task id."""

    n: int
    filename: str
    task_id: str
    head: bytes | None = None  # the first pages, for a PDF
    about: str = ""  # its page count and file date, to tell versions apart


@dataclass
class Group:
    """The files of one property, by their numbers."""

    label: str
    members: list[int] = field(default_factory=list)
    older: list[int] = field(default_factory=list)  # older versions, not read


def local_first_pages(pdf: bytes, pages: int = HEAD_PAGES) -> bytes | None:
    """The PDF cut to its first ``pages`` pages; None when it cannot be read.
    Runs in the sandbox's child process (``app.services.pdf_sandbox``)."""
    try:
        import pypdfium2 as pdfium

        src = pdfium.PdfDocument(pdf)
        n = min(pages, len(src))
        if n <= 0:
            return None
        out = pdfium.PdfDocument.new()
        out.import_pages(src, list(range(n)))
        buf = io.BytesIO()
        out.save(buf)
        return buf.getvalue()
    except Exception:
        return None


def local_about_pdf(pdf: bytes) -> str:
    """"24 pages, file dated 2026-03-04": what the PDF says of itself.
    Runs in the sandbox's child process."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf)
        meta = doc.get_metadata_dict()
        m = re.match(r"D:(\d{4})(\d{2})(\d{2})", meta.get("ModDate") or meta.get("CreationDate") or "")
        return f"{len(doc)} pages" + (f", file dated {m[1]}-{m[2]}-{m[3]}" if m else "")
    except Exception:
        return ""


def head_and_about(pdf: bytes, pages: int = HEAD_PAGES, *, head: bool = True,
                   about: bool = True) -> tuple[bytes | None, str]:
    """:func:`first_pages` and :func:`about_pdf` in one sandboxed read. A PDF
    that cannot be read safely gives ``(None, "")``: the batch then shows the
    file by its name only, and its own job says why it was not read."""
    from app.services.pdf_sandbox import PdfUnreadable, run  # noqa: PLC0415

    try:
        got = run("head", pdf, {"pages": pages if head else 0, "about": about})
    except PdfUnreadable:
        return None, ""
    data = got.get("head")
    return (base64.standard_b64decode(data) if data else None), str(got.get("about") or "")


def first_pages(pdf: bytes, pages: int = HEAD_PAGES) -> bytes | None:
    """The PDF cut to its first ``pages`` pages; None when it cannot be read."""
    return head_and_about(pdf, pages, about=False)[0]


def about_pdf(pdf: bytes) -> str:
    """"24 pages, file dated 2026-03-04": what the PDF says of itself."""
    return head_and_about(pdf, head=False)[1]


def group_prompt(files: Sequence[BatchFile]) -> str:
    listed = "\n".join(
        f"File {f.n}: {f.filename}" + (f" ({f.about})" if f.about else "") + ("" if f.head else "  (not shown: only its name)")
        for f in files
    )
    return (
        f"These {len(files)} files were sent together. Each PDF is shown above as "
        "a document titled with its file number, first pages only:\n"
        f"{listed}\n\n"
        "Some may belong to the same property (an offering memorandum, its T12, its "
        "rent roll, a pro forma), others to different properties. Group them by "
        "property. Write one line per property and nothing else:\n"
        "property | <address, or the property's name> | <file numbers, comma separated>\n\n"
        "Every file goes on exactly one line. Put a file that names no property with "
        "the property its name or contents best match; if none, on a line of its own.\n\n"
        "If one property's files hold two versions of the SAME document (an offering "
        "memorandum reissued with a new price or date), end its line with the older "
        "version's number, so only the newest is read:\n"
        "property | <address, or the property's name> | <file numbers> | older: <file numbers>\n"
        "Tell which is newer by the date or price change printed in it, then its name, "
        "then its file date. Different documents are not versions of each other: an "
        "offering memorandum, a flyer, a T12, a rent roll, and statements for different "
        "years are all kept. When unsure they are versions, leave \"older\" off."
    )


def group_content(files: Sequence[BatchFile]) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = []
    for f in files:
        if f.head:
            content.append({
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf",
                           "data": base64.standard_b64encode(f.head).decode()},
                "title": f"File {f.n}: {f.filename}"[:200],
            })
    content.append({"type": "text", "text": group_prompt(files)})
    return content


_LINE = re.compile(
    r"^\s*property\s*\|\s*(.*?)\s*\|\s*([\d,\s]+?)\s*(?:\|\s*older\s*:?\s*([\d,\s]*|none)\s*)?$",
    re.IGNORECASE,
)


def _numbers(text: str | None) -> list[int]:
    return [int(t) for t in re.findall(r"\d+", text or "")]


def parse_groups(text: str, numbers: Sequence[int]) -> list[Group]:
    """The groups Claude wrote; a file it left out or doubled is fixed here.

    A file on two lines stays on the first; a file on none, or a number that
    is not a file, becomes or is dropped, so every file is in exactly one group.
    An older version goes to ``older``, never to ``members``; a group is never
    left with older versions alone.
    """
    known = set(numbers)
    placed: set[int] = set()
    groups: list[Group] = []
    for line in (text or "").splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        said_older = _numbers(m.group(3))
        here: list[int] = []
        for n in _numbers(m.group(2)) + said_older:
            if n in known and n not in placed:
                here.append(n)
                placed.add(n)
        members = [n for n in here if n not in said_older]
        older = [n for n in here if n in said_older]
        if not members:
            members, older = older, []
        if members:
            groups.append(Group(label=m.group(1).strip()[:200], members=members, older=older))
    for n in numbers:
        if n not in placed:
            groups.append(Group(label="", members=[n]))
    return groups


def one_each(files: Sequence[BatchFile]) -> list[Group]:
    """The fallback: every PDF its own job, other files with the first one."""
    pdfs = [f for f in files if f.filename.lower().endswith(".pdf")]
    if not pdfs:
        return [Group(label="", members=[f.n for f in files])]
    groups = [Group(label="", members=[f.n]) for f in pdfs]
    groups[0].members += [f.n for f in files if f not in pdfs]
    return groups


def group_files(
    files: Sequence[BatchFile],
    *,
    api_key: str,
    model: str,
    client: Any = None,
) -> tuple[list[Group], str]:
    """Ask Claude which files are which property: (groups, its reply)."""
    if client is None:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key, timeout=300.0)
    with client.beta.messages.stream(
        model=model,
        max_tokens=4000,
        system=GROUP_SYSTEM,
        messages=[{"role": "user", "content": group_content(files)}],
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        message = stream.get_final_message()
    if getattr(message, "stop_reason", None) == "refusal":
        raise RuntimeError("Claude declined to sort these files")
    reply = "".join(
        getattr(b, "text", "") for b in message.content if getattr(b, "type", "") == "text"
    )
    return parse_groups(reply, [f.n for f in files]), reply


# --- the board -------------------------------------------------------------

#: status -> (label, tone) for a job's badge. ``pending_review`` is refined by
#: the checks (complete / needs a look) in ``job_status``.
_STATUS = {
    "pending": ("Waiting", "wait"),
    "processing": ("Reading", "busy"),
    "failed": ("Could not read", "bad"),
    "opportunity_created": ("Deal created", "done"),
    "spam": ("Spam", "muted"),
    "duplicate": ("Already sent", "muted"),
    "merged": ("Merged", "muted"),
}


def job_status(status: str, checks_view: dict | None) -> tuple[str, str]:
    """The badge for one job: its label and tone."""
    if status in _STATUS:
        return _STATUS[status]
    if status == "pending_review":
        if checks_view is None:
            return ("Read, not checked", "look")
        if checks_view["complete"]:
            return ("Complete", "good")
        return ("Needs a look", "look")
    return (status, "muted")


def busy(statuses: Sequence[str]) -> bool:
    """True while any job is still waiting or being read (the board refreshes)."""
    return any(s in ("pending", "processing") for s in statuses)


def sent_on(row: Any) -> str:
    """"Dec 12": the day a job came in."""
    at = getattr(row, "received_at", None)
    return f"{at:%b} {at.day}" if at else "earlier"


def older_note(row: Any) -> str:
    """One sentence naming the older versions set aside; empty when none."""
    from app.services.om_duplicates import older_files  # noqa: PLC0415

    names = older_files(getattr(row, "attachments_meta", None))
    return f"An older version came with it and was not read: {', '.join(names)}." if names else ""


def batch_reply(
    parent: Any,
    jobs: Sequence[tuple[Any, Any]],
    base_url: str,
    earlier: dict[Any, Any] | None = None,
) -> tuple[str, str]:
    """Subject and body of the one reply to an email that carried several OMs.

    ``jobs`` is (child row, ExtractedDealInfo-like with address/asking_price)
    per property. Brief, as the single reply is: one line each, its link.
    ``earlier`` maps a repeat's id to the job that was sent before.
    """
    from app.services.om_checks import summarize  # noqa: PLC0415

    subject = (parent.subject or "").strip() or f"Deals from {parent.sender_email}"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    earlier = earlier or {}
    repeats = sum(1 for row, _ in jobs if row.status == "duplicate")
    n = len(jobs) - repeats
    opening = f"Read {n} {'property' if n == 1 else 'properties'} from this email"
    lines = [opening + (f"; {repeats} already sent before:" if repeats else ":"), ""]
    for i, (row, info) in enumerate(jobs, 1):
        where = getattr(info, "address", None) or (row.subject or "(address not found)")
        price = getattr(info, "asking_price", None)
        head = f"{i}. {where}" + (", asking ${:,.0f}".format(price) if price else "")
        view = summarize(row.om_checks)
        first = earlier.get(row.id)
        if row.status == "duplicate":
            state = f"already sent {sent_on(first)}, not read again."
        elif row.status == "failed":
            state = f"could not be read ({row.error_message or 'unknown error'})."
        elif view is None:
            state = "read, but not checked."
        elif view["complete"]:
            state = f"complete, all {view['run']} checks tie."
        else:
            state = f"needs a look ({view['tied']} of {view['run']} checks tie)."
            if view["missing"]:
                state += " Not in the OM: " + ", ".join(view["missing"]) + "."
        older = older_note(row)
        lines.append(f"{head}: {state}" + (f" {older}" if older else ""))
        lines.append(f"   {base_url}/ui/deals/email/{(first or row).id}/review")
    lines += ["", f"All of them: {base_url}/ui/email-inbox"]
    return subject, "\n".join(lines)
