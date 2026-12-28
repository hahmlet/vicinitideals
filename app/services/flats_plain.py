"""Plain English for the FLATS lot page: our own working references taken out.

Flag descriptions, reason texts and stored ``source`` notes carry references
to the team's working files -- ``FOLLOWUPS 533``, ``HUMAN_TODO 25D``,
``rulings.yaml 2026-12-24-ground-inside-the-maps-error``, ``(coordinator
call)``, ``Steph 2026-11-20``, ``flats/config/slope.yaml``. They trace the
work for us and mean nothing to the owner reading a lot. :func:`plain` takes
them out of a text as it is rendered, with the brackets, dashes and commas
they leave behind; the stored rows and the config keep the full text. The JSON
API keeps it too, less what is only ours: :func:`without_files` takes server
paths and file names out of every answer and leaves the ruling ids.

City, county and state code citations (``PCC 33.110.230``, ``ORS
197A.420(3)``) and code library references (``or/multnomah/portland/...txt#L12``)
are the city's text, not ours, and stay. A decision stays even where its
stamp goes: ``Steph 2026-11-20: a review that is essentially judgement is
red`` reads "a review that is essentially judgement is red". Where a ruling
is what a sentence points at ("read as the regrading of rulings.yaml
2026-10-04-ignore-short-banks") it becomes "our ruling of 4 Oct 2026".

No app imports, safe on None. :func:`shown` alone reads a file, the flag
register, once.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from functools import lru_cache
from typing import Any
from urllib.parse import quote

__all__ = ["held_because", "leftover_codes", "our_codes", "plain", "rolled_measure", "ruled_out", "ruling_label", "shown",
           "without_files"]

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

#: Who made a call that was not Steph's, as the register opens it.
_CALLS = {
    "CALL": "Our working call", "READING": "Our reading", "READINGS": "Our readings", "TEST": "Our test",
    "CONFIRMED": "Our working call, confirmed", "CORRECTION": "Our correction",
}


def _call(m: re.Match[str]) -> str:
    words = _CALLS[m.group(1)]
    opens = not m.string[: m.start()].strip() or m.string[: m.start()].rstrip()[-1] in ".:!?;"
    return words if opens else words[0].lower() + words[1:]


#: A code name a stored note or a ruling carries, in words. One met on the page
#: and not listed here fails ``tests/api/test_flats_page_codes.py`` (FOLLOWUPS 565).
_CODES: tuple[tuple[str, str], ...] = (
    (r"\(parking_lot_line_buffer_binds stays unset\)", ""),
    (r"\s*\(check \w+_\w+\)", ""),
    (r",\s*lotdims _CLIP_MAX_FT\b", ""),
    (r",\s*clear_objective_housing true\b", ""),
    (r",\s*kenton_required_building_lines\b", ""),
    (r"[;,:]?\s*memory feedback_\w+", ""),
    (r"[;,:]?\s*`unless: \[unit_lots\]`", ""),
    (r"\btakes min_building_height_ft 25\b", "takes a 25 ft minimum building height"),
    (r"\bclackamas_wqra_nhd\b", "the county's mapped streams"),
    (r"\bdedicated_sqft\b", "the area given up"),
    (r"\brow_to_centerline_every_street_width_by_class\b", "the widths printed by street class"),
    (r'"?\bapplicant_choice\b"?', "the applicant's choice"),
    (r"`?\bresidential_use:? false\b`?", "not residential"),
    (r"`?\bstreet_end\b`?", "the street's end"),
    (r"\bentry's private_class\b", "city's class for a private drive"),
    (r"\bPBOT_Maintenance\b", "the city's street maintenance map,"),
    # A place in our code: "flats.geom.corridor.CORRIDOR_REACH_FT".
    (r"(?:,\s*)?\b(?:flats|quadfit|front_max_place)(?:\.[A-Za-z_]+)+", ""),
    # Release numbers and the readings made for them.
    (r"\s*\((?:rel\d+\w*(?:,\s*|\s+and\s+)?)+\)", ""),
    (r"\bthe rel\d+\w* move read\b", "our reading of the lots that moved"),
    # A reference number of the map's own, which nobody can look up on the page.
    (r"\bOpenStreetMap (?:way|relation|node)/\d+", "OpenStreetMap"),
    (r"\((?:way|relation|node) \d+: ", "("),
    (r"\bbelow the\s+yellow line\b", "too small to change the colour"),
    (r"\bper the OpenStreetMap\b", "per OpenStreetMap"),
    (r",?\s*marked SUSPECT_[A-Z_]+ at intake", ""),
)

_FOLLOWUP_NUM = r"\d+[A-Za-z]?(?:\([a-z0-9]+\))?"
_SUBS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    *((re.compile(a), lambda m, b=b: b) for a, b in _CODES),
    # "COORDINATOR CALL 2026-12-23 (worker pdx-corner-reads); Steph may overrule."
    (re.compile(
        rf"\bCOORDINATOR(?:'S)?\s+({'|'.join(sorted(_CALLS, key=len, reverse=True))})\b(?:\s+{_DATE}(?![\w-]))?"
        r"(?:\s*\((?:worker|lane)\s+[\w-]+\))?"
    ), _call),
    (re.compile(rf"\bLANE READING(?:\s+{_DATE}(?![\w-]))?"), lambda m: "Our reading"),
    (re.compile(r"\bthe [Cc]oordinator or Steph may overrule\b"), lambda m: "we or Steph may overrule"),
    # Who did the work: "(lane dedicate-sandy-glad, 2026-11-30)", "as lane clack-transit-trace built it".
    (re.compile(rf"\s*\((?:{_DATE},?\s+)?(?:proposed by\s+)?(?:worker|lane)\s+[a-z0-9]+(?:-[a-z0-9]+)+(?:,?\s+{_DATE})?\)"), lambda m: ""),
    (re.compile(r",?\s+as lane [a-z0-9]+(?:-[a-z0-9]+)+ built it"), lambda m: ""),
    (re.compile(rf"(?<=[(;,])\s*(?:lane\s+)?[a-z][a-z0-9]*(?:-[a-z0-9]+)+,?\s+{_DATE}(?=\s*[,;)])"), lambda m: _mark()),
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
_POINTING = ("of", "to", "see", "since", "under", "by", "per", "after", "before", "from", "on", "with")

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
    (r"\s*\((?:rel\d+\w*[,\s]*)+\)", ""),
    (r"\s*\((?:worker|lane) [a-z0-9]+(?:-[a-z0-9]+)+\)", ""),
    (r"\ba our\b", "our own"),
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
    r"|_|yellow line|\bOpenStreetMap\b|\bCOORDINATOR\b|\bLANE\b|\blane [a-z]|\bworker\b|\brel\d|\b(?:way|relation|node) \d|-[a-z0-9]+,? \d{4}-"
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


#: A page of the code library by its path: "or/multnomah/portland/33.110/33.110.230.txt#L33-L34".
_LIBRARY = re.compile(r"(?<![\w/.-])or/((?:[\w.-]+/)*)([\w.-]+?)\.(?:txt|html|pdf)(?:#[Ll][\dLl,-]*\d)?")
#: A library file named without its place: "12.50/12.50.130.txt#L114", "33.266.120.txt".
_BARE_LIBRARY = re.compile(r"(?<![\w./:-])(?:[\w.-]+/)*([\w.-]+)\.txt(?:#[Ll][\dLl,-]*\d)?")
#: The section a library file is named by; the year of an edition is not one.
_SECTION = re.compile(r"(?<!\w)(?!20\d\d(?!\d))\d[\w-]*(?:\.\d[\w-]*)*")
#: A place by its rules layer: "or/multnomah/fairview".
_LAYER = re.compile(r"(?<![\w/.-])or/([\w-]+)/([\w-]+)(?![\w/-]|\.\w)")
#: A flag's code name: capitals joined by hyphens. Which ones are ours, the register says.
_CAPS = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?![\w-])")
#: A reason's code name: "FACT_UNOBSERVED".
_SCREAMING = re.compile(r"\b[A-Z]{2,}[A-Z0-9]*(?:_[A-Z0-9]+)+\b")
#: A release, a run directory of one, or the commit behind it, as a stored label names it:
#: "rel37 assign, rel34 inputs, 42f27381", "run 128 (rel9 assign, quadfit_rel8)".
_RELEASE_LABEL = re.compile(
    r"\brun (\d+) \((?=[^()]*\brel\d|[^()]*quadfit_)[^()]*\)"
    r"|\brel\d+\w* assign(?:, rel\d+\w* inputs|, quadfit_\w+)?(?:, [0-9a-f]{7,40}\b)?"
)
#: The foundation model's ground classes, in words; every one of them is in
#: ``flats.foundation.inputs.GROUND_ORDER``, and the page sweep reads them all.
_GROUND = {
    "HAZ-SLIDE": "the landslide maps flag this ground",
    "HAZ-LIQ": "the earthquake maps flag this ground (it can turn soft in a quake)",
    "FLOOD": "this ground is in a mapped 100-year flood area",
}
_SHOWN: tuple[tuple[re.Pattern[str], str], ...] = (
    *((re.compile(rf"\bground class {k}: needs its own look"), f"{words}: needs its own look") for k, words in _GROUND.items()),
    (re.compile(r"\bsoft or swelling ground \(SOFT\)"), "soft ground"),
    (re.compile(r"\bsoft or swelling ground \(SWELL\)"), "ground that swells when wet"),
    (re.compile(r"\s*\(#L[\dL,-]*\d\)"), ""),
    (re.compile(r"\bHAZ-SLIDE\b"), "mapped landslide ground"),
    (re.compile(r"\bHAZ-LIQ\b"), "mapped liquefaction ground"),
    (re.compile(r"A drive or a parking court under the wires is POWER-LINE-APPROVAL's or POWER-LINE-OVER-PAVING's;"),
     "A drive or a parking court under the wires is a question of its own;"),
    (re.compile(r"\bCLEAR-OBJECTIVE\b"), "clear-objective"),
    (re.compile(r"\bquadfit's\b"), "the county map's"),
    (re.compile(r"\bquadfit\b"), "the county map"),
    (re.compile(r"(?<![\w/.-])data/flats/[\w./-]*\w"), "our files"),
    (re.compile(r"\bFLD_ZONE\b"), "flood zone"),
    (re.compile(r"\b[Pp]od\d+x\d+@\d+\b"), "this building"),
    (re.compile(r"\brel\d+\w*"), "an earlier release"),
)


def _place_words(county: str, place: str = "") -> str:
    if not place or place == "_unincorporated":
        return f"{county.replace('-', ' ').title()} County"
    return place.replace("-", " ").title()


def _library_words(m: re.Match[str]) -> str:
    """A library path as a reader would cite it: the place, and its section
    where the file is named by one."""
    folders = [p for p in m.group(1).split("/") if p]
    where = _place_words(*folders[:2]) if folders else "Oregon"
    section = _SECTION.search(m.group(2))
    return f"{where} code {section.group(0)}" if section else f"{where} code"


def _bare_library_words(m: re.Match[str]) -> str:
    section = _SECTION.search(m.group(1))
    return f"section {section.group(0)}" if section else "the code"


@lru_cache(maxsize=1)
def our_codes() -> frozenset[str]:
    """Every flag's code name, off the register."""
    from flats.score import flags

    return frozenset(flags.registry().types)


