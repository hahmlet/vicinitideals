"""Flags and binding parameters -- the two kinds of reason a lot is not green.

Steph's flag plan (``FLATS Flag System Plan.md``, 2026-10-02) splits what we
do not know from what we know:

* A **flag** is an unknown: "look at this". It carries no colour. Its type,
  in the registry (``flats/config/flags.yaml``), holds the risk, the
  severity, how it gets resolved and who owns it.
* A **binding parameter** (:class:`Bind`) is a known that blocks: a
  confirmed standard this lot misses with this pod. Only the screen makes
  one, and only binds make a lot RED.

The colour is never stored as an input. :func:`colour` derives it from the
binds, the flags, the registry and the rule set (``flats/config/colour.yaml``),
so changing a tolerance or a severity is an edit to a setting, not a
re-screen.

Steph's answers of 2026-10-02, which this module encodes:

1. *"We aren't accepting variances at all at this time. We need to log these,
   but for now, items requiring variance go red."* Every miss is a bind; the
   path round it rides on the bind (:attr:`Bind.relief`) so it can be
   reviewed later, and ``accept_approvals`` in the rule set is empty.
2. A flag a lot clears even at its worst reading stays a flag at severity 0
   (:attr:`Flag.severity`), and *"items with risk < 3 (or whatever we decide)
   are still green"* -- ``yellow_at_severity``.
3. A minimum density missed is a flag, not a bind: *"Everything is a flag if
   it could potentially harm a lot. It would just be a low risk flag. Maybe
   a 2."* (``DENSITY-MIN``.)
4. The colour shown stays the "as if signed" one.

Everything human-owned -- risk, severity, resolution, scope, priority, the
rule set -- is a file a person edits. A type nobody approved yet counts at its
proposed values (``status: pending``), as the plan says.
"""

from __future__ import annotations

import contextlib
import contextvars
import enum
import json
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from flats.rules.conditions import CONDITIONS

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
REGISTRY_PATH = CONFIG_DIR / "flags.yaml"
COLOUR_PATH = CONFIG_DIR / "colour.yaml"


class Colour(str, enum.Enum):
    """The traffic light the flag plan asks for: three colours, no fourth.

    Today's UNKNOWN is a lot with open flags, which is YELLOW here; today's
    YELLOW (a miss with a path round it) is a bind, which is RED until the
    rule set accepts that path."""

    green = "green"
    yellow = "yellow"
    red = "red"


class Kind(str, enum.Enum):
    #: A value with a range: the instance must carry its bounds.
    parametric = "parametric"
    #: Something that holds or does not.
    categorical = "categorical"


class Risk(str, enum.Enum):
    """How likely the bad answer is the true one. The number each band
    stands for lives in the rule set (``risk_bands``), human-owned."""

    remote = "remote"
    unlikely = "unlikely"
    possible = "possible"
    likely = "likely"
    near_certain = "near_certain"


class Resolution(str, enum.Enum):
    #: An email or a call to an agency.
    external_inquiry = "external_inquiry"
    #: A handful of shared documents somebody reads.
    document_review = "document_review"
    #: A person looks at each lot (a deed, a survey, the site).
    per_lot_review = "per_lot_review"
    #: A map layer we acquire, or a measurement we take ourselves. Most of
    #: today's unknowns are a fact no layer answered yet, not a question for
    #: anybody. The PREFERRED way to close a flag (Steph 2026-10-03: the
    #: other three are "the failure mode").
    measurement = "measurement"


class Scope(str, enum.Enum):
    #: One answer resolves every lot with the same key.
    shared = "shared"
    per_lot = "per_lot"


class Priority(str, enum.Enum):
    now = "now"
    next = "next"
    later = "later"
    parked = "parked"


class TypeStatus(str, enum.Enum):
    #: Proposed; counts at its proposed values until a person approves it.
    pending = "pending"
    approved = "approved"


#: The parts a resolution key may be built from.
KEY_PARTS = frozenset({"jurisdiction", "zone", "field", "check", "fact", "lot", "design"})

#: Pod dimensions an unfavourable answer could be absorbed by.
POD_DIMENSIONS = frozenset(
    {"footprint_width", "footprint_depth", "height", "stories", "units", "parking", "ground_story"}
)

_CODE = re.compile(r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)*$")

#: The ``lot`` part of a key, as the screen writes it: the screen never
#: knows which parcel it is measuring. :func:`dumps` puts the lot's id in.
LOT = "@"

