"""A newer OM for a property already on the board or already a deal (FOLLOWUPS 275).

Two merges, both started by Steph and never on their own:

- **Row into row** (no deal yet): the newer reading is kept, what it does not
  say is filled in from the older one, and the older row folds under it.
  ``unmerge_row`` puts both back.
- **OM into a deal**: ``compare`` lists every number that differs, the deal's
  beside the new OM's, and ``apply`` writes the ones Steph ticked.

"Changed by hand" (Steph 12-16: default to the hand-changed number, but the
new OM may change it) is read off, not recorded: a number in the deal that no
earlier OM of this deal said is Steph's. Those start unticked; everything an
earlier OM put there starts ticked.

Same property = the same street address, or a shared tax lot number. A wrong
match costs nothing, because only Steph's click merges.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services import replacement_reserve

# ---------------------------------------------------------------------------
# The same property
# ---------------------------------------------------------------------------

_DIRS = {
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "NORTHEAST": "NE",
    "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW",
}
_DIR_SET = set(_DIRS.values())
_SUFFIXES = set(
    "ST STREET AVE AV AVENUE RD ROAD DR DRIVE LN LANE CT COURT PL PLACE BLVD BOULEVARD "
    "WAY PKWY PARKWAY CIR CIRCLE TER TERRACE LOOP HWY HIGHWAY".split()
)


@dataclass(frozen=True)
class Address:
    number: str
    street: frozenset[str]
    dirs: frozenset[str]
    city: frozenset[str]
    zip: str


def parse_address(text: str | None) -> Address | None:
    """The comparable parts of a street address; None when there is no number.

    A range ("1570-1590 James Street") goes by its first number.
    """
    s = re.sub(r"[|\n]", ",", (text or "").upper()).replace(".", " ")
    m = re.search(r"\b(\d+)(?:\s*[-–&]\s*\d+)*\s+(?=[A-Z0-9])(.*)", s)
    if not m:
        return None
    tokens = re.findall(r"[A-Z0-9]+|,", m[2])
    names: list[str] = []
    dirs: list[str] = []
    i = 0
    while i < len(tokens):
        tok = _DIRS.get(tokens[i], tokens[i])
        if tok == "," and names:
            break
        i += 1
        if tok in _DIR_SET:
            dirs.append(tok)
        elif tok in _SUFFIXES and names:
            after = _DIRS.get(tokens[i], tokens[i]) if i < len(tokens) else ""
            if after in _DIR_SET:
                dirs.append(after)
                i += 1
            break
        elif tok != ",":
            names.append(tok)
    if not names:
        return None
    rest = [t for t in tokens[i:] if t != ","]
    zips = [t for t in rest if re.fullmatch(r"\d{5}", t)]
    city = frozenset(t for t in rest if t.isalpha() and t not in ("OR", "OREGON", "USA"))
    return Address(m[1], frozenset(names), frozenset(dirs), city, zips[-1] if zips else "")


def same_address(a: Address | None, b: Address | None) -> bool:
    if a is None or b is None or a.number != b.number or a.street != b.street:
        return False
    if a.dirs and b.dirs and a.dirs != b.dirs:
        return False
    if a.zip and b.zip:
        return a.zip == b.zip
    return not a.city or not b.city or bool(a.city & b.city)


def tax_lots(text: str | None) -> frozenset[str]:
    """The tax lot numbers a field holds, letters and digits only."""
    parts = (re.sub(r"[^A-Z0-9]", "", p.upper()) for p in re.split(r"[,;|&]", text or ""))
    return frozenset(p for p in parts if len(p) >= 5 and any(c.isdigit() for c in p))


@dataclass
class Place:
    address: Address | None
    lots: frozenset[str]

    @classmethod
    def of(cls, address: str | None, apn: str | None) -> Place:
        return cls(parse_address(address), tax_lots(apn))

    def same(self, other: Place) -> bool:
        return same_address(self.address, other.address) or bool(self.lots & other.lots)


@dataclass
class Seen:
    """What an OM's property matched: an existing deal, or an earlier row."""

    kind: str  # deal | row
    id: uuid.UUID  # the opportunity, or the earlier job
    when: datetime | None
    price: Decimal | None