#: Where our own files are read by anyone: the public repository.
_REPO = "https://github.com/hahmlet/vicinitideals/blob/main/"
_EXT = r"(?:tiff?|parquet|csv|py|ya?ml|geojsonl?|jsonl?|gpkg|gdb|shp|pkl|zip|gz)"
_URL = re.compile(r"(https?://[^\s\"'<>]+)")
#: A path on a machine of ours: "/root/code/...", "C:\\Users\\...".
_MACHINE = r"(?:(?<![\w/.:%-])/(?:root|app|home|srv|tmp|opt|mnt|var|data|usr|etc)/|(?<!\w)[A-Za-z]:[\\/](?!/))[^\s,;)\]\"'`<>]*"
_NAME = rf"(?<![\w/.%-])(?:Lot Analysis/)?(?:[\w.-]+/)*[\w-][\w.-]*\.{_EXT}(?![\w-]|\.\w)"
_FILE = re.compile(rf"`?(?:{_MACHINE}|{_NAME})`?")
#: The layer a map's note ends on, where it is only a file on our server.
_LAYER_FILE = re.compile(rf";?\s*\blayer {_MACHINE}")
#: A bracket that holds nothing but file names.
_FILES_ONLY = re.compile(rf"\s*\(\s*`?(?:{_MACHINE}|{_NAME})`?(?:(?:\s*[,;]\s*|\s+and\s+)`?(?:{_MACHINE}|{_NAME})`?)*\s*\)")
_RULINGS_FILE = re.compile(rf"`?(?<![\w/.%-])(?:[\w.-]+/)*rulings\.yaml`?(?:\s+(?={_KEY}))?")
_REPO_FILE = re.compile(rf"(?:Lot Analysis|flats|app|scripts|docs|tests|data|alembic)/[\w ./-]+\.{_EXT}")
_HAS_FILE = re.compile(rf"\.{_EXT}\b|{_MACHINE}")