#: Between the parts of a key. Not "/": a jurisdiction is a path
#: (``or/multnomah/portland``).
SEP = "|"


class FlagType(BaseModel):
    """One row of the registry. Every field is required; nothing defaults."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    description: str = Field(min_length=10)
    kind: Kind
    risk: Risk
    #: 1-10: the chance the lot goes red if the answer goes against us
    #: (10 = 100%). Human-owned.
    severity: int = Field(ge=1, le=10)
    #: The pod dimension that could absorb a bad answer, or None.
    absorbs: str | None
    resolution: Resolution
    scope: Scope
    #: What the resolution key is made of, in order.
    key: tuple[str, ...] = Field(min_length=1)
    #: Who or what answers it.
    path: str = Field(min_length=3)
    priority: Priority
    status: TypeStatus
    approved_by: str | None
    approved_on: date | None
    #: The screen reason code(s) this type replaced -- the reconciliation
    #: against the colours from before flags existed reads it.
    raised_from: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> "FlagType":
        if not _CODE.match(self.code):
            raise ValueError(f"{self.code!r}: codes are UPPER-CASE words joined by hyphens")
        bad = set(self.key) - KEY_PARTS
        if bad:
            raise ValueError(f"{self.code}: unknown key parts {sorted(bad)}")
        if self.absorbs is not None and self.absorbs not in POD_DIMENSIONS:
            raise ValueError(f"{self.code}: absorbs {self.absorbs!r} is not a pod dimension")
        if self.scope is Scope.per_lot and "lot" not in self.key:
            raise ValueError(f"{self.code}: a per-lot type's key must include the lot")
        if self.scope is Scope.shared and "lot" in self.key:
            raise ValueError(f"{self.code}: a shared type's key cannot include the lot")
        approved = self.status is TypeStatus.approved
        if approved != (self.approved_by is not None and self.approved_on is not None):
            raise ValueError(
                f"{self.code}: approved_by and approved_on are set exactly when status is approved"
            )
        return self


class ColourRules(BaseModel):
    """The rule set that turns binds and flags into a colour. Human-owned."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: A lot with any open flag at this severity or above is YELLOW.
    yellow_at_severity: int = Field(ge=1, le=10)
    #: Relief conditions (``adjustment``, ``variance``, ``conditional_use``
    #: ...) whose path we will take. A bind whose relief is one of these is a
    #: question, not a wall. Empty: Steph 2026-10-02, no variances.
    accept_approvals: tuple[str, ...]
    #: Severity a bind carries when ``accept_approvals`` opens it.
    approval_severity: int = Field(ge=1, le=10)
    #: A bind short of its standard by less than this, in the check's own
    #: units, is a near miss: a question for the survey, not a wall. Steph
    #: 2026-10-02: "everything 1-20' goes to red ... except short by under
    #: 1'". Checks not named here have no near miss.
    near_miss: dict[str, float] = Field(default_factory=dict)
    #: Severity a near miss counts as.
    near_miss_severity: int = Field(default=4, ge=1, le=10)
    #: The number each risk band stands for. Pending approval.
    risk_bands: dict[Risk, float]
    status: TypeStatus
    approved_by: str | None
    approved_on: date | None
    note: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> "ColourRules":
        missing = set(Risk) - set(self.risk_bands)
        if missing:
            raise ValueError(f"risk_bands misses {sorted(m.value for m in missing)}")
        if any(v <= 0 for v in self.near_miss.values()):
            raise ValueError("a near-miss line is a positive shortfall")
        if any(not 0.0 < p <= 1.0 for p in self.risk_bands.values()):
            raise ValueError("a risk band is a probability above 0 and at most 1")
        for name in self.accept_approvals:
            c = CONDITIONS.get(name)
            if c is None or c.kind != "relief":
                raise ValueError(f"accept_approvals: {name!r} is not a registered relief")
        approved = self.status is TypeStatus.approved
        if approved != (self.approved_by is not None and self.approved_on is not None):
            raise ValueError("approved_by and approved_on are set exactly when status is approved")
        return self


class Registry:
    """Every flag type, by code."""

    def __init__(self, types: Iterable[FlagType]) -> None:
        self.types: dict[str, FlagType] = {}
        for t in types:
            if t.code in self.types:
                raise ValueError(f"flag type {t.code} registered twice")
            self.types[t.code] = t

    def __getitem__(self, code: str) -> FlagType:
        try:
            return self.types[code]
        except KeyError:
            raise KeyError(
                f"flag type {code} is not in the registry -- propose it in flags.yaml "
                "(status: pending) rather than raising an unregistered flag"
            ) from None

    def __contains__(self, code: object) -> bool:
        return code in self.types

    def __iter__(self):
        return iter(self.types.values())

    def __len__(self) -> int:
        return len(self.types)