async def find_seen(session: Any, org_id: Any, rows: Sequence[Any]) -> dict[Any, Seen]:
    """row id -> the deal, else the newest earlier row, for the same property.

    Only rows waiting for review are looked up: a deal outranks a row, since
    that is where the numbers live.
    """
    from sqlalchemy import and_, or_, select

    from app.models.email_ingest import EmailDealSuggestion, InboundEmail
    from app.models.opportunity import Opportunity
    from app.models.project import Project

    todo = [r for r in rows if r.status == "pending_review"]
    if not todo:
        return {}
    jobs = (await session.execute(
        select(InboundEmail.id, InboundEmail.received_at, InboundEmail.status, InboundEmail.opportunity_id)
        .where(InboundEmail.org_id == org_id,
               # A deleted OM still says where the deal made from it stands.
               or_(InboundEmail.status.in_(["pending_review", "opportunity_created"]),
                   and_(InboundEmail.status == "deleted", InboundEmail.opportunity_id.is_not(None))))
    )).all()
    facts: dict[Any, dict[str, str]] = {j.id: {} for j in jobs}
    if facts:
        for job_id, path, value in (await session.execute(
            select(EmailDealSuggestion.inbound_email_id, EmailDealSuggestion.field_path,
                   EmailDealSuggestion.suggested_value)
            .where(EmailDealSuggestion.inbound_email_id.in_(list(facts)),
                   EmailDealSuggestion.field_path.in_(["address", "apn", "acquisition_cost"]))
        )).all():
            if value:
                facts[job_id].setdefault(path, value)
    places = {i: Place.of(f.get("address"), f.get("apn")) for i, f in facts.items()}

    # Deals by their own address, and by every OM already in them (the
    # deal's address may have been retyped).
    deals: dict[Any, Seen] = {}
    deal_places: list[tuple[Any, Place]] = []
    for opp_id, address, apn, price, made in (await session.execute(
        select(Opportunity.id, Opportunity.address_raw, Opportunity.apn, Opportunity.asking_price,
               Project.created_at)
        .join(Project, Project.opportunity_id == Opportunity.id)
        .where(Opportunity.org_id == org_id, Opportunity.archived.is_(False))
        .order_by(Project.created_at.desc())
    )).all():
        if opp_id not in deals:
            deals[opp_id] = Seen("deal", opp_id, made, _dec(price))
            deal_places.append((opp_id, Place.of(address, apn)))
    deal_places += [(j.opportunity_id, places[j.id]) for j in jobs if j.opportunity_id in deals]

    out: dict[Any, Seen] = {}
    for r in todo:
        mine = places.get(r.id)
        if mine is None:
            continue
        hit = next((i for i, p in deal_places if p.same(mine)), None)
        if hit is not None:
            out[r.id] = deals[hit]
            continue
        earlier = [
            j for j in jobs
            if j.status == "pending_review" and (j.received_at, j.id) < (r.received_at, r.id)
            and places[j.id].same(mine)
        ]
        if earlier:
            j = max(earlier, key=lambda x: (x.received_at, x.id))
            out[r.id] = Seen("row", j.id, j.received_at, _dec(facts[j.id].get("acquisition_cost")))
    return out


# ---------------------------------------------------------------------------
# Row into row
# ---------------------------------------------------------------------------

#: What a reading says where, copied with a filled-in value.
_COPIED = (
    "suggested_value", "confidence", "printed_value", "source_state",
    "source_task_id", "source_page", "source_quote", "source_boxes",
)
#: Page numbers of the older PDF mean nothing on the newer one.
_NOT_FILLED = {"rent_roll_pages", "operating_statement_pages"}
_SECTIONS = {"unit": "rent roll", "expense": "expenses", "income": "other income"}


def _line_kind(path: str) -> str | None:
    m = re.fullmatch(r"om_(unit|expense|income)_\d+", path)
    return m[1] if m else None


async def _reading(session: Any, job_id: Any) -> list[Any]:
    from sqlalchemy import select

    from app.models.email_ingest import EmailDealSuggestion

    return list((await session.execute(
        select(EmailDealSuggestion).where(
            EmailDealSuggestion.inbound_email_id == job_id,
            EmailDealSuggestion.source_type == "om_reader",
        ).order_by(EmailDealSuggestion.field_path)
    )).scalars().all())


async def merge_row(session: Any, keep: Any, older: Any) -> None:
    """Fold ``older`` under ``keep``, the newer reading of the same property.

    The caller commits. Anything ``keep`` says wins; a field it left blank,
    or a rent roll or expense list it does not have at all, comes from the
    older OM, whose PDF then shows beside the newer one.
    """
    from app.models.email_ingest import EmailDealSuggestion
    from app.services.om_duplicates import live_files
    from app.services.om_reader import BROKER_KEYS, FIELDS

    mine, theirs = await _reading(session, keep.id), await _reading(session, older.id)
    have = {s.field_path: s for s in mine}
    kinds = {_line_kind(s.field_path) for s in mine}
    has_broker = any(s.suggested_value for s in mine if s.field_path in BROKER_KEYS)
    # Other income is taken only with the statement it came from: a newer
    # rent roll without it may simply have folded it into the rent.
    take = {k for k in ("unit", "expense") if k not in kinds}
    if take == {"unit", "expense"} and "income" not in kinds:
        take.add("income")
    labels = {("acquisition_cost" if f.key == "asking_price" else f.key): f.label for f in FIELDS}

    filled, added, what = [], [], []
    from app.services.om_reader import MODEL_PATH

    for s in theirs:
        if MODEL_PATH.match(s.field_path):
            continue  # another set of numbers of the older OM (268 slice 3): its own reading
        kind = _line_kind(s.field_path)
        if kind is None:
            if (not s.suggested_value or s.field_path in _NOT_FILLED
                    or (s.field_path in BROKER_KEYS and has_broker)):
                continue
            blank = have.get(s.field_path)
            if blank is not None and blank.suggested_value:
                continue
            what.append(labels.get(s.field_path, s.field_path))
            if blank is not None:
                for name in _COPIED:
                    setattr(blank, name, getattr(s, name))
                filled.append(str(blank.id))
                continue
        elif kind not in take:
            continue
        elif _SECTIONS[kind] not in what:
            what.append(_SECTIONS[kind])
        copy = EmailDealSuggestion(
            id=uuid.uuid4(), inbound_email_id=keep.id, field_path=s.field_path,
            source_type=s.source_type, **{name: getattr(s, name) for name in _COPIED},
        )
        session.add(copy)
        added.append(str(copy.id))

    files = []
    if what:
        files = [{**m, "from_merge": str(older.id)} for m in live_files(older.attachments_meta)]
        keep.attachments_meta = [*(keep.attachments_meta or []), *files]
    info = dict(keep.merge_info or {})
    info["rows"] = [*info.get("rows", []), {
        "id": str(older.id), "filled": filled, "added": added, "what": what,
        "sent": older.received_at.isoformat() if older.received_at else None,
    }]
    keep.merge_info = info
    older.status = "merged"
    older.duplicate_of_id = keep.id


