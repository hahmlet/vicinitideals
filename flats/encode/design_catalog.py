"""The design-standards catalog: every rule about how the building LOOKS.

FOLLOWUPS 20 (Steph 2026-09-29, HUMAN_TODO 25B; built on her go 2026-12-12).
Front window share, entry facing the street, garage placement and width,
siding and roof materials, articulation and offsets, eaves, porches, height
transitions -- in every encoded jurisdiction of Multnomah, Washington and
Clackamas -- recorded well enough for an architect to design the pod against.

**Nothing screens this file.** No lot's colour reads it; the screen's own
fields (``screened`` names them where one exists) are the only design rules
that decide a colour, and an unchecked measurable design detail does not hold
a lot off GREEN (rulings.yaml 2026-10-14-unchecked-design-details). A test
(flats/tests/test_design_catalog.py) keeps every module outside this one and
the tests from reading the catalog.

Each rule carries the stored code text it rests on: ``quote`` is a held
document's ``path#Lnn`` (flats/provenance/docs) and ``text`` is the code's own
words, which :func:`validate` finds in those lines. A paraphrase in ``text``
fails, so the catalog cannot drift from the code without a test saying so.

Run it::

    uv run python -m flats.encode.design_catalog --check FRAGMENT.yaml
    uv run python -m flats.encode.design_catalog --write   # renders the markdown
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from flats.provenance.store import ProvenanceError, ProvenanceStore, parse_quote

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "flats" / "config" / "design_catalog.yaml"
MARKDOWN = ROOT / "docs" / "flats" / "design_catalog.md"
JURISDICTIONS = ROOT / "flats" / "config" / "jurisdictions"

#: What a rule is about. The eight Steph named, plus the three the reading
#: kept meeting: window details (shape, recess, trim) that set no share,
#: plain-English "other" (blank-wall bans, mechanical screening), and the
#: building-to-street frontage rules that decide where the facade stands.
TOPICS: dict[str, str] = {
    "glazing": "Window and door share of a wall (transparency)",
    "window_detail": "Window shape, recess, trim, glass type",
    "entry": "Main entrance facing the street; entry features",
    "garage": "Garage placement, width and setback",
    "materials": "Siding, roofing and other materials",
    "roof": "Roof form, pitch, parapet, cornice",
    "articulation": "Offsets, plane breaks, modulation, menus of facade features",
    "eaves": "Eaves and overhangs",
    "porch": "Porches, stoops and covered entries",
    "height_transition": "Height steps and transitions to lower zones",
    "other": "Any other rule about how the building looks",
}

#: ``must`` -- every project meets it. ``menu`` -- pick so many of a list
#: (``menu`` then says how many of how many). ``option`` -- one way among
#: stated alternatives to meet a must (recorded when an architect would pick
#: it, e.g. a 5 ft setback instead of a 40 percent band).
KINDS = ("must", "menu", "option")

#: Which wall (or part) the rule lands on.
WALLS = (
    "street",
    "street_side",
    "every_street",
    "rear",
    "side",
    "every_other",
    "every",
    "visible",
    "open_space",
    "parking",
    "roof",
    "site",
    "unit",
)

#: How the pod as drawn today (pod80x25: flat roof, no porch, no garage, four
#: doors on the long wall to the street) stands against the rule. ``open`` --
#: it depends on a design the pod does not have yet.
POD_TODAY = ("meets", "fails", "open")

PATHS = ("quadplex", "townhouse")

REQUIRED = (
    "id",
    "jurisdiction",
    "zones",
    "path",
    "topic",
    "kind",
    "wall",
    "rule",
    "cite",
    "quote",
    "text",
    "pod_today",
)
OPTIONAL = (
    "district",
    "figure",
    "menu",
    "greens",
    "greens_basis",
    "screened",
    "note",
    "reach",
)
REACH = ("yes", "unclear")


def _norm(text: str) -> str:
    """Code text as a reader quotes it: one case, one space, plain quotes.

    Extracted PDFs break a word over a line with a hyphen, print curly quotes
    and doubled spaces; none of that is the code's wording, so none of it may
    fail a faithful quote.
    """
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-").replace(" ", " ")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    text = re.sub(r"\s*-\s*", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def fragments(text: str) -> list[str]:
    """The pieces of a quote: ``...`` (or ``…``) marks an elision."""
    return [p.strip(" \"'") for p in re.split(r"\.\.\.|…", text) if p.strip(" \"'")]


@lru_cache(maxsize=None)
def _zones(jurisdiction: str) -> frozenset[str] | None:
    path = JURISDICTIONS / f"{jurisdiction}.yaml"
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return frozenset(str(z) for z in (data.get("zones") or {}))


def _fields() -> frozenset[str]:
    from flats.rules.fields import FIELDS

    return frozenset(FIELDS)


def validate(
    rules: Iterable[Mapping[str, Any]], store: ProvenanceStore | None = None
) -> list[str]:
    """Every problem with ``rules``, one line each; empty when sound."""
    store = store or ProvenanceStore()
    fields = _fields()
    problems: list[str] = []
    seen: Counter[str] = Counter()
    for n, rule in enumerate(rules):
        rid = str(rule.get("id") or f"#{n}")
        seen[rid] += 1

        def bad(msg: str) -> None:
            problems.append(f"{rid}: {msg}")

        for key in REQUIRED:
            if rule.get(key) in (None, "", []):
                bad(f"missing {key}")
        for key in rule:
            if key not in REQUIRED and key not in OPTIONAL:
                bad(f"unknown key {key!r}")
        if rule.get("topic") not in TOPICS:
            bad(f"topic {rule.get('topic')!r} not one of {sorted(TOPICS)}")
        if rule.get("kind") not in KINDS:
            bad(f"kind {rule.get('kind')!r} not one of {KINDS}")
        if rule.get("wall") not in WALLS:
            bad(f"wall {rule.get('wall')!r} not one of {WALLS}")
        if rule.get("pod_today") not in POD_TODAY:
            bad(f"pod_today {rule.get('pod_today')!r} not one of {POD_TODAY}")
        if rule.get("reach", "yes") not in REACH:
            bad(f"reach {rule.get('reach')!r} not one of {REACH}")
        if rule.get("reach") == "unclear" and not rule.get("note"):
            bad("reach unclear needs a note saying why")
        paths = rule.get("path") or []
        if not isinstance(paths, list) or any(p not in PATHS for p in paths):
            bad(f"path {paths!r} must be a list drawn from {PATHS}")
        if rule.get("kind") == "menu":
            menu = rule.get("menu")
            if not isinstance(menu, Mapping) or not {"pick", "of"} <= set(menu):
                bad("a menu needs menu: {pick: N, of: M}")
        if rule.get("greens") is not None:
            if not isinstance(rule["greens"], int) or rule["greens"] < 0:
                bad("greens must be a whole number or null")
            if not rule.get("greens_basis"):
                bad("greens needs greens_basis (which run counted it)")
        if rule.get("screened") and rule["screened"] not in fields:
            bad(f"screened {rule['screened']!r} is not a FLATS field")

        jur = str(rule.get("jurisdiction") or "")
        zones = _zones(jur)
        if zones is None:
            bad(f"no jurisdiction file for {jur!r}")
        else:
            listed = rule.get("zones") or []
            if listed != ["all"]:
                if not isinstance(listed, list):
                    bad("zones must be a list (or [all])")
                else:
                    for z in listed:
                        if str(z) not in zones:
                            bad(f"zone {z!r} is not a zone of {jur}")

        quote = str(rule.get("quote") or "")
        text = str(rule.get("text") or "")
        if not quote or not text:
            continue
        try:
            ref = parse_quote(quote)
            cited = store.load(ref.path).lines(ref)
        except (ProvenanceError, OSError, ValueError) as exc:
            bad(f"quote {quote!r} does not resolve: {exc}")
            continue
        if ref.whole_document:
            bad("quote must name lines (path#Lnn), not a whole document")
            continue
        haystack = _norm(cited)
        at = 0
        for piece in fragments(text):
            found = haystack.find(_norm(piece), at)
            if found < 0:
                bad(f"text {piece[:70]!r} is not in {quote} (in order)")
                break
            at = found + len(_norm(piece))
    for rid, count in seen.items():
        if count > 1:
            problems.append(f"{rid}: id used {count} times")
    return problems


def load(path: Path = CATALOG) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"rules": data}
    return data


# --- the readable summary ------------------------------------------------

_COUNTY_ORDER = ("multnomah", "washington", "clackamas")


def _cell(value: Any) -> str:
    return (
        str(value if value is not None else "")
        .replace("|", "/")
        .replace("\n", " ")
        .strip()
    )


def render(data: Mapping[str, Any]) -> str:
    """The catalog as markdown: the preamble, then one table per place."""
    rules = list(data.get("rules") or [])
    out: list[str] = []
    out.append("# Design-standards catalog (FOLLOWUPS 20)")
    out.append("")
    out.append(
        "Generated from `flats/config/design_catalog.yaml` by "
        "`uv run python -m flats.encode.design_catalog --write`; edit the YAML, not this file."
    )
    out.append("")
    for para in data.get("preamble") or []:
        out.append(str(para).strip())
        out.append("")
    by_topic = Counter(r["topic"] for r in rules)
    by_kind = Counter(r["kind"] for r in rules)
    out.append("## Counts")
    out.append("")
    out.append(
        f"{len(rules)} rules in {len({r['jurisdiction'] for r in rules})} jurisdictions."
    )
    out.append("")
    out.append("| Topic | Rules | |")
    out.append("|---|---|---|")
    for topic, words in TOPICS.items():
        out.append(f"| {topic} | {by_topic.get(topic, 0)} | {words} |")
    out.append("")
    out.append(
        "Kinds: "
        + ", ".join(f"{k} {by_kind.get(k, 0)}" for k in KINDS)
        + ". Pod as drawn today: "
        + ", ".join(
            f"{p} {sum(1 for r in rules if r['pod_today'] == p)}" for p in POD_TODAY
        )
        + "."
    )
    out.append("")
    for section in data.get("sections") or []:
        out.append(f"## {section['title']}")
        out.append("")
        for para in section.get("body") or []:
            out.append(str(para).strip())
            out.append("")
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rules:
        grouped[r["jurisdiction"]].append(r)

    def order(jur: str) -> tuple[int, str]:
        county = jur.split("/")[1] if jur.count("/") >= 2 else ""
        rank = _COUNTY_ORDER.index(county) if county in _COUNTY_ORDER else 9
        return rank, jur

    out.append("## Rules by place")
    out.append("")
    out.append(
        "Columns: **Kind** must / menu (pick N of M) / option; **Pod** how pod80x25 as drawn "
        "today stands (open = depends on a design not drawn yet); **Greens** roughly how many "
        "GREEN lots the rule reaches, on the run named in the YAML; **Screened** the FLATS field "
        "that already checks it (blank = nothing checks it)."
    )
    out.append("")
    for jur in sorted(grouped, key=order):
        out.append(f"### {jur}")
        out.append("")
        out.append(
            "| Topic | Rule | Figure | Kind | Wall | Zones | Pod | Greens | Screened | Cite | Quote |"
        )
        out.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for r in sorted(
            grouped[jur], key=lambda r: (list(TOPICS).index(r["topic"]), r["id"])
        ):
            kind = r["kind"]
            if kind == "menu" and r.get("menu"):
                kind = f"menu {r['menu'].get('pick')} of {r['menu'].get('of')}"
            zones = ", ".join(map(str, r["zones"]))
            if r.get("district"):
                zones = f"{r['district']}: {zones}"
            rule = r["rule"]
            if r.get("reach") == "unclear":
                rule = f"(reach unclear) {rule}"
            out.append(
                "| "
                + " | ".join(
                    _cell(v)
                    for v in (
                        r["topic"],
                        rule,
                        r.get("figure"),
                        kind,
                        r["wall"],
                        zones,
                        r["pod_today"],
                        r.get("greens"),
                        r.get("screened"),
                        r["cite"],
                        f"`{r['quote']}`",
                    )
                )
                + " |"
            )
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", type=Path, help="validate a catalog or fragment file"
    )
    parser.add_argument(
        "--write", action="store_true", help="render docs/flats/design_catalog.md"
    )
    args = parser.parse_args(argv)
    if args.check:
        data = load(args.check)
        problems = validate(data.get("rules") or [])
        for p in problems:
            print(p)
        print(f"{len(data.get('rules') or [])} rules, {len(problems)} problems")
        return 1 if problems else 0
    data = load()
    problems = validate(data.get("rules") or [])
    if problems:
        for p in problems:
            print(p)
        return 1
    text = render(data)
    if args.write:
        MARKDOWN.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {MARKDOWN.relative_to(ROOT)}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
