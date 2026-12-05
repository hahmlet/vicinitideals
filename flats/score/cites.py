"""What each reason a lot shows rests on -- the citation stored with it.

Steph, 2026-12-05: "traceability to its reasoning". Every bind and every
flag a lot carries names, in the lot's own stored result, one or more of:

* **code** -- held passages (``path#Lnn`` under ``flats/provenance/docs``);
* **ruling** -- ids in ``flats/config/rulings.yaml``;
* **measure** -- a measurement or design note: the fact measured (or that
  nothing measured) and the design figure it is compared to, where no code
  line applies.

Where they come from, most specific first:

1. the reason's own ``source`` -- a held ``path#L`` it already names, a
   section in ``flats/config/pdx_overlay_cites.yaml`` it names, or a ruling id;
2. the zone itself -- the quote of the field a bind's check reads
   (:data:`flats.score.screen.CHECK_FIELD`), of the field a flag's key names,
   of every value a flag's site fact moves (its levers), and of the mapped
   resource area a RESOURCE-PERMIT flag names;
3. ``flats/config/reason_cites.yaml`` -- each reason code's anchor: its
   ruling, its fixed passage, the zone fields to quote, the per-place config
   file whose quotes apply, and its measurement/design note.

The citation is attached where the bridge and the assign stage write a row
(:func:`cited`); the colour never reads it. The row stores only each
reason's :attr:`Cite.key`, six hex characters naming the exact citation the
run resolved (2026-12-05: the full text cost ~3.3 KB a row and VM 114's pool
is tight). The page, the lot report and the API re-read the text from
today's config (:func:`resolve`) and compare keys: a match is the run's own
citation; a mismatch says the text shown is today's. The run's
``code_version``/``rules_version``/``screen_version`` (``flats.runs``) name
the config it read -- a checkout of that version resolves every stored key
back to its exact text. ``flats/tests/test_reason_cites.py``
fails when any reason code that can be emitted has no citation path.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import yaml
from pydantic import BaseModel, ConfigDict, Field

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
PATH = CONFIG_DIR / "reason_cites.yaml"
PDX_PATH = CONFIG_DIR / "pdx_overlay_cites.yaml"
#: Hex characters in a stored :attr:`Cite.key`. Six (one in ~16 million) is
#: plenty to tell one reason's citation from the same reason's under another
#: config; it is not an index.
KEY_LEN = 6


@dataclass(frozen=True, slots=True)
class Cite:
    """What one reason rests on. Empty only when nothing could be found."""

    code: tuple[str, ...] = ()
    ruling: tuple[str, ...] = ()
    measure: str = ""
    design: str = ""

    def __bool__(self) -> bool:
        return bool(self.code or self.ruling or self.measure)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.code:
            out["code"] = list(self.code)
        if self.ruling:
            out["ruling"] = list(self.ruling)
        if self.measure:
            out["measure"] = self.measure
        if self.design:
            out["design"] = self.design
        return out

    @property
    def key(self) -> str:
        """What the row stores: a short hash of exactly this citation."""
        blob = json.dumps(self.as_json(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:KEY_LEN]

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> "Cite":
        return cls(
            code=tuple(d.get("code") or ()),
            ruling=tuple(d.get("ruling") or ()),
            measure=str(d.get("measure") or ""),
            design=str(d.get("design") or ""),
        )


class Spec(BaseModel):
    """One reason code's anchor in ``reason_cites.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ruling: tuple[str, ...] = ()
    doc: tuple[str, ...] = ()
    #: Zone fields whose own quote is the code line, resolved per lot.
    fields: tuple[str, ...] = ()
    #: A per-place config file (``flats/config/<name>.yaml``) whose block for
    #: the lot's jurisdiction holds the quotes that apply.
    config: str | None = None
    measure: str = ""
    design: str = ""

    def anchored(self) -> bool:
        """It names something that holds on every lot it lands on."""
        return bool(self.ruling or self.doc or self.measure)