async def unmerge_row(session: Any, keep: Any) -> Any | None:
    """Undo the last ``merge_row``: both rows are as they were. Caller commits."""
    from sqlalchemy import delete

    from app.models.email_ingest import EmailDealSuggestion, InboundEmail

    info = dict(keep.merge_info or {})
    rows = list(info.get("rows") or [])
    if not rows:
        return None
    last = rows.pop()
    for s in await _reading(session, keep.id):
        if str(s.id) in last["filled"]:
            for name in _COPIED:
                setattr(s, name, None)
    if last["added"]:
        await session.execute(delete(EmailDealSuggestion).where(
            EmailDealSuggestion.id.in_([uuid.UUID(i) for i in last["added"]])
        ))
    keep.attachments_meta = [
        m for m in keep.attachments_meta or [] if m.get("from_merge") != last["id"]
    ]
    info["rows"] = rows
    keep.merge_info = info if any(info.values()) else None
    older = await session.get(InboundEmail, uuid.UUID(last["id"]))
    if older is not None and older.status == "merged":
        older.status = "pending_review"
        older.duplicate_of_id = None
    return older


# ---------------------------------------------------------------------------
# OM into a deal
# ---------------------------------------------------------------------------

def plain_number(value: Any) -> Decimal | None:
    """A printed or typed number as a Decimal, or None.

    Refuses anything that is not a sane-sized number ("1e999999", "NaN",
    40-digit strings): writing "1e999999" out with commas takes a million
    characters. A stored Decimal may carry many digits, so only text is
    limited by length.
    """
    if value is None:
        return None
    if not isinstance(value, Decimal):
        value = str(value).replace("$", "").replace(",", "").replace("%", "").strip()
        if not value or len(value) > 30:
            return None
    try:
        out = Decimal(value)
    except InvalidOperation:
        return None
    if not out.is_finite():
        return None
    if not out:
        return Decimal(0)
    return out if abs(out.adjusted()) <= 15 else None


_dec = plain_number


def _near(a: Any, b: Any, tol: str = "0.5") -> bool:
    x, y = _dec(a), _dec(b)
    return x is not None and y is not None and abs(x - y) <= Decimal(tol)


def _money(value: Any) -> str:
    n = _dec(value)
    return "" if n is None else "${:,.0f}".format(n)


def _plain(text: str | None) -> str:
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", (text or "").lower()).split())


def _unit_name(label: str) -> str:
    """A unit type as the OM names it: the deal's line is "<type> Rent"."""
    return re.sub(r"\s+rents?$", "", _plain(label))


def beds_baths(name: str) -> tuple[int, float | None] | None:
    """(2, 1.0) from "2BR/1BA", "2 Bed 1 Bath", "2x1"; None when not told."""
    low = (name or "").lower()
    if "studio" in low:
        return (0, None)
    m = (re.search(r"(\d+)\s*-?\s*(?:br|bd|bdrm|beds?|bedrooms?)(?![a-z])\D{0,4}(?:(\d(?:\.\d+)?)(?!\d))?", low)
         or re.match(r"\s*(\d)\s*[x/]\s*(\d(?:\.\d+)?)(?![\d])", low))
    return (int(m[1]), float(m[2]) if m[2] else None) if m else None


def pair(left: Sequence[Any], right: Sequence[Any],
         keys: Sequence[Callable[[Any], Any]]) -> list[tuple[Any | None, Any | None]]:
    """Match lines of two lists by the first key that fits; the rest stand alone.

    The first key is the printed name; repeats go to the nearest amount. A later,
    looser key counts only when it names one line on each side.
    """
    lefts, rights = list(left), list(right)
    out: list[tuple[Any | None, Any | None]] = []
    for n, key in enumerate(keys):
        for a in list(lefts):
            k = key(a)
            if k in (None, ""):
                continue
            hits = [b for b in rights if key(b) == k]
            if not hits or (n and (len(hits) > 1 or sum(key(x) == k for x in lefts) > 1)):
                continue
            best = min(hits, key=lambda b: abs(b.amount - a.amount))
            out.append((a, best))
            lefts.remove(a)
            rights.remove(best)
    order = {id(a): i for i, a in enumerate(left)}
    out.sort(key=lambda p: order[id(p[0])])
    return [*out, *((a, None) for a in lefts), *((None, b) for b in rights)]