def _file_words(m: re.Match[str]) -> str:
    name = m.group(0).strip("`").rsplit(".", 1)[-1].lower()
    if name == "py":
        return "our code"
    if name in ("yaml", "yml"):
        return "our settings"
    return "our map file" if name in ("tif", "tiff", "geojson", "gpkg", "gdb", "shp") else "our files"


def _without(text: str) -> str:
    out = _LAYER_FILE.sub("", text)
    out = _FILES_ONLY.sub(lambda m: m.group(0) if "rulings.yaml" in m.group(0) else "", out)
    out = _RULINGS_FILE.sub(lambda m: "ruling " if m.group(0)[-1:].isspace() else "our rulings register", out)
    return _FILE.sub(_file_words, out)


def _outside_links(text: str) -> str:
    return "".join(part if i % 2 else _without(part) for i, part in enumerate(_URL.split(text)))


def without_files(value: Any) -> Any:
    """``value`` with no path on our server and no name of a data, settings or
    code file of ours in any text it holds: what the lot report and the rulings
    route answer with. A map's note keeps the map's name and date, a ruling
    keeps its id, a code library reference (``or/...txt#L12``) stays as it is.
    A value that is nothing but a file of our public repository becomes the
    link to it."""
    if isinstance(value, dict):
        return {k: without_files(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [without_files(v) for v in value]
    if not isinstance(value, str) or not _HAS_FILE.search(value):
        return value
    if _REPO_FILE.fullmatch(value) and not value.startswith("data/"):
        return _REPO + quote(value)
    return _outside_links(value)


#: A public map's note, down to its name and date.
_MAP_NOTE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\s*\([^()]*\b(?:MapServer|FeatureServer) layer \d+[^()]*(?:\((?:[^()]|\([^()]*\))*\))?[^()]*\)"), ""),
    (re.compile(r"(, as fetched \d{4}-\d\d-\d\d) \(acquire snapshot [\d-]+\)"), r"\1"),
    (re.compile(r";\s*layer \S+\s*$"), ""),
)


def shown(text: str | None) -> str:
    """:func:`plain`, and every code name, file path and release tag left in
    the text said in words: what the FLATS templates' ``plain`` filter runs
    (FOLLOWUPS 581). A code library path reads as a citation, "Gladstone code
    17.12.060"; the link beside it still opens the page. The JSON API and the
    stored rows keep the path."""
    if not text:
        return ""
    out = _RELEASE_LABEL.sub(lambda m: f"run {m.group(1)}" if m.group(1) else "the drawn building", str(text))
    for pattern, words in _MAP_NOTE:
        out = pattern.sub(words, out)
    out = _outside_links(plain(_LAYER_FILE.sub("", out)))
    for pattern, words in _SHOWN:
        out = pattern.sub(words, out)
    out = _LIBRARY.sub(_library_words, out)
    out = _BARE_LIBRARY.sub(_bare_library_words, out)
    out = _LAYER.sub(lambda m: _place_words(m.group(1), m.group(2)), out)
    out = _SCREAMING.sub(lambda m: m.group(0).replace("_", " ").lower(), out)
    ours = our_codes()
    return _CAPS.sub(lambda m: m.group(0).replace("-", " ").lower() if m.group(0) in ours else m.group(0), out)


def ruled_out(source: str | None) -> tuple[str, str]:
    """What the county's records or the map say a lot is, and who says it, off
    the note of a lot they rule out: ``"a mall or shopping center, per the
    OpenStreetMap (way 93292071: Eastport Plaza, 44.4 acres of shops)"`` ->
    ``("a mall or shopping center", "per OpenStreetMap (Eastport Plaza, 44.4
    acres of shops)")``. Two empty strings where nothing is noted."""
    text = str(source or "")
    what, per, who = text.partition(", per the ")
    if not per:
        return "", text
    who = re.sub(
        r"^(multnomah|clackamas|washington)\b(?= (roll|owner)\b)",
        lambda m: f"{m.group(1).title()} County" + (" tax" if m.group(2) == "roll" else ""), who,
    )
    if who.startswith("OpenStreetMap"):
        return what, plain(f"per {who}")
    if _RECORD.match(who):
        return what, plain(f"per the {who}")
    # A school or day care read by name: the note opens with the name itself, no "per the".
    return what, plain(who)


#: A note that opens with a record rather than with the name of what is there.
_RECORD = re.compile(r"^(?:owner of record|(?:county|\w+ County)(?:'s)? (?:tax )?(?:roll|owner of record))\b")


def rolled_measure(source: str | None) -> str:
    """What was read to rule the lot out, off the same note :func:`ruled_out`
    splits. One citation stands for every lot of this kind in the stored
    config, "the county roll marks the lot a tract ...", and it was shown under
    malls and day cares no roll marks (FOLLOWUPS 571). Empty with no note."""
    _what, per, who = str(source or "").partition(", per the ")
    if not per:
        return ""
    if who.startswith("OpenStreetMap"):
        return "the shopping center the public map (OpenStreetMap) draws and names here, laid over the lot"
    if re.match(r"^(?:\w+ )?owner of record\b", who):
        read = ["the owner the region's public tax lot records name"]
        if "OpenStreetMap" in who:
            read.append("what the public map (OpenStreetMap) marks on the lot")
        if "aerial" in who:
            read.append("what the aerial photo shows there")
        if "campus zone" in who:
            read.append("the zone the lot is in")
        if "assessed value" in who:
            read.append("the value and building the county's tax roll shows")
        return ", and ".join(read) if len(read) < 3 else ", ".join(read[:-1]) + ", and " + read[-1]
    if re.match(r"^\w+(?:'s)? (?:tax )?roll\b", who):
        return "what the county's tax roll says of this parcel"
    return "the school or day care named here, matched to this lot by its address and by who owns or fills the building"


#: How a stored hold says who decided it, in words that name nobody.
_HELD: tuple[tuple[str, str], ...] = (
    (r"^a person read this lot's plan:\s*", ""),
    (r"^(?:doubtful|wrong):\s*", ""),
    (rf"^Steph named it YELLOW(?: {_DATE})?:\s*", ""),
    (r"\bSteph ruled a school's land RED, a church's school too\b", "a school's land is red, and a church's school is a school"),
    (r"\bSteph ruled housing-authority land yellow\b", "housing-authority land is held yellow"),
    (rf"\s*\(rulings? {_KEY}(?:(?:,| and) {_KEY})*\)", ""),
    (rf"\s*\({_DATE}\)", ""),
    # Who owns the lot is not said by name.
    (r"\banother church, [^,;]+, owns\b", "another church owns"),
    # "(33.266.120.txt#L33-L34)": Portland's code by its section.
    (r"\((33\.\d+(?:\.\d+)?)\.txt#[^)]*\)", r"(PCC \1)"),
    (r"(?<=\. )YELLOW until\b", "It is held yellow until"),
)


def held_because(source: str | None) -> str:
    """Why a lot a person read is held, in plain words, off the hold's stored
    note (FOLLOWUPS 571): ``"a person read this lot's plan: Wildwood Preschool
    rents rooms in the church (settled, ruling K)"`` -> ``"Wildwood Preschool
    rents rooms in the church"``. Who ruled, which list and which item go."""
    out = re.sub(r"\s*\((?:FOLLOWUPS|settled, ruling)\b[^()]*\)\s*$", "", str(source or "").strip())
    for pattern, repl in _HELD:
        out = re.sub(pattern, repl, out)
    out = re.sub(r"\b(?:RED|YELLOW|GREEN)\b", lambda m: m.group(0).lower(), plain(out))
    return re.sub(r"(?<=[a-z)]\. )[a-z]", lambda m: m.group(0).upper(), out)


#: What only our own working files say: a name with an underscore, a release,
#: a batch, a numbered fix, a lane or worker, a screening house name, a file of ours.
_LEFT = re.compile(
    r"\b\w*[A-Za-z0-9]_\w+|\b_\w+|\b[Ff]ix [A-Z0-9]\b|\bgap-fix\w*|\brel\d+\w*|\bmove read\b|\bbatch\b|\bbatch-\d|\bquadfit\b"
    r"|\b(?:lane|worker) [a-z]+-[a-z0-9-]+|\bfg\d+|\bpod\d+x\d+|\bFOLLOWUPS\b|\bHUMAN_TODO\b|\b[Cc]oordinator\b|\bCOORDINATOR\b"
    r"|\bs[1-9](?:'s)? (?:street|read)|[\w-]+\.(?:ya?ml|csv|parquet|py|geojson)\b|\bflats(?:\.\w+)+"
    r"|\brecord for the bound\b|\bbelow the yellow line\b|\b(?:way|relation) \d{4,}|\b[a-z]+(?:-[a-z0-9]+)+,? \d{4}-\d\d-\d\d"
)
#: A page of the code library is a citation: "or/multnomah/portland/33.130.txt#L12".
_CITED = re.compile(r"[\w./-]+\.(?:txt|html|pdf)(?:#L[\dL,-]+)?|https?://\S+")


def leftover_codes(text: str | None) -> list[str]:
    """Our own code names still in a text the page is about to show: none, or a
    fault (``tests/api/test_flats_page_codes.py``)."""
    return [m.group(0) for m in _LEFT.finditer(_CITED.sub(" ", str(text or "")))]