class Area(BaseModel):
    """A mapped resource area a RESOURCE-PERMIT flag can name."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    quote: tuple[str, ...] = ()
    ruling: tuple[str, ...] = ()
    #: verified (the held lines print what the area's cite says) |
    #: partial (some of the cited text is held; ``why`` names what is not) |
    #: not_held (the cited text is not stored; ``why`` says what is missing).
    status: str
    why: str = ""


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    #: A spec for every flag type whose code starts with the key, unless the
    #: type has its own entry. ``{description}`` in its measure is the
    #: registry's description of the type.
    families: dict[str, Spec] = Field(default_factory=dict)
    flags: dict[str, Spec] = Field(default_factory=dict)
    binds: dict[str, Spec] = Field(default_factory=dict)
    areas: dict[str, Area] = Field(default_factory=dict)


@lru_cache(maxsize=1)
def register(path: Path = PATH) -> Register:
    return Register(**yaml.safe_load(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def sections(path: Path = PDX_PATH) -> tuple[tuple[re.Pattern[str], str], ...]:
    """Section names a reason's words may carry, each with its held lines."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["cites"]
    out = []
    for c in raw.values():
        # "PCC 33.415.310" must not match inside "PCC 33.415.310.A".
        out.append((re.compile(re.escape(str(c["cite"])) + r"(?!\.?\w)"), str(c["quote"])))
    return tuple(out)


@lru_cache(maxsize=1)
def ruling_ids() -> frozenset[str]:
    from flats import rulings

    return frozenset(e.id for e in rulings.load())


@lru_cache(maxsize=32)
def _place_quotes(name: str, jurisdiction: str) -> tuple[str, ...]:
    """Every ``quote`` in a per-place config file's block for a jurisdiction."""
    path = CONFIG_DIR / f"{name}.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    places = raw.get("places") or raw.get("jurisdictions") or {}
    out: list[str] = []

    def walk(o: Any) -> None:
        if isinstance(o, Mapping):
            for k, v in o.items():
                if k in ("quote", "quote_also", "fail_quote") and isinstance(v, str):
                    out.extend(q.strip() for q in v.split(";") if q.strip())
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(places.get(jurisdiction))
    return tuple(out)


_DOC = re.compile(r"(?<![A-Za-z])(or/[A-Za-z0-9_./-]+?\.txt#L\d+(?:-L\d+)?(?:,L?\d+(?:-L\d+)?)*)")
_RULING = re.compile(r"\b(\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*)")


def _doc_refs(text: str) -> list[str]:
    return _DOC.findall(text or "")


def _section_refs(text: str) -> list[str]:
    if not text:
        return []
    return [quote for pattern, quote in sections() if pattern.search(text)]


def _ruling_refs(*texts: str) -> list[str]:
    known = ruling_ids()
    out: list[str] = []
    for text in texts:
        for m in _RULING.findall(text or ""):
            # The longest known id that the match starts with: an id is often
            # followed by more hyphenated words in a sentence.
            hit = next((m[:i] for i in range(len(m), 10, -1) if m[:i] in known and (i == len(m) or m[i] == "-")), None)
            if hit:
                out.append(hit)
    return out


def _quote_of(rules: Any, field: str, quotes: Mapping[str, str] | None) -> str | None:
    if quotes and quotes.get(field):
        return quotes[field]
    values = getattr(rules, "values", None) or {}
    r = values.get(field)
    prov = getattr(r, "prov", None)
    return getattr(prov, "quote", None) or None


def _field_quotes(rules: Any, fields: Iterable[str], quotes: Mapping[str, str] | None) -> list[str]:
    out = []
    for f in fields:
        q = _quote_of(rules, f, quotes)
        if q:
            out.append(q)
    return out


def _lever_quotes(rules: Any, fact: str) -> list[str]:
    """The quote of every value in the zone the site fact moves."""
    out = []
    for r in (getattr(rules, "values", None) or {}).values():
        if fact in (getattr(r, "levers", ()) or ()) or fact in (getattr(r, "when", ()) or ()):
            q = getattr(getattr(r, "prov", None), "quote", None)
            if q:
                out.append(q)
    return out


def _unique(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(i.strip() for i in items if i and i.strip()))


def flag_spec(code: str) -> Spec | None:
    """A flag type's own spec, else its family's (with the registry's
    description filled in), else None."""
    reg = register()
    if code in reg.flags:
        return reg.flags[code]
    for prefix, spec in reg.families.items():
        if code.startswith(prefix):
            if "{description}" in spec.measure:
                from flats.score import flags as flag_plan

                t = flag_plan.registry().types.get(code)
                words = t.description.strip() if t else code
                spec = spec.model_copy(update={"measure": spec.measure.replace("{description}", words)})
            return spec
    return None


def _jurisdiction(rules: Any, jurisdiction: str | None) -> str | None:
    return jurisdiction or getattr(rules, "jurisdiction", None)