def parse_registry(text: str) -> Registry:
    data = yaml.safe_load(text)
    return Registry(FlagType(code=code, **body) for code, body in (data.get("types") or {}).items())


@lru_cache(maxsize=8)
def _load_registry_cached(path: str, mtime_ns: int) -> Registry:
    del mtime_ns
    return parse_registry(Path(path).read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def _resolved(path: Path) -> Path:
    """Where a whole path leads, asked of the disk once: a screen reads the
    rule set thousands of times a lot. The file itself is looked at every time."""
    return path.resolve()


def load_registry(path: Path = REGISTRY_PATH) -> Registry:
    path = _resolved(path) if path.is_absolute() else path.resolve()
    return _load_registry_cached(str(path), path.stat().st_mtime_ns)


@lru_cache(maxsize=8)
def _load_rules_cached(path: str, mtime_ns: int) -> ColourRules:
    del mtime_ns
    return ColourRules(**yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def load_rules(path: Path = COLOUR_PATH) -> ColourRules:
    path = _resolved(path) if path.is_absolute() else path.resolve()
    return _load_rules_cached(str(path), path.stat().st_mtime_ns)


#: What :func:`registry` and :func:`colour_rules` read while a chunk of lots is
#: screened; None outside :func:`read_once`.
_HELD: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("flag_files", default=None)


@contextlib.contextmanager
def read_once() -> Iterator[None]:
    """The two files as they were first read, for a run of lots: a slow lot asks
    for them some hundred thousand times, and even looking whether they changed
    was a twentieth of its time."""
    token = _HELD.set({})
    try:
        yield
    finally:
        _HELD.reset(token)


def registry() -> Registry:
    held = _HELD.get()
    if held is None:
        return load_registry()
    return held.get("registry") or held.setdefault("registry", load_registry())


def colour_rules() -> ColourRules:
    held = _HELD.get()
    if held is None:
        return load_rules()
    return held.get("rules") or held.setdefault("rules", load_rules())


# --- a person's decision, written into the files --------------------------
#
# Steph sets the human-owned numbers on the approval page (/flats/flags). The
# page writes a row to ``flats.flag_decisions``; the drain
# (``scripts/flats_drain_flag_decisions.py``) is the only writer of
# ``status: approved``, and it writes through these two functions. They edit
# the files line by line, so the comments a person wrote stay where they are,
# and they re-read what they wrote: a decision that does not load back to
# exactly the values decided is refused, not half-applied.

#: What the approval page sets on a flag type. ``scope`` and ``key`` stay
#: with the file: a change of scope is a change of key, which is a change to
#: the screen that raises the flag, not a number.
TYPE_DECIDED = ("risk", "severity", "absorbs", "resolution", "priority")

#: What the approval page sets on the rule set.
RULES_DECIDED = (
    "yellow_at_severity",
    "risk_bands",
    "approval_severity",
    "near_miss",
    "near_miss_severity",
)

_PLAIN = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        value = value.value
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    if _PLAIN.match(text) and text not in {"null", "true", "false", "yes", "no", "on", "off"}:
        return text
    return json.dumps(text)


def _set_line(lines: list[str], start: int, end: int, indent: str, name: str, value: Any) -> None:
    pattern = re.compile(rf"^{indent}{re.escape(name)}:(\s|$)")
    for i in range(start, end):
        if pattern.match(lines[i]):
            lines[i] = f"{indent}{name}: {_scalar(value)}\n"
            return
    raise ValueError(f"{name}: no such line to set")


def _block(lines: list[str], header: re.Pattern[str], child: str) -> tuple[int, int]:
    """The lines under ``header``: from it to the first line not indented to ``child``."""
    for i, line in enumerate(lines):
        if header.match(line):
            end = i + 1
            while end < len(lines) and (
                lines[end].startswith(child) or not lines[end].strip()
            ):
                end += 1
            return i + 1, end
    raise ValueError(f"{header.pattern}: not in the file")


def decide_type(
    text: str, code: str, values: Mapping[str, Any], *, by: str, on: date
) -> str:
    """``flags.yaml`` with ``code`` set to ``values`` and approved by ``by``."""
    unknown = set(values) - set(TYPE_DECIDED)
    if unknown:
        raise ValueError(f"{code}: not set from the approval page: {sorted(unknown)}")
    if not by:
        raise ValueError(f"{code}: an approval names who approved it")
    lines = text.splitlines(keepends=True)
    start, end = _block(lines, re.compile(rf"^  {re.escape(code)}:\s*$"), "    ")
    settled = {**values, "status": TypeStatus.approved, "approved_by": by, "approved_on": on}
    for name, value in settled.items():
        _set_line(lines, start, end, "    ", name, value)
    out = "".join(lines)
    got = parse_registry(out)[code]
    want = FlagType(**{**got.model_dump(), **settled})
    if got != want:
        raise ValueError(f"{code}: the file did not take the decision as made")
    return out


def decide_rules(text: str, values: Mapping[str, Any], *, by: str, on: date) -> str:
    """``colour.yaml`` with ``values`` set and the rule set approved by ``by``."""
    unknown = set(values) - set(RULES_DECIDED)
    if unknown:
        raise ValueError(f"rule set: not set from the approval page: {sorted(unknown)}")
    if not by:
        raise ValueError("rule set: an approval names who approved it")
    lines = text.splitlines(keepends=True)
    whole = (0, len(lines))
    settled = {**values, "status": TypeStatus.approved, "approved_by": by, "approved_on": on}
    for name, value in settled.items():
        if isinstance(value, Mapping):
            start, end = _block(lines, re.compile(rf"^{re.escape(name)}:\s*$"), "  ")
            for sub, v in value.items():
                _set_line(lines, start, end, "  ", str(getattr(sub, "value", sub)), v)
        else:
            _set_line(lines, *whole, "", name, value)
    out = "".join(lines)
    got = ColourRules(**yaml.safe_load(out))
    merged = got.model_dump()
    for name, value in settled.items():
        if isinstance(value, Mapping):
            merged[name] = {**merged[name], **value}
        else:
            merged[name] = value
    if got != ColourRules(**merged):
        raise ValueError("rule set: the file did not take the decision as made")
    return out


def fact_code(fact: str) -> str:
    """The flag type for a site fact nobody observed: ``FACT-CORNER-LOT``."""
    return "FACT-" + fact.upper().replace("_", "-")


@dataclass(frozen=True, slots=True)
class Flag:
    """One open flag on one lot x design."""

    code: str
    #: The resolution key's value, :data:`SEP`-joined in the type's key order.
    key: str
    #: The screen reason this flag stands for (the reconciliation reads it).
    by: str
    #: Low and high, for a parametric type.
    bounds: tuple[float, float] | None = None
    #: Where it came from: the rule, the citation, the measurement.
    source: str = ""
    #: This lot's own severity where it differs from the type's -- 0 when
    #: the lot clears even at the flag's worst reading (Steph 2026-10-02).
    severity: int | None = None
    #: What the reason rests on -- a held code passage, a ruling id, or a
    #: measurement/design note (:class:`flats.score.cites.Cite`), attached
    #: where the row is written. Never read by the colour, never compared.
    cite: Any = field(default=None, compare=False)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "key": self.key, "by": self.by}
        if self.bounds is not None:
            out["bounds"] = [self.bounds[0], self.bounds[1]]
        if self.source:
            out["source"] = self.source
        if self.severity is not None:
            out["severity"] = self.severity
        if self.cite:
            out["cite"] = _cite_key(self.cite)
        return out

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> "Flag":
        b = d.get("bounds")
        return cls(
            code=d["code"],
            key=d["key"],
            by=d["by"],
            bounds=(float(b[0]), float(b[1])) if b is not None else None,
            source=d.get("source", ""),
            severity=d.get("severity"),
            cite=_cite_from(d.get("cite")),
        )


@dataclass(frozen=True, slots=True)
class Bind:
    """A confirmed standard this lot misses with this pod.

    Generated only by the screen. ``relief`` is the path the code offers
    round it -- logged, not taken, while the rule set accepts no approvals."""

    #: The check that failed (``fit_ft``, ``min_lot_area_sqft``, ``use``).
    check: str
    #: Measured and required, in the check's own units. None for the use gate.
    observed: float | None
    threshold: float | None
    #: How far short, in the check's units; None for the use gate.
    shortfall: float | None
    #: Citation of the standard, where the rule carries one.
    source: str = ""
    #: The registered relief condition that could clear it, if any.
    relief: str | None = None
    #: That path's tier (``administrative``, ``discretionary``, ``unavailable``).
    relief_tier: str | None = None
    #: Whether anybody has read the chapter granting that path.
    relief_confirmed: bool = False
    #: What the miss rests on (:class:`flats.score.cites.Cite`), as on
    #: :attr:`Flag.cite`. Never read by the colour, never compared.
    cite: Any = field(default=None, compare=False)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"check": self.check}
        for name in ("observed", "threshold", "shortfall"):
            v = getattr(self, name)
            if v is not None:
                out[name] = round(float(v), 3)
        if self.source:
            out["source"] = self.source
        if self.relief is not None:
            out["relief"] = self.relief
        if self.relief_tier is not None:
            out["relief_tier"] = self.relief_tier
        if self.relief_confirmed:
            out["relief_confirmed"] = True
        if self.cite:
            out["cite"] = _cite_key(self.cite)
        return out

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> "Bind":
        return cls(
            check=d["check"],
            observed=d.get("observed"),
            threshold=d.get("threshold"),
            shortfall=d.get("shortfall"),
            source=d.get("source", ""),
            relief=d.get("relief"),
            relief_tier=d.get("relief_tier"),
            relief_confirmed=bool(d.get("relief_confirmed", False)),
            cite=_cite_from(d.get("cite")),
        )