@dataclass
class Line:
    """One income or expense line, the deal's or an OM's, in the same terms."""

    name: str
    amount: Decimal  # rent a month for a unit type; dollars a year otherwise
    count: int = 0
    sqft: float = 0.0
    kind: str = ""  # expense category, or income type
    market: float | None = None
    ref: Any = None  # the deal's row


@dataclass
class Change:
    """One number (or line) that differs, and which side starts chosen."""

    key: str
    section: str  # price | rents | income | expenses | property
    label: str
    deal: str
    om: str
    ticked: bool
    by_hand: bool = False
    note: str = ""
    apply: Callable[[], Any] | None = None


@dataclass
class Comparison:
    changes: list[Change] = field(default_factory=list)
    same: int = 0
    totals: list[dict] = field(default_factory=list)  # for the page's running totals
    from_om: bool = True  # an earlier OM is behind this deal
    income_mode: str = "revenue_opex"
    after: list[Callable[[], Any]] = field(default_factory=list)  # once any change is written
    after_rents: list[Callable[[bool], Any]] = field(default_factory=list)  # told if the rent roll changed

    @property
    def fingerprint(self) -> str:
        """Changes when the deal or the reading did since the page was shown."""
        told = [(c.key, c.deal, c.om) for c in self.changes]
        return hashlib.sha256(json.dumps(told).encode()).hexdigest()[:16]

    def section(self, name: str) -> list[Change]:
        return [c for c in self.changes if c.section == name]


def om_lines(reading: Sequence[Any], kind: str, *, found_only: bool = True) -> list[Line]:
    out = []
    for s in reading:
        if _line_kind(s.field_path) != kind:
            continue
        raw = s.suggested_value or (None if found_only else s.printed_value)
        try:
            v = json.loads(raw) if raw else None
        except ValueError:
            v = None
        if not v:
            continue
        if kind == "unit":
            if v.get("rent") is None or not v.get("name"):
                continue
            out.append(Line(v["name"], Decimal(str(v["rent"])), int(v.get("count") or 0),
                            float(v.get("sqft") or 0), market=v.get("market")))
        elif v.get("label") and v.get("amount") is not None:
            out.append(Line(v["label"], Decimal(str(v["amount"])),
                            kind=v.get("category" if kind == "expense" else "type") or "other"))
    return out


_UNIT_KEYS = (lambda x: _unit_name(x.name), lambda x: beds_baths(x.name))
_OTHER_KEYS = (lambda x: _plain(x.name), lambda x: x.kind)


def _like(line: Line, others: Sequence[Line], keys: Sequence[Callable[[Any], Any]]) -> list[Line]:
    """The earlier OMs' lines that speak of the same thing as ``line``."""
    for key in keys:
        k = key(line)
        hits = [o for o in others if k not in (None, "") and key(o) == k]
        if hits:
            return hits
    return []


async def compare(session: Any, job: Any, opportunity: Any, project: Any,
                  *, occupancy: Any = 95, management_pct: Any = 0) -> Comparison:
    """Every number of ``job``'s reading that differs from the deal's."""
    from sqlalchemy import select

    from app.models.deal import (
        IncomeStream,
        OperatingExpenseLine,
        OperationalInputs,
        Scenario,
        UseLine,
        is_percent_of_income,
    )
    from app.models.email_ingest import InboundEmail

    reading = await _reading(session, job.id)
    earlier_ids = (await session.execute(
        select(InboundEmail.id).where(InboundEmail.opportunity_id == opportunity.id, InboundEmail.id != job.id)
    )).scalars().all()
    before: list[Any] = []
    for i in earlier_ids:
        before += await _reading(session, i)
    scenario = await session.get(Scenario, project.scenario_id)
    out = Comparison(from_om=bool(before), income_mode=scenario.income_mode if scenario else "revenue_opex")

    uses = (await session.execute(select(UseLine).where(
        UseLine.project_id == project.id, UseLine.cost_category == "acquisition",
        UseLine.dev_fee_basis_bucket == "acquisition", UseLine.is_auto_acquisition_fee.is_(False),
    ))).scalars().all()
    _compare_facts(out, reading, before, opportunity, project, uses)

    streams = (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project.id).order_by(IncomeStream.label)
    )).scalars().all()
    expenses = (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id)
        .order_by(OperatingExpenseLine.label)
    )).scalars().all()
    book = _Book(session, project, occupancy,
                 empty=not streams and all(is_percent_of_income(e) for e in expenses),
                 management_pct=management_pct,
                 inputs=(await session.execute(
                     select(OperationalInputs).where(OperationalInputs.project_id == project.id)
                 )).scalar_one_or_none())
    units = [s for s in streams if _is_unit(s)]
    out.after_rents.append(book.follow_unit_count)
    _compare_units(out, book, [_stream_line(s) for s in units], reading, before)
    _compare_amounts(out, book, "income", [_stream_line(s) for s in streams if not _is_unit(s)], reading, before)
    _compare_amounts(out, book, "expense", [_expense_line(project, e) for e in expenses], reading, before)
    return out


