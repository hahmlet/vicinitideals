"""The lot page reads in plain English: no inner references (FOLLOWUPS items,
rulings.yaml keys, coordinator stamps, our own config paths) in what the owner
sees, while the code citations and every fact stay, and the JSON report keeps
the full text.

Needs no database: it drives the page's own view helpers and its Jinja
filters over every flag in the registry, every reason's words and every cite
in reason_cites.yaml, plus real stored texts from a live run.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
import yaml

from app.api.routers import ui_flats
from app.api.routers.ui_flats import (
    _GREEN_REASON_WORDS,
    _REASON_WORDS,
    _bind_rows,
    _cite_view,
    _flag_rows,
    _said_reason,
)
from app.api.routers.ui_helpers import templates
from app.services.flats_plain import plain, ruling_label
from flats.score import flags as flag_plan

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]

#: What an inner reference looks like, written apart from the function's own
#: patterns: a ruling key (date then slug), our working files and queues, the
#: coordinator, and the owner's date stamp.
INNER = re.compile(
    r"(?<![\w-])20\d\d-[01]\d-[0-3]\d-[a-z]"
    r"|FOLLOWUPS|HUMAN_TODO|rulings?\.ya?ml|flats/config|\.ya?ml\b|\.geojson\b"
    r"|[Cc]oordinator|\bfg\d|\bitem \d{2,}"
    r"|\bSteph,? 20\d\d-|\(Steph\)|pending Steph"
)

#: A city, county or state code citation, or a code library reference.
CODE = re.compile(
    r"\b(?:PCC|CDC|ORS|OAR|OFC|BDC|MMC|SDC|CMC|GMC|ZDO|WC|GDC|ORSC|DC|TDC|LOC)\s+[\w.()-]*\d[\w.()-]*"
    r"|[\w./-]+\.txt#L[\dL,-]+"
)

PLAIN = templates.env.filters["plain"]


def _visible(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def _cite_html(c: dict) -> str:
    tpl = templates.env.from_string('{% from "partials/flats_cite_block.html" import cite_block %}{{ cite_block(c) }}')
    return tpl.render(c=c)


def _registry():
    return flag_plan.registry().types


def _cite_entries() -> list[dict]:
    data = yaml.safe_load((ROOT / "flats/config/reason_cites.yaml").read_text(encoding="utf-8"))
    out: list[dict] = []

    def walk(x):
        if isinstance(x, dict):
            if any(k in x for k in ("ruling", "measure", "design")):
                out.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(data)
    return out


# --- real stored texts (run 158) with what the page shows --------------------------------

CASES = [
    # GROUND-CLOSE
    ("the drawn parking is on 411 sq ft of ground of 13 percent or more, against 15. Inside the ground map's own error of 0.33 ft: confirm by survey (coordinator call, rulings.yaml 2026-12-24-ground-inside-the-maps-error)",
     "the drawn parking is on 411 sq ft of ground of 13 percent or more, against 15. Inside the ground map's own error of 0.33 ft: confirm by survey"),
    # ACCESS-STREET-NOT-ON-RECORD
    ("the drive opens onto and the front doors face a mapped street that the city's paving record does not show beside the lot: whether it is built is not read (rulings.yaml 2026-12-25-street-not-on-the-paving-record-coordinator-call)",
     "the drive opens onto and the front doors face a mapped street that the city's paving record does not show beside the lot: whether it is built is not read"),
    # jurisdiction_off: the owner's decision stays, its date stamp and the key go
    ("Lake Oswego is switched off by owner decision (2026-07-24): the Mountain Park planned development's 1968 covenants, HOA design review and litigation risk make building by right there practically unbankable; Steph ruled 2026-12-05 that every Lake Oswego lot reads red; ruling 2026-12-05-lake-oswego-red",
     "Lake Oswego is switched off by owner decision (2026-07-24): the Mountain Park planned development's 1968 covenants, HOA design review and litigation risk make building by right there practically unbankable; Steph ruled that every Lake Oswego lot reads red"),
    # mapped_open_space: a text that is only a reference names the ruling by its day
    ("Steph's ruling 2026-11-18-clackamas-open-space-red (flats/config/rulings.yaml)",
     "our ruling of 18 Nov 2026"),
    ("2026-11-08-no-front-yard-parking-silent-codes", "our ruling of 8 Nov 2026"),
    ("Steph 2026-10-04 slope ruling (flats/config/slope.yaml)", "our slope ruling"),
    # parking_lot_street
    ("Washington County CDC 408-6, the review standards for lands designated on a Local Street Connectivity map apply alike to lands designated a Pedestrian/Bicycle District on the TSP Pedestrian System map, and 408-6.2, on-site streets shall be provided (coordinator call 2026-12-06-washco-ped-bike-district-same-as-connectivity-lands, by Steph 2026-12-05, RED if owed)",
     "Washington County CDC 408-6, the review standards for lands designated on a Local Street Connectivity map apply alike to lands designated a Pedestrian/Bicycle District on the TSP Pedestrian System map, and 408-6.2, on-site streets shall be provided (RED if owed)"),
    # pdx_protected_resource: "Steph <date>: decision" keeps the decision
    ("PCC 33.445.200.E.1: demolition review -- contributing resource in Irvington Historic District (2217 NE 11TH AVE, built 1908) (Steph 2026-10-14: a protected building is red)",
     "PCC 33.445.200.E.1: demolition review -- contributing resource in Irvington Historic District (2217 NE 11TH AVE, built 1908) (a protected building is red)"),
    # ACCESS-ROAD-RIGHT-ASSUMED
    ("the only street line is a private road over a neighbour's land or across the lot; the right to use it is assumed (Steph 2026-12-05, 2026-12-05-private-road-right-assumed) and is for the title report to confirm; the road's surface is not known and not assumed paved: paving is for the title report and the site visit (Steph 2026-12-06, 2026-12-06-private-road-green-without-paving)",
     "the only street line is a private road over a neighbour's land or across the lot; the right to use it is assumed and is for the title report to confirm; the road's surface is not known and not assumed paved: paving is for the title report and the site visit"),
    # CITY-FOURPLEX-NOT-REQUIRED: ORS and the code library line stay
    ("North Plains is not encoded: a city outside Metro with fewer than 25,000 people owes duplexes only, not fourplexes (ORS 197A.420(3); HUMAN_TODO 25D); ruling 2026-12-05-small-cities-yellow; or/clackamas/johnson-city/ors.197a.420.txt#L72",
     "North Plains is not encoded: a city outside Metro with fewer than 25,000 people owes duplexes only, not fourplexes (ORS 197A.420(3)); or/clackamas/johnson-city/ors.197a.420.txt#L72"),
    # CLEAR-OBJECTIVE
    ('Washington County CDC 303-2.14 and 303-3.20, Type I Middle Housing up to this buildable area; past it Type II, on which "Approval may be further conditioned by the Review Authority pursuant to Section 207-5" (Steph 2026-10-14: a review on measurable standards whose decider may add conditions is YELLOW, FOLLOWUPS 79)',
     'Washington County CDC 303-2.14 and 303-3.20, Type I Middle Housing up to this buildable area; past it Type II, on which "Approval may be further conditioned by the Review Authority pursuant to Section 207-5" (a review on measurable standards whose decider may add conditions is YELLOW)'),
    # ENTRANCE-GRADE-HELD
    ("main entrance: over PCC 33.110.230.D's 4 ft (48 in) limit by 0.6 in (home 4 of 4: the entrance, at the floor on A, stands 48.6 in from the average of the ground at the outer corners of its street-facing wall); ground heights are good to an inch or two, so yellow, not red -- or/multnomah/portland/33.110/33.110.230.txt#L33-L34, coordinator 2026-11-28, FOLLOWUPS 64 round 5 (fg5 F3)",
     "main entrance: over PCC 33.110.230.D's 4 ft (48 in) limit by 0.6 in (home 4 of 4: the entrance, at the floor on A, stands 48.6 in from the average of the ground at the outer corners of its street-facing wall); ground heights are good to an inch or two, so yellow, not red -- or/multnomah/portland/33.110/33.110.230.txt#L33-L34"),
    # FIRE-HOSE-VALIDATE
    ("hose route 409.8 ft against the code's 150 ft (OFC 503.1.1) and the 5 ft allowed for the cautious hose start (Steph 2026-11-21): past it",
     "hose route 409.8 ft against the code's 150 ft (OFC 503.1.1) and the 5 ft allowed for the cautious hose start: past it"),
    # FOUNDATION-EXPOSED-CUT: a ruling a sentence points at is named by its day
    ("foundation shows 14.7 in on the uphill side (the right end wall) on A dry, over the 12 in limit (GMC 17.12.060(5), or/clackamas/gladstone/17.12/17.12.060.txt#L94,L98,L102); set 2.7 in into the slope it meets it, leaving a bank under 4 ft (regraded, a note) -- fg6 leftovers 2026-12-12 (coordinator lane); a cut under 4 ft read as the regrading of rulings.yaml 2026-10-04-ignore-short-banks",
     "foundation shows 14.7 in on the uphill side (the right end wall) on A dry, over the 12 in limit (GMC 17.12.060(5), or/clackamas/gladstone/17.12/17.12.060.txt#L94,L98,L102); set 2.7 in into the slope it meets it, leaving a bank under 4 ft (regraded, a note); a cut under 4 ft read as the regrading of our ruling of 4 Oct 2026"),
    # HISTORIC-DEMOLITION-DELAY: a survey id with a date in it is not a ruling key
    ("Fairview may delay a demolition up to 4 months -- flats/provenance/docs/or/multnomah/fairview/18.20/18.20.250.txt#L6-L10: Fairview's board may only approve or postpone a historic property's demolition, for 120 days at most -- Cooper, Gary & Shauna, House at 343 2nd St (shpo-2026-11-06 shpo-54019) (Steph 2026-12-07, 2026-12-07-fairview-demolition-delay-green-flag: unprotected, GREEN with this flag)",
     "Fairview may delay a demolition up to 4 months -- or/multnomah/fairview/18.20/18.20.250.txt#L6-L10: Fairview's board may only approve or postpone a historic property's demolition, for 120 days at most -- Cooper, Gary & Shauna, House at 343 2nd St (shpo-2026-11-06 shpo-54019) (unprotected, GREEN with this flag)"),
    # PARKING-STRIP-TIGHT: a bracket of nothing but references goes whole
    ("the drawn paving's least distance to a lot line that is not a street: court 4.9 ft; the planted strip is 5 ft: short by 0.1 ft, inside the fit's 0.5 ft tolerance (coordinator call, rulings.yaml 2026-12-17-tight-fit-covers-planted-strip, on Steph's 2026-09-25-tight-fit-green and 2026-12-14-steps-inch-not-a-failure; 2026-12-05-planted-strip-designed-in-unincorporated, 2026-12-05-planted-strip-designed-in-hillsboro, 2026-12-05-planted-strip-designed-in-tualatin, 2026-12-05-planted-strip-designed-in-gladstone)",
     "the drawn paving's least distance to a lot line that is not a street: court 4.9 ft; the planted strip is 5 ft: short by 0.1 ft, inside the fit's 0.5 ft tolerance"),
    # PIPE-UNDER-BUILDING
    ("a public sewer main is under the drawn building -- rulings.yaml 2026-12-24-building-clear-of-pipes-and-power-lines (coordinator call): yellow where no other plan clears it, never red for this alone",
     "a public sewer main is under the drawn building -- yellow where no other plan clears it, never red for this alone"),
    # READER-HOLD
    ("a person read this lot's plan: housing authority land with apartments on it; Steph ruled housing-authority land yellow (2026-11-18), and whether apartments change that is not answered (FOLLOWUPS 397)",
     "a person read this lot's plan: housing authority land with apartments on it; Steph ruled housing-authority land yellow (2026-11-18), and whether apartments change that is not answered"),
]


def _texts() -> list[str]:
    """Every text these tests hold the page to."""
    out = []
    for kind in _registry().values():
        out += [kind.description, kind.path]
    out += list(_REASON_WORDS.values()) + list(_GREEN_REASON_WORDS.values())
    for entry in _cite_entries():
        out += [str(entry.get("measure") or ""), str(entry.get("design") or "")]
    out += [before for before, _after in CASES]
    return [t for t in out if t]


@pytest.mark.parametrize(("before", "after"), CASES)
def test_real_stored_texts_read_as_expected(before: str, after: str) -> None:
    assert plain(before) == after


def test_every_flag_as_the_page_shows_it_has_no_inner_reference() -> None:
    reg = _registry()
    rows = _flag_rows({"flags": [{"code": code} for code in reg]})
    assert len(rows) == len(reg)
    for row in rows:
        shown = PLAIN(row["what"])
        assert not INNER.search(shown), (row["code"], shown)
    for code, kind in reg.items():
        shown = PLAIN(kind.path)
        assert not INNER.search(shown), (code, shown)


def test_every_reason_as_the_page_shows_it_has_no_inner_reference() -> None:
    for code in _REASON_WORDS:
        shown = PLAIN(_said_reason(code))
        assert not INNER.search(shown), (code, shown)
    for code in _GREEN_REASON_WORDS:
        shown = PLAIN(_said_reason(code, "green"))
        assert not INNER.search(shown), (code, shown)
    rows = _bind_rows({"binds": [{"check": c, "source": before} for c, (before, _a) in zip(_REASON_WORDS, CASES)]})
    for row in rows:
        assert not INNER.search(PLAIN(row["words"]) + PLAIN(row["source"]))


def test_every_cite_as_the_cite_block_shows_it_has_no_inner_reference() -> None:
    for entry in _cite_entries():
        c = _cite_view({k: entry[k] for k in ("ruling", "measure", "design") if k in entry})
        if not c:
            continue
        html = _cite_html(c)
        text = _visible(html)
        titles = " ".join(re.findall(r'class="cite-ruling" data-ruling="[^"]*" title="([^"]*)"', html))
        assert not INNER.search(text), text
        assert not INNER.search(titles), (c["ruling"], titles)
        for r in c["ruling"]:
            # The id stays on the element for tracing; the words name its day.
            assert f'data-ruling="{r["id"]}"' in html
            assert ruling_label(r["id"]) in text


def test_the_cite_block_names_a_ruling_by_its_day() -> None:
    html = _cite_html({"code": [], "ruling": [{"id": "2026-12-24-ground-inside-the-maps-error", "ruling": "x"}],
                       "measure": "", "design": ""})
    assert 'class="cite-ruling" data-ruling="2026-12-24-ground-inside-the-maps-error"' in html
    assert "our ruling of 24 Dec 2026" in _visible(html)
    assert ruling_label("not-dated") == "our ruling"


def test_nothing_is_left_broken() -> None:
    broken = re.compile(r"\(\s*\)| ;|\bsee\s*[.;,)]|\bby\s*$|\bsee\s*$|[(\[,-]\s*$")
    for before in _texts():
        after = plain(before)
        assert after.strip(), before
        assert not broken.search(after) or broken.search(before), (before, after)
        assert after.count("(") - after.count(")") == before.count("(") - before.count(")"), (before, after)
        assert after.count("[") - after.count("]") == before.count("[") - before.count("]"), (before, after)


def _cites(text: str) -> Counter:
    out = Counter()
    for token in CODE.findall(text):
        token = token.rstrip(".,;:")
        while token.endswith(")") and token.count(")") > token.count("("):
            token = token[:-1].rstrip(".,;:")
        out[token] += 1
    return out


def test_code_citations_survive() -> None:
    for before in _texts():
        after = plain(before)
        # A full library path is shown in its short form ("or/...").
        lost = {c.removeprefix("flats/provenance/docs/") for c in _cites(before)} - _cites(after)
        assert not lost, (before, after, lost)


def test_plain_is_idempotent_and_safe_on_nothing() -> None:
    assert plain(None) == "" and plain("") == ""
    for before in _texts():
        once = plain(before)
        assert plain(once) == once, before
    assert plain("PCC 33.110.230 built 1908, read 2026-12-24, Ord. 2026-06") == (
        "PCC 33.110.230 built 1908, read 2026-12-24, Ord. 2026-06"
    )


def test_the_view_helpers_keep_the_full_text_for_the_api() -> None:
    """The API shares the view helpers (flats_api builds the lot report from
    ui_flats._lot_view and _flag_history); plain is applied only in the
    templates, so the rows they return still carry the stored text."""
    before = CASES[0][0]
    (row,) = _bind_rows({"binds": [{"check": "steep_ground", "source": before}]})
    assert row["source"] == before
    reg = _registry()
    (flag,) = _flag_rows({"flags": [{"code": "GROUND-CLOSE"}]})
    assert flag["what"] == reg["GROUND-CLOSE"].description
    assert ui_flats._said_reason("steep_ground") == _REASON_WORDS.get("steep_ground", "steep ground")


def test_a_hold_that_opens_with_its_follow_up_number():
    text = "534 calls the narrow strip beside it an alley, but the plan drives in from the street"
    assert plain(text) == "our street check calls the narrow strip beside it an alley, but the plan drives in from the street"
    assert plain("534 sq ft of paving") == "534 sq ft of paving"


def test_a_code_library_path_keeps_its_file_and_lines():
    text = "flats/provenance/docs/or/oar.660-023-0200.txt#L23: the state's inventory surveyed this"
    assert plain(text) == "or/oar.660-023-0200.txt#L23: the state's inventory surveyed this"