def _cite_key(cite: Any) -> Any:
    """What a row stores for a cite: its short key
    (:attr:`flats.score.cites.Cite.key`), never the full text, which is
    re-read from config where the reason is shown (2026-12-05: a lot row's
    cites cost ~3 KB in full)."""
    key = getattr(cite, "key", None)
    return key if isinstance(key, str) else cite


def _cite_from(d: Any) -> Any:
    """A stored ``cite`` back: its key as a string, or a full
    :class:`flats.score.cites.Cite` from a row written with one; None when
    there is none."""
    if not d:
        return None
    if isinstance(d, str):
        return d
    from flats.score.cites import Cite

    return Cite.from_json(d)


def validate(flags: Iterable[Flag], reg: Registry | None = None) -> None:
    """The write gate: an incomplete flag fails here, before it is stored.

    A registered type, a key with one value per key part, bounds exactly
    when the type is parametric (low <= high), a severity override only in
    range and only downward -- a lot may matter less than its type, never
    more, because raising a severity is a person's call."""
    reg = reg or registry()
    for f in flags:
        t = reg[f.code]
        parts = f.key.split(SEP) if f.key else []
        if len(parts) != len(t.key) or not all(parts):
            raise ValueError(f"{f.code}: key {f.key!r} does not fill {'/'.join(t.key)}")
        if not f.by:
            raise ValueError(f"{f.code}: a flag must name the screen reason that raised it")
        if (t.kind is Kind.parametric) != (f.bounds is not None):
            raise ValueError(f"{f.code}: bounds are required for parametric types and only for them")
        if f.bounds is not None and f.bounds[0] > f.bounds[1]:
            raise ValueError(f"{f.code}: bounds {f.bounds} run backwards")
        if f.severity is not None and not 0 <= f.severity <= t.severity:
            raise ValueError(
                f"{f.code}: a lot's severity {f.severity} must lie between 0 and its type's {t.severity}"
            )