def _is_unit(s: Any) -> bool:
    kind = getattr(s.stream_type, "value", s.stream_type)
    return kind == "residential_rent" and s.amount_per_unit_monthly is not None


def _stream_line(s: Any) -> Line:
    kind = str(getattr(s.stream_type, "value", s.stream_type))
    if _is_unit(s):
        return Line(s.label, Decimal(str(s.amount_per_unit_monthly)), int(s.unit_count or 0), kind=kind, ref=s)
    monthly = Decimal(str(s.amount_fixed_monthly or 0))
    monthly += Decimal(str(s.amount_per_unit_monthly or 0)) * int(s.unit_count or 0)
    return Line(s.label, monthly * 12, kind=kind, ref=s)


def _expense_line(project: Any, e: Any) -> Line:
    """The import keeps the OM's own wording in ``notes`` when it differs."""
    from app.models.deal import resolve_opex_annual_amount

    amount = resolve_opex_annual_amount(project, e.per_type, e.per_value, e.annual_amount)
    return Line(e.notes or e.label, amount, kind=e.label, ref=e)


def _compare_facts(out: Comparison, reading: Sequence[Any], before: Sequence[Any],
                   opp: Any, project: Any, uses: Sequence[Any]) -> None:
    from app.services.om_reader import FIELDS

    said = {s.field_path: s.suggested_value for s in reading if s.suggested_value}
    past: dict[str, list[str]] = {}
    for s in before:
        if s.suggested_value:
            past.setdefault(s.field_path, []).append(s.suggested_value)

    price = _dec(said.get("acquisition_cost"))
    if price is not None and len(uses) == 1:
        use = uses[0]
        now = _dec(use.amount) or Decimal(0)
        if _near(now, price):
            out.same += 1
        else:
            by_hand = now != 0 and not any(_near(now, p) for p in past.get("acquisition_cost", []))

            def set_price(use: Any = use, now: Decimal = now) -> None:
                use.amount = price
                if project.acquisition_price is not None and _near(project.acquisition_price, now):
                    project.acquisition_price = price

            out.changes.append(Change(
                "price", "price", "Purchase price in the deal", _money(now) if now else "", _money(price),
                ticked=not by_hand, by_hand=by_hand, note=_first_said(by_hand, past.get("acquisition_cost"), _money),
                apply=set_price,
            ))

    specs = {("acquisition_cost" if f.key == "asking_price" else f.key): f for f in FIELDS}
    for path, (attr, kind) in OPPORTUNITY_FIELDS.items():
        value = said.get(path)
        new = value if kind == "text" else _dec(value)
        if not new or (kind == "int" and not _int_ok(attr, new)):
            continue
        now = getattr(opp, attr)
        show = _money if specs[path].kind == "money" else _figure if kind != "text" else str
        if _same_fact(path, kind, now, new):
            out.same += 1
            continue
        blank = now in (None, "")
        by_hand = not blank and not any(_same_fact(path, kind, now, p) for p in past.get(path, []))

        def set_fact(attr: str = attr, kind: str = kind, new: Any = new) -> None:
            if kind == "text" and attr in ("listing_name", "property_type"):
                new = new[:255]
            setattr(opp, attr, int(new) if kind == "int" else new)

        out.changes.append(Change(
            f"fact:{path}", "property", specs[path].label, "" if blank else show(now), show(new),
            ticked=not by_hand, by_hand=by_hand, note=_first_said(by_hand, past.get(path), show), apply=set_fact,
        ))


#: OM field -> (Opportunity attribute, kind); the review page's create uses it too.
OPPORTUNITY_FIELDS: dict[str, tuple[str, str]] = {
    "property_name": ("listing_name", "text"),
    "address": ("address_raw", "text"),
    "acquisition_cost": ("asking_price", "decimal"),
    "unit_count": ("units", "int"),
    "property_type": ("property_type", "text"),
    "building_sf": ("gba_sqft", "decimal"),
    "lot_size": ("lot_sqft", "decimal"),
    "year_built": ("year_built", "int"),
    "noi": ("noi", "decimal"),
    "cap_rate": ("cap_rate", "decimal"),
    "occupancy": ("occupancy_pct", "decimal"),
    "zoning": ("zoning", "text"),
    "apn": ("apn", "text"),
}

#: Plausible ranges for whole-number Opportunity fields; outside = left unset.
INT_RANGES: dict[str, tuple[int, int]] = {"units": (0, 100_000), "year_built": (1700, 2100)}


def _int_ok(attr: str, number: Decimal) -> bool:
    low, high = INT_RANGES.get(attr, (0, 1_000_000))
    return low <= number <= high


def _figure(value: Any) -> str:
    n = _dec(value)
    if n is None:
        return str(value or "")
    # A year is not "1,978".
    return f"{n:,.2f}".rstrip("0").rstrip(".") if n >= 10_000 or n % 1 else str(int(n))