def _from_spec(spec: Spec | None, rules: Any, jurisdiction: str | None, quotes: Mapping[str, str] | None) -> tuple[list[str], list[str]]:
    if spec is None:
        return [], []
    code = _field_quotes(rules, spec.fields, quotes) + list(spec.doc)
    where = _jurisdiction(rules, jurisdiction)
    if spec.config and where:
        code += list(_place_quotes(spec.config, where))
    return code, list(spec.ruling)


def for_flag(
    flag: Any,
    rules: Any = None,
    *,
    jurisdiction: str | None = None,
    quotes: Mapping[str, str] | None = None,
) -> Cite:
    """What one flag rests on, on this zone."""
    from flats.score import flags as flag_plan

    spec = flag_spec(flag.code)
    source = flag.source or ""
    code = _doc_refs(source) + _section_refs(source)
    ruling = _ruling_refs(source, flag.by)
    t = flag_plan.registry().types.get(flag.code)
    names = list(t.key) if t is not None else []
    parts = dict(zip(names, (flag.key or "").split(flag_plan.SEP)))
    if parts.get("field"):
        code += _field_quotes(rules, [parts["field"]], quotes)
    if parts.get("check"):
        from flats.score.screen import CHECK_FIELD

        code += _field_quotes(rules, [CHECK_FIELD.get(parts["check"], parts["check"])], quotes)
    fact = parts.get("fact")
    if fact:
        area = register().areas.get(fact) if flag.code == "RESOURCE-PERMIT" else None
        if area is not None:
            code += list(area.quote)
            ruling += list(area.ruling)
        else:
            code += _lever_quotes(rules, fact)
    more, rulings_ = _from_spec(spec, rules, jurisdiction, quotes)
    return Cite(
        code=_unique(code + more),
        ruling=_unique(ruling + rulings_),
        measure=spec.measure if spec else "",
        design=spec.design if spec else "",
    )


def for_bind(
    bind: Any,
    rules: Any = None,
    *,
    jurisdiction: str | None = None,
    quotes: Mapping[str, str] | None = None,
) -> Cite:
    """What one bind rests on, on this zone."""
    from flats.score.screen import CHECK_FIELD

    spec = register().binds.get(bind.check)
    source = bind.source or ""
    code = _doc_refs(source) + _section_refs(source)
    ruling = _ruling_refs(source)
    field = CHECK_FIELD.get(bind.check)
    if field is None and bind.check in (getattr(rules, "values", None) or {}):
        field = bind.check
    if field:
        code += _field_quotes(rules, [field], quotes)
    more, rulings_ = _from_spec(spec, rules, jurisdiction, quotes)
    measure = spec.measure if spec else ""
    if not measure and field:
        # The measurement half of a zone-field check: what was measured and
        # the figure it was held to. The code half is the field's quote.
        measure = f"the lot's measured {bind.check} against the zone's {field}"
    return Cite(
        code=_unique(code + more),
        ruling=_unique(ruling + rulings_),
        measure=measure,
        design=spec.design if spec else "",
    )


def cited(
    items: Sequence[Any],
    rules: Any = None,
    *,
    jurisdiction: str | None = None,
    quotes: Mapping[str, str] | None = None,
) -> tuple[Any, ...]:
    """The flags or binds with their citations attached; nothing else changes."""
    out = []
    for item in items:
        how = for_bind if hasattr(item, "check") else for_flag
        out.append(dataclasses.replace(item, cite=how(item, rules, jurisdiction=jurisdiction, quotes=quotes)))
    return tuple(out)


def resolve(item: Mapping[str, Any], rules: Any = None, *, jurisdiction: str | None = None) -> Cite:
    """A stored flag's or bind's citation, re-read from today's config.

    ``item`` is the reason as the row holds it (``code``/``key``/``by``/
    ``source`` or ``check``/``source``); ``rules`` the zone's
    :class:`~flats.rules.resolver.ZoneResolution`. Its :attr:`Cite.key`
    equals the stored one when today's config reads the reason as the run did.
    """
    from flats.score import flags as flag_plan

    if "check" in item:
        return for_bind(flag_plan.Bind.from_json(item), rules, jurisdiction=jurisdiction)
    return for_flag(flag_plan.Flag.from_json(item), rules, jurisdiction=jurisdiction)


__all__ = ["Area", "Cite", "Register", "Spec", "cited", "flag_spec", "for_bind", "for_flag", "register", "resolve"]