def make(
    code: str,
    by: str,
    parts: Mapping[str, Any],
    *,
    bounds: tuple[float, float] | None = None,
    source: str = "",
    reg: Registry | None = None,
) -> Flag:
    """A flag of type ``code`` with its key filled from ``parts`` in the
    order the type names them; a part the type does not use is ignored."""
    t = (reg or registry())[code]
    missing = [p for p in t.key if parts.get(p) in (None, "")]
    if missing:
        raise ValueError(f"{code}: no value for key part(s) {missing}")
    values = [str(parts[p]) for p in t.key]
    if any(SEP in v for v in values):
        raise ValueError(f"{code}: a key part holds the separator {SEP!r}: {values}")
    return Flag(code, SEP.join(values), by, bounds=bounds, source=source)


def severity_of(flag: Flag, reg: Registry | None = None) -> int:
    """The lot's own severity if it has one, else the type's."""
    if flag.severity is not None:
        return flag.severity
    return (reg or registry())[flag.code].severity


def quiet_reasons(x: Any) -> frozenset[str]:
    """The reasons on a view (its ``reasons`` and ``flags``) that colour
    nothing: each raised a flag, and every flag it raised is below the yellow
    line on this lot. A minimum density missed (Steph 2026-10-02, rulings.yaml
    ``2026-10-02-minimum-density-a-flag``) is one; so is a site fact nobody
    observed where the lot clears even at its worst reading. A reason with a
    flag at the line or above, or with none to read, is not (FOLLOWUPS 348)."""
    reg, at = registry(), colour_rules().yellow_at_severity
    loud = {f.by for f in x.flags if severity_of(f, reg) >= at}
    return frozenset(r for r in x.reasons if r not in loud and any(f.by == r for f in x.flags))