def _same_fact(path: str, kind: str, a: Any, b: Any) -> bool:
    if kind != "text":
        return _near(a, b, "0.005" if path in ("cap_rate", "occupancy") else "0.5")
    if path == "address" and same_address(parse_address(a), parse_address(b)):
        return True
    if path == "apn" and tax_lots(a) and tax_lots(a) == tax_lots(b):
        return True
    return _plain(a) == _plain(b)


def _first_said(by_hand: bool, past: Sequence[Any] | None, show: Callable[[Any], str]) -> str:
    return f"the earlier OM said {show(past[-1])}" if by_hand and past else ""


class _Book:
    """Writes to the deal's income and expense lines, as the import step does."""

    phases = ("lease_up", "stabilized")

    def __init__(self, session: Any, project: Any, occupancy: Any, *, empty: bool, management_pct: Any = 0,
                 inputs: Any = None):
        self.session, self.project, self.occupancy = session, project, occupancy
        #: The deal's inputs row: holds the per-unit replacement reserve.
        self.inputs = inputs
        self.management_pct = Decimal(str(management_pct or 0))
        #: The first OM's lines were never imported: none was "left out".
        self.empty = empty

    def _mix(self, name: str) -> dict | None:
        for row in self.project.unit_mix or []:
            if isinstance(row, dict) and _unit_name(row.get("label") or "") == _unit_name(name):
                return row
        return None

    def _set_mix(self, name: str, **values: Any) -> None:
        if self._mix(name) is not None:
            self.project.unit_mix = [
                {**row, **values} if isinstance(row, dict) and _unit_name(row.get("label") or "") == _unit_name(name)
                else row for row in self.project.unit_mix
            ]

    def set_rent(self, deal: Line, om: Line) -> None:
        deal.ref.amount_per_unit_monthly = om.amount
        row = self._mix(deal.name) or {}
        rent_field = "in_place_rent_per_unit" if "in_place_rent_per_unit" in row or not row else "market_rent_per_unit"
        self._set_mix(deal.name, **{rent_field: float(om.amount)})

    def set_count(self, deal: Line, om: Line) -> None:
        deal.ref.unit_count = om.count
        self._set_mix(deal.name, unit_count=om.count)

    def set_amount(self, kind: str, deal: Line, om: Line) -> None:
        from app.models.deal import is_percent_of_income

        if kind == "expense":
            deal.ref.annual_amount = om.amount
            if is_percent_of_income(deal.ref):
                # The OM's own fee takes over from the standard percent.
                deal.ref.escalation_rate_pct_annual = Decimal("3")
                deal.ref.notes = om.name if om.name != deal.ref.label else None
            deal.ref.per_value = deal.ref.per_type = None
        else:
            deal.ref.amount_fixed_monthly = round(om.amount / 12, 2)
            deal.ref.amount_per_unit_monthly = deal.ref.unit_count = None

    def follow_unit_count(self, changed: bool = True) -> None:
        """The deal's unit count follows its rent roll: after a change to
        the rent roll, or when the count was never filled in."""
        if self.inputs is None or (not changed and int(self.inputs.unit_count_new or 0) > 0):
            return
        if replacement_reserve.follow_rent_roll(self.inputs, replacement_reserve.rent_roll_units(self.project)):
            self.session.add(self.inputs)

    def set_reserve(self, total: Decimal) -> None:
        """The OM's yearly reserve, as dollars a unit over the rent roll's
        units (the unit count is made to match, or units x figure is off)."""
        self.follow_unit_count()
        figure = replacement_reserve.per_unit(total, replacement_reserve.unit_count(self.project, self.inputs))
        if figure is not None and replacement_reserve.raise_to(self.inputs, figure):
            self.session.add(self.inputs)

    async def settle_management(self) -> None:
        """An empty deal's first expenses: its own fee, or the standard percent."""
        from app.services.management_fee import settle

        await settle(self.session, self.project.id, self.management_pct)

    async def remove(self, kind: str, deal: Line) -> None:
        from sqlalchemy import delete

        from app.models.cashflow import CashFlowLineItem

        if kind != "expense":
            # The last calculation's lines point at it; the next one rewrites them.
            await self.session.execute(
                delete(CashFlowLineItem).where(CashFlowLineItem.income_stream_id == deal.ref.id)
            )
        if kind == "unit" and self.project.unit_mix:
            self.project.unit_mix = [
                row for row in self.project.unit_mix
                if not (isinstance(row, dict) and _unit_name(row.get("label") or "") == _unit_name(deal.name))
            ]
        await self.session.delete(deal.ref)

    def add(self, kind: str, om: Line) -> None:
        from app.models.deal import IncomeStream, IncomeStreamType, OperatingExpenseLine

        if kind == "expense":
            self.session.add(OperatingExpenseLine(
                project_id=self.project.id, label=om.kind, annual_amount=om.amount,
                escalation_rate_pct_annual=Decimal("3"), active_in_phases=list(self.phases),
                notes=om.name if om.name != om.kind else None,
            ))
            return
        common = {"project_id": self.project.id, "escalation_rate_pct_annual": Decimal("3"),
                  "active_in_phases": list(self.phases)}
        if kind == "unit":
            self.session.add(IncomeStream(
                label=f"{om.name} Rent", stream_type=IncomeStreamType.residential_rent, unit_count=om.count,
                amount_per_unit_monthly=om.amount, stabilized_occupancy_pct=self.occupancy, **common,
            ))
            self.project.unit_mix = [*(self.project.unit_mix or []), {
                "id": str(uuid.uuid4()), "label": om.name, "unit_count": om.count, "avg_sqft": om.sqft,
                "beds": None, "baths": None, "unit_strategy": "base_escalation", "notes": None,
                "in_place_rent_per_unit": float(om.amount),
            }]
            return
        from app.services.om_rent import is_rent_gap

        try:
            stype = IncomeStreamType(om.kind)
        except ValueError:
            stype = IncomeStreamType.other
        # Other income stays whole; the rent-difference line is rent and
        # takes the rent's vacancy (Steph 12-26).
        occupancy = self.occupancy if is_rent_gap(label=om.name) else Decimal("100")
        self.session.add(IncomeStream(
            label=om.name, stream_type=stype, amount_fixed_monthly=round(om.amount / 12, 2),
            stabilized_occupancy_pct=occupancy, **common,
        ))


