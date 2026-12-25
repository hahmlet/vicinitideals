"""Plain English for the FLATS lot page: our own working references taken out.

Flag descriptions, reason texts and stored ``source`` notes carry references
to the team's working files -- ``FOLLOWUPS 533``, ``HUMAN_TODO 25D``,
``rulings.yaml 2026-12-24-ground-inside-the-maps-error``, ``(coordinator
call)``, ``Steph 2026-11-20``, ``flats/config/slope.yaml``. They trace the
work for us and mean nothing to the owner reading a lot. :func:`plain` takes
them out of a text as it is rendered, with the brackets, dashes and commas
they leave behind; the stored rows, the config and the JSON API keep the full
text.

City, county and state code citations (``PCC 33.110.230``, ``ORS
197A.420(3)``) and code library references (``or/multnomah/portland/...txt#L12``)
are the city's text, not ours, and stay. A decision stays even where its
stamp goes: ``Steph 2026-11-20: a review that is essentially judgement is
red`` reads "a review that is essentially judgement is red". Where a ruling
is what a sentence points at ("read as the regrading of rulings.yaml
2026-10-04-ignore-short-banks") it becomes "our ruling of 4 Oct 2026".

Pure: no I/O, no app imports, safe on None.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

__all__ = ["plain", "ruling_label"]

_DATE = r"\d{4}-\d{2}-\d{2}"
#: A ruling id: a date then a hyphenated slug, not inside a longer token
#: ("shpo-2026-11-06" is a survey's id, not a ruling).
_KEY = rf"(?<![\w-]){_DATE}-[a-z0-9]+(?:-[a-z0-9]+)*"

#: A marker stands where a reference was, carrying the reference's date.
_M0, _M1 = "\x00", "\x01"
_MARK = rf"{_M0}[\df-]*{_M1}"  # a date for a ruling, "f" for one of our files
_MARKS = rf"{_MARK}(?:\s*[,;]?\s*(?:\b(?:and|or|on)\s+)?{_MARK})+"


def _mark(day: str | None = "") -> str:
    return f"{_M0}{day or ''}{_M1}"


def _dated(m: re.Match[str]) -> str:
    found = re.search(_DATE, m.group(0))
    return _mark(found.group(0) if found else "")


def _day_words(day: str) -> str:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return ""
    return f"{d.day} {d:%b %Y}"


def ruling_label(key: str | None) -> str:
    """How a ruling id is named on the page: "our ruling of 24 Dec 2026"
    from ``2026-12-24-...``; "our ruling" where the id carries no date."""
    found = re.match(_DATE, str(key or "").strip())
    words = _day_words(found.group(0)) if found else ""
    return f"our ruling of {words}" if words else "our ruling"


# --- our references, in the order they are taken --------------------------

_FOLLOWUP_NUM = r"\d+[A-Za-z]?(?:\([a-z0-9]+\))?"
_SUBS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    # A code library file by its full path: the short form the page uses elsewhere.
    (re.compile(r"(?<![\w/.-])flats/provenance/docs/"), lambda m: ""),
    # A hold that opens with its follow-up number: "534 calls the narrow strip ...".
    (re.compile(r"^\d{3}(?= calls the )"), lambda m: "our street check"),
    # "Steph's 2026-10-14 ruling" -> a ruling of that day.
    (re.compile(rf"\bSteph's\s+{_DATE}\s+ruling\b"), _dated),
    # "Steph 2026-10-04 slope ruling", "Steph's silent-code ruling" -> "our slope ruling".
    (re.compile(rf"\bSteph(?:'s)?\s+(?:{_DATE}\s+)?(?!ruling\b|ruled\b|may\b)([a-z][\w-]*)\s+ruling\b"),
     lambda m: f"our {m.group(1)} ruling"),
    # A ruling key with what names it: "rulings.yaml K", "ruling K",
    # "Steph's ruling K", "coordinator call K".
    (re.compile(
        rf"(?:\bSteph's\s+)?(?:\b(?:[Cc]oordinator\s+)?(?:rulings?|calls?)(?:\.yaml)?\s+)?{_KEY}"
    ), _dated),
    # Our own files: config, code, docs.
    (re.compile(
        r"`?(?<![\w/.-])(?:flats/(?!provenance/docs/)|app/|scripts/|docs/)[\w./-]*[\w/]`?"
        r"|`?(?<![\w/.-])[\w-]+\.(?:ya?ml|json|geojson|py)\b`?"
    ), lambda m: _mark("" if "rulings" in m.group(0) else "f")),
    # The coordinator's calls: "coordinator call 2026-12-12", "(coordinator lane)",
    # "coordinator's stricter default 2026-11-19".
    (re.compile(
        rf"\b(?:by\s+)?[Cc]oordinator(?:'s)?(?:\s+(?:calls?|lane|stricter default|default))?"
        rf"(?:,?\s+{_DATE}(?![\w-]))?"
    ), _dated),
    (re.compile(
        rf"\bFOLLOWUPS\s+{_FOLLOWUP_NUM}(?:(?:,\s*|\s+and\s+){_FOLLOWUP_NUM})*"
        r"(?:\s+round\s+\d+)?(?:\s+(?:[A-Z][a-z]+\s+)?part\s+\d+)?"
    ), _dated),
    # A bare "FOLLOWUPS" that a sentence is about: our notes.
    (re.compile(r"\bFOLLOWUPS\s+records\b"), lambda m: "our notes record"),
    (re.compile(r"\bFOLLOWUPS\b(?=\s+[a-z])"), lambda m: "our notes"),
    (re.compile(r"\bHUMAN_TODO\s+\w+"), _dated),
    (re.compile(
        rf"\b(?:by\s+the\s+)?fg\d+(?:[\s-]+leftovers)?(?:\s+lane)?(?:,?\s+{_DATE}(?![\w-]))?(?:\s+F\d+)?\b"
    ), _dated),
    (re.compile(r"\bput to Steph\b"), _dated),
    (re.compile(r"\bitem\s+\d{2,4}\b"), _dated),
    # Our fix and check labels: "(lost-green-fix 2026-12-17)", "(rel19-fix)", "page check id 297".
    (re.compile(rf"\b[a-z0-9]+(?:-[a-z0-9]+)*-fix\b(?:,?\s+{_DATE}(?![\w-]))?"), _dated),
    (re.compile(r"\bpage check id\s+\d+"), _dated),
    # "not a Steph ruling" only says whose call it was not.
    (re.compile(r"\bnot an? Steph ruling\b"), _dated),
    # The owner's stamps: "Steph 2026-11-20", "by Steph 2026-12-05", "pending
    # Steph", "(Steph)", "Steph, " before a ruling. What she decided stays.
    (re.compile(rf"\bSteph\s+ruled\s+{_DATE}\s+"), lambda m: "Steph ruled "),
    (re.compile(rf"\b(?:by\s+|on\s+)?Steph(?:'s)?,?\s+{_DATE}(?![\w-])"), _dated),
    (re.compile(r"\bpending\s+Steph\b"), _dated),
    (re.compile(rf"\b(?:on\s+)?Steph(?:'s)?(?=\s*(?:,\s*)?(?:{_MARK}|\)))"), _dated),
    (re.compile(r"(?<=, )Steph(?=\s*[;,)])"), _dated),
)

#: Words after which a reference is what the sentence points at, so it is
#: named ("our ruling of ...") rather than dropped.
_POINTING = ("of", "see", "since", "under", "by", "per", "after", "before", "from", "on", "with")

_TIDY: tuple[tuple[str, str], ...] = (
    (r"\(\s*[,;:]?\s*\)", ""),
    (r"\(\s*[,;]\s*", "("),
    (r"\s*[,;]\s*\)", ")"),
    (r"[ \t]+([,;:)]|\.(?!\.))", r"\1"),
    (r"\(\s+", "("),
    (r";\s*;", ";"),
    (r",\s*,", ","),
    (r";\s*\.(?!\w)", "."),
    (r",\s*\.(?!\w)", "."),
    (r"(?<!\.)\.\.(?!\.)", "."),
    (r"\s*--\s*(?=[;,.)]|$)", ""),
    (r"^\s*--\s*", ""),
    (r"\(\s*--\s*", "("),
    (r"\s*--\s*--\s*", " -- "),
    (r"[ \t]{2,}", " "),
)


def _merge(m: re.Match[str]) -> str:
    days = re.findall(_DATE, m.group(0))
    if days:
        return _mark(days[0])
    kinds = re.findall(_MARK, m.group(0))
    return _mark("f" if all("f" in k for k in kinds) else "")


def _named(m: re.Match[str]) -> str:
    if "f" in m.group(0):
        return "our files"
    day = re.search(_DATE, m.group(0))
    return ruling_label(day.group(0) if day else "")


_TELL = re.compile(
    r"FOLLOWUPS|HUMAN_TODO|rulings?\b|\.yaml|[Cc]oordinator|\bfg\d|\bitem \d|\bSteph\b"
    r"|^\d{3} calls the |\b(?:flats|app|scripts|docs)/|\.json|\.geojson|\.py\b|" + _KEY
)


def _tidy(out: str) -> str:
    for a, b in _TIDY:
        out = re.sub(a, b, out)
    return out


def plain(text: str | None) -> str:
    """``text`` with our own working references taken out, for the page."""
    if not text:
        return ""
    out = str(text)
    if not _TELL.search(out):
        return out
    for pattern, repl in _SUBS:
        out = pattern.sub(repl, out)
    for _ in range(8):
        before = out
        out = re.sub(_MARKS, _merge, out)
        # A bracket of nothing but references goes; one that also says
        # something keeps what it says.
        out = re.sub(rf"\(\s*{_MARK}\s*\)", "", out)
        out = re.sub(rf"\(\s*{_MARK}\s*[:;,]\s*", "(", out)
        out = re.sub(rf"\s*[;,]\s*{_MARK}\s*(?=\))", "", out)
        # At the head of a clause: "Steph 2026-11-20: a review ..." keeps the review.
        out = re.sub(rf"(^|[;(]\s*|--\s*|[.!?]\s+){_MARK}\s*[:,]\s*", r"\1", out)
        # At the tail of a clause: "... alone -- rulings.yaml K" goes.
        out = re.sub(rf"\s*(?:--|;|,)\s*{_MARK}\s*(?=$|[;)]|\.\s|\.$)", "", out)
        out = re.sub(rf";\s*{_MARK}\s*;", ";", out)
        out = re.sub(rf",\s*{_MARK}\s*:", ":", out)
        # "..., and K; ..." -- a joining word left with nothing to join.
        out = re.sub(rf",?\s*\b(?:and|or)\s+{_MARK}\s*(?=[;),.]|$)", "", out)
        # A sentence that is nothing but a reference.
        out = re.sub(rf"(^|(?<=[.!?])\s+){_MARK}\s*\.", r"\1", out)
        out = _tidy(out)
        if out == before:
            break
    # What is left is pointed at: named where a word points at it or where it
    # is all the text says, else dropped.
    if re.fullmatch(rf"\s*{_MARK}\s*\.?\s*", out):
        out = _named(re.search(_MARK, out))  # type: ignore[arg-type]
    for word in _POINTING:
        out = re.sub(rf"(?<=\b{word} ){_MARK}", _named, out, flags=re.I)
    out = re.sub(rf"(?<=\b(?:in|to) ){_M0}f{_M1}", _named, out)
    out = re.sub(rf"\s*{_MARK}\s*", " ", out)
    out = _tidy(out).strip(" ,;:")
    out = re.sub(r"\s*--\s*$", "", out).strip()
    out = re.sub(r"(?<=[.!?] )our\b", "Our", out)
    return out or str(text)