def view_green(x: Any) -> bool:
    """Whether one view of a plan is GREEN: by its triage, or on the map's
    colour with a triage kept short of green by reasons that colour nothing
    (:func:`quiet_reasons`)."""
    return getattr(x.triage, "value", x.triage) == Colour.green.value or x.colour is Colour.green


def shown_green(s: Any) -> bool:
    """Whether a plan (its ``screening`` and ``signed`` views) could be shown
    GREEN, on either view (:func:`view_green`): the one gate of every check
    that asks only a GREEN. A gate on the triage alone passes over a plan that
    carries any note -- a minimum density missed, a fact its worst answer
    clears -- so it is GREEN unasked (FOLLOWUPS 363: 1S2E14AC  -04200)."""
    return view_green(s.screening) or view_green(s.signed)


def accepted(bind: Bind, rules: ColourRules) -> bool:
    """Whether the rule set takes the path round this bind.

    A combined path (``conditional_use+state_middle_housing``) is taken only
    when every part of it is accepted."""
    if bind.relief is None or bind.relief_tier == "unavailable":
        return False
    return all(part in rules.accept_approvals for part in bind.relief.split("+"))


def near_miss(bind: Bind, rules: ColourRules) -> bool:
    """Whether this bind misses by less than the rule set's near-miss line."""
    line = rules.near_miss.get(bind.check)
    return line is not None and bind.shortfall is not None and 0 <= bind.shortfall < line


def colour(
    binds: Sequence[Bind],
    flags: Sequence[Flag],
    *,
    reg: Registry | None = None,
    rules: ColourRules | None = None,
) -> Colour:
    """RED on any bind the rule set neither waives nor counts as a near
    miss; YELLOW on any open flag, waived bind or near miss at
    ``yellow_at_severity`` or above; else GREEN."""
    reg = reg or registry()
    rules = rules or colour_rules()
    near = [b for b in binds if near_miss(b, rules)]
    waived = [b for b in binds if accepted(b, rules) and not near_miss(b, rules)]
    if len(waived) + len(near) < len(binds):
        return Colour.red
    if waived and rules.approval_severity >= rules.yellow_at_severity:
        return Colour.yellow
    if near and rules.near_miss_severity >= rules.yellow_at_severity:
        return Colour.yellow
    if any(severity_of(f, reg) >= rules.yellow_at_severity for f in flags):
        return Colour.yellow
    return Colour.green


def dumps(items: Sequence[Flag] | Sequence[Bind], *, lot: str | None = None) -> str:
    """The bridge column: a compact JSON list, '' when empty. ``lot`` fills
    the :data:`LOT` part of a flag's key with the parcel's id."""
    if not items:
        return ""
    rows = [i.as_json() for i in items]
    if lot is not None:
        for r in rows:
            if "key" in r:
                r["key"] = SEP.join(lot if part == LOT else part for part in r["key"].split(SEP))
    return json.dumps(rows, separators=(",", ":"))


def flags_from(text: Any) -> list[Flag]:
    if not text or not isinstance(text, str):
        return []
    return [Flag.from_json(d) for d in json.loads(text)]


def binds_from(text: Any) -> list[Bind]:
    if not text or not isinstance(text, str):
        return []
    return [Bind.from_json(d) for d in json.loads(text)]


__all__ = [
    "Bind",
    "Colour",
    "ColourRules",
    "Flag",
    "FlagType",
    "Kind",
    "LOT",
    "Priority",
    "Registry",
    "Resolution",
    "Risk",
    "SEP",
    "Scope",
    "TypeStatus",
    "accepted",
    "binds_from",
    "colour",
    "colour_rules",
    "dumps",
    "fact_code",
    "flags_from",
    "load_registry",
    "load_rules",
    "make",
    "near_miss",
    "quiet_reasons",
    "registry",
    "severity_of",
    "validate",
]