def _compare_units(out: Comparison, book: _Book, deal: list[Line],
                   reading: Sequence[Any], before: Sequence[Any]) -> None:
    new = om_lines(reading, "unit")
    past = om_lines(before, "unit", found_only=False)
    pairs = pair(deal, new, _UNIT_KEYS) if new else [(d, None) for d in deal]
    kept_alone = any(o is None and _hand_line(d, past, _UNIT_KEYS, unit=True) for d, o in pairs) if new else False
    for d, o in pairs:
        total: dict[str, Any] = {
            "section": "rents",
            "deal": [d.count, float(d.amount)] if d else None,
            "om": [o.count, float(o.amount)] if o else None,
        }
        if d and o:
            said = _like(d, past, _UNIT_KEYS)
            for part, label, same, now, then, vals, act in (
                ("rent", "rent a month", _near(d.amount, o.amount), _money(d.amount), _money(o.amount),
                 [p.amount for p in said], book.set_rent),
                ("count", "units", d.count == o.count or not o.count, str(d.count), str(o.count),
                 [p.count for p in said], book.set_count),
            ):
                if same:
                    out.same += 1
                    continue
                by_hand = not any(_near(d.amount if part == "rent" else d.count, v) for v in vals)
                key = f"unit:{d.ref.id}:{part}"
                total[part] = key
                out.changes.append(Change(
                    key, "rents", f"{o.name}: {label}", now, then, ticked=not by_hand, by_hand=by_hand,
                    note=_first_said(by_hand, vals, _money if part == "rent" else str),
                    apply=lambda act=act, d=d, o=o: act(d, o),
                ))
        elif d and new:
            by_hand = _hand_line(d, past, _UNIT_KEYS, unit=True)
            total["line"] = f"unit:{d.ref.id}:gone"
            out.changes.append(Change(
                total["line"], "rents", re.sub(r"\s+Rent$", "", d.name), f"{d.count} at {_money(d.amount)}",
                "not in it: take it out", ticked=not by_hand, by_hand=by_hand,
                apply=lambda d=d: book.remove("unit", d),
            ))
        elif o:
            left_out = not book.empty and bool(_like(o, past, _UNIT_KEYS[:1]))
            total["line"] = f"unit:new:{_plain(o.name)}:{new.index(o)}"
            out.changes.append(Change(
                total["line"], "rents", o.name, "", f"{o.count} at {_money(o.amount)}",
                ticked=not left_out and not kept_alone, by_hand=left_out,
                apply=lambda o=o: book.add("unit", o),
            ))
        out.totals.append(total)


def _percent(d: Line) -> Decimal | None:
    """The percent of a deal line charged on income; None for a dollar line."""
    from app.models.deal import is_percent_of_income

    return Decimal(str(d.ref.per_value or 0)) if is_percent_of_income(d.ref) else None


def _offer_standard_management(out: Comparison, book: _Book, new: Sequence[Line]) -> None:
    """The deal's first expenses carry no management fee: add the standard one."""
    from app.services.management_fee import is_management

    if any(is_management(line.kind) or is_management(line.name) for line in new):
        out.after.append(book.settle_management)  # and drop the old hidden percent
        return
    if not book.management_pct:
        return
    rent = sum((Decimal(str(t["om"][0])) * Decimal(str(t["om"][1])) * 12
                for t in out.totals if t["section"] == "rents" and t["om"]), Decimal(0))
    other = sum((Decimal(str(t["om"][1])) for t in out.totals if t["section"] == "income" and t["om"]), Decimal(0))
    amount = (rent * Decimal(str(book.occupancy)) / 100 + other) * book.management_pct / 100
    key = "expense:management"
    out.changes.append(Change(
        key, "expenses", "Property Management", "", _money(amount), ticked=True,
        note=f"the OM has no fee: {book.management_pct.normalize():f}% of income, your standard",
        apply=book.settle_management,
    ))
    out.totals.append({"section": "expenses", "deal": None, "om": [1, float(amount)], "line": key})


def _hand_line(d: Line, past: Sequence[Line], keys: Sequence[Callable[[Any], Any]], *, unit: bool = False) -> bool:
    """True when no earlier OM had this whole line as the deal has it."""
    return not any(
        _near(d.amount, p.amount, "0.5" if unit else "1") and (not unit or d.count == p.count)
        for p in _like(d, past, keys)
    )


def _compare_amounts(out: Comparison, book: _Book, kind: str, deal: list[Line],
                     reading: Sequence[Any], before: Sequence[Any]) -> None:
    """Other income and expense lines: one yearly figure each."""
    section = "expenses" if kind == "expense" else "income"
    new = om_lines(reading, kind)
    past = om_lines(before, kind, found_only=False)
    # A reserve line is not an expense: it speaks for the deal's per-unit
    # replacement reserve (FOLLOWUPS 290), so it is never paired with a line.
    reserve = _reserve_lines(book, new) if kind == "expense" else []
    if reserve:
        new = [o for o in new if o not in reserve]
    # A statement with expenses and no other income says there is none; a
    # price flyer with neither says nothing.
    speaks = bool(new or reserve) or (kind == "income" and bool(om_lines(reading, "expense")) and bool(past))
    pairs = pair(deal, new, _OTHER_KEYS) if speaks else [(d, None) for d in deal]
    if kind == "expense" and new and not deal:
        _offer_standard_management(out, book, new)
    for d, o in pairs:
        total: dict[str, Any] = {
            "section": section,
            "deal": [1, float(d.amount)] if d else None, "om": [1, float(o.amount)] if o else None,
        }
        if d and o and _near(d.amount, o.amount, "1"):
            out.same += 1
        elif d and o:
            by_hand = _hand_line(d, past, _OTHER_KEYS)
            if _percent(d) is not None:
                # The standard percent only stood in for a fee the OM now gives.
                by_hand = bool(book.management_pct) and _percent(d) != book.management_pct
            said = [p.amount for p in _like(d, past, _OTHER_KEYS)]
            total["rent"] = f"{kind}:{d.ref.id}"
            out.changes.append(Change(
                total["rent"], section, o.name, _money(d.amount), _money(o.amount), ticked=not by_hand,
                by_hand=by_hand, note=_first_said(by_hand, said, _money),
                apply=lambda d=d, o=o: book.set_amount(kind, d, o),
            ))
        elif d and speaks and _percent(d) is None:
            by_hand = _hand_line(d, past, _OTHER_KEYS)
            total["line"] = f"{kind}:{d.ref.id}:gone"
            gone = "not in it: take it out"
            if reserve and replacement_reserve.is_reserve(d.kind):
                gone = "counted in the replacement reserve: take it out"
            out.changes.append(Change(
                total["line"], section, d.name, _money(d.amount), gone,
                ticked=not by_hand, by_hand=by_hand, apply=lambda d=d: book.remove(kind, d),
            ))
        elif o:
            left_out = not book.empty and bool(_like(o, past, _OTHER_KEYS[:1]))
            total["line"] = f"{kind}:new:{_plain(o.name)}:{new.index(o)}"
            out.changes.append(Change(
                total["line"], section, o.name, "", _money(o.amount), ticked=not left_out, by_hand=left_out,
                apply=lambda o=o: book.add(kind, o),
            ))
        out.totals.append(total)
    if reserve:
        yearly = sum((o.amount for o in reserve), Decimal(0))
        figure = replacement_reserve.per_unit(yearly, replacement_reserve.unit_count(book.project, book.inputs))
        now = replacement_reserve.current(book.inputs)
        if figure is not None and figure > now:
            out.changes.append(Change(
                "reserve:per_unit", section, "Replacement reserve, per unit a year", _money(now), _money(figure),
                ticked=True, note="from the OM's reserve line; not an operating expense",
                apply=lambda: book.set_reserve(yearly),
            ))
        else:
            out.same += 1


def _reserve_lines(book: _Book, new: Sequence[Line]) -> list[Line]:
    """The OM's reserve lines, when the deal can hold them as a per-unit figure."""
    if book.inputs is None or replacement_reserve.unit_count(book.project, book.inputs) <= 0:
        return []
    return [o for o in new if replacement_reserve.is_reserve(o.kind)]


async def apply(comparison: Comparison, ticked: set[str]) -> list[Change]:
    """Write the ticked changes onto the deal; returns them. Caller commits."""
    import inspect

    taken = [c for c in comparison.changes if c.key in ticked and c.apply is not None]
    for c in taken:
        result = c.apply()
        if inspect.isawaitable(result):
            await result
    if any(c.section == "expenses" for c in taken):
        for step in comparison.after:
            await step()
    if taken:
        rents = any(c.section == "rents" for c in taken)
        for step in comparison.after_rents:
            step(rents)
    return taken


def history_line(job: Any, taken: Sequence[Change], today: datetime) -> str:
    """What the merge did, for the deal's notes."""
    from app.services.om_batch import sent_on

    head = f"OM sent {sent_on(job)} merged {today:%b} {today.day}, {today.year}"
    if not taken:
        return f"{head}: nothing changed."
    return f"{head}: " + "; ".join(f"{c.label} {c.deal or 'blank'} -> {c.om}" for c in taken) + "."
