"""OM reader: Claude reads a forwarded OM PDF and cites where each number is.

FOLLOWUPS 258. Steph forwards a broker email with an OM attached; this reads
the PDF(s) and the email text together and returns each deal field as

    value as printed + the quoted passage + the page it is on

then checks every one against the PDF itself: the value must be printed on the
cited page (found with PDFium, which also gives the box drawn on the review
page). A number whose source cannot be found on the page (printed inside an
image, say) was at first left blank; since 2026-12-14 (Steph: "if Claude read
it, write it in") every value read is filled in, and the review page marks the
ones it could not box. The arithmetic checks (``om_checks``) still test them.

Why a line-per-field prompt and not structured outputs: citations cannot be
combined with structured outputs (HTTP 400), so the documented way to get
cited fields is to ask for one line per field and parse it in code.

The reader is a plain function of (documents in) -> (fields out); a home
reader can replace ``read_om`` later without touching the review page.
"""

from __future__ import annotations

import base64
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.om_pages import Box, locate, read_page, squash

logger = logging.getLogger(__name__)

# --- what is read ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FieldSpec:
    key: str
    label: str
    #: money | int | pct | area | lot | year | text | pages
    kind: str
    hint: str


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("property_name", "Property name", "text", "the property's marketing name"),
    FieldSpec("address", "Address", "text", "street address, city, state, ZIP of the property"),
    FieldSpec("asking_price", "Asking price", "money", "list / asking / offering price"),
    FieldSpec("unit_count", "Units", "int", "number of residential units (or suites)"),
    FieldSpec("property_type", "Property type", "text", "e.g. multifamily, mixed-use, retail, land"),
    FieldSpec("building_sf", "Building SF", "area", "gross or rentable building square feet"),
    FieldSpec("lot_size", "Lot size", "lot", "lot / land area, in SF or acres as printed"),
    FieldSpec("year_built", "Year built", "year", "year built"),
    FieldSpec("noi", "NOI (in place)", "money", "current / in-place annual net operating income, not pro forma"),
    FieldSpec("cap_rate", "Cap rate", "pct", "current / in-place cap rate at the asking price"),
    FieldSpec("occupancy", "Occupancy", "pct", "current physical occupancy"),
    FieldSpec("gross_rent", "Gross scheduled rent", "money", "current annual gross scheduled / potential rent"),
    FieldSpec("other_income", "Other income", "money",
              "current annual other income (laundry, parking, fees, utility bill-backs), the total as printed"),
    FieldSpec("vacancy_loss", "Vacancy / credit loss", "money",
              "current annual vacancy and credit loss as printed (an amount, or a percent if only that is printed)"),
    FieldSpec("loss_to_lease", "Loss to lease / concessions", "money",
              "current annual loss to lease, concessions or any other amount the operating statement takes off "
              "the rent besides vacancy and credit loss, as printed (an amount)"),
    FieldSpec("effective_gross_income", "Effective gross income", "money",
              "current annual effective gross income (EGI): income after vacancy, before expenses"),
    FieldSpec("operating_expenses", "Operating expenses", "money", "current annual total operating expenses"),
    FieldSpec("assessor_tax", "Property tax (assessor)", "money",
              "the annual property tax from the assessor's or tax statement's page, if the OM prints one"),
    FieldSpec("replacement_reserve", "Replacement reserve (per year)", "money",
              "the yearly replacement / capital reserve the current operating statement shows, as a dollar "
              "total for the property, whether it sits among the expenses or below NOI (when it is an "
              "expense line, copy that line too)"),
    FieldSpec("replacement_reserve_per_unit", "Replacement reserve per unit", "money",
              "the yearly replacement reserve as a per-unit figure, when the OM prints one (e.g. $250 per unit)"),
    FieldSpec("reserve_balance", "Reserve balance sold with the property", "money",
              "the balance of a replacement reserve or escrow account the OM says passes to the buyer with the sale"),
    FieldSpec("zoning", "Zoning", "text", "zoning designation"),
    FieldSpec("apn", "APN / tax lot", "text", "assessor parcel number(s) / tax lot ID"),
    FieldSpec("broker_name", "Broker", "text", "the first listing broker's name"),
    FieldSpec("broker_email", "Broker email", "text", "the first listing broker's email address"),
    FieldSpec("broker_phone", "Broker phone", "text", "the first listing broker's phone number"),
    FieldSpec("broker2_name", "Broker 2", "text", "a second broker or agent named as a contact (co-listing, another firm)"),
    FieldSpec("broker2_email", "Broker 2 email", "text", "the second broker's email address"),
    FieldSpec("broker2_phone", "Broker 2 phone", "text", "the second broker's phone number"),
    FieldSpec("broker3_name", "Broker 3", "text", "a third broker or agent named as a contact"),
    FieldSpec("broker3_email", "Broker 3 email", "text", "the third broker's email address"),
    FieldSpec("broker3_phone", "Broker 3 phone", "text", "the third broker's phone number"),
    FieldSpec("rent_roll_pages", "Rent roll pages", "pages",
              "the rent roll table: value = its heading as printed, then (pages X-Y) for the pages it spans"),
    FieldSpec("operating_statement_pages", "Operating statement pages", "pages",
              "the income/expense (operating) statement: value = its heading as printed, then (pages X-Y)"),
)
FIELD_BY_KEY = {f.key: f for f in FIELDS}

#: Broker slots on the review page: (slot number, name key, email key, phone key).
BROKER_SLOTS: tuple[tuple[int, str, str, str], ...] = (
    (1, "broker_name", "broker_email", "broker_phone"),
    (2, "broker2_name", "broker2_email", "broker2_phone"),
    (3, "broker3_name", "broker3_email", "broker3_phone"),
)
BROKER_KEYS = frozenset(k for _n, *keys in BROKER_SLOTS for k in keys)

#: The expense categories the deal uses (STANDARD_OPEX_CATEGORIES in
#: app.models.deal, copied so this module stays free of the ORM; a test keeps
#: the two in step).
OPEX_CATEGORIES: tuple[str, ...] = (
    "Accounting", "Administrative", "Bank/Software Fees", "CapEx Reserve",
    "Cleaning & Janitorial", "Insurance", "Jurisdiction Fees",
    "Landscaping & Snow Removal", "Legal", "Marketing & Leasing", "Other",
    "Payroll", "Pest Control", "Property Management", "Real Estate Taxes",
    "Repairs & Maintenance", "Resident Services", "Security",
    "Source Compliance", "Telephone / Internet", "Unit Turnover",
    "Utilities — All", "Utilities — Electric", "Utilities — Gas",
    "Utilities — Trash", "Utilities — Water/Sewer",
)

#: Line items (FOLLOWUPS 264): the unit mix and every current expense line,
#: each cited, so the deal's income and expense lines come from checked
#: numbers instead of a second reading by the local model.
LINE_ITEM_INSTRUCTIONS = (
    "Then copy the rent roll and the operating statement line by line, each "
    "line cited like the fields:\n"
    "- unit | unit type ; number of units ; average SF ; monthly rent ; market rent\n"
    "  One line per unit type, with the current (in-place) rent as printed. "
    "Copy a unit-mix summary if the OM has one. If it lists units one by one, "
    "write one line per unit type and rent, with the number of such units -- "
    "always, however long the rent roll is, even when the unit-mix summary "
    "prints no rents. "
    "Leave a part empty when the OM does not print it (e.g. "
    "`unit | 2BR/1BA ; 20 ; ; $1,550`). A unit the rent roll lists with no "
    "current rent (vacant, a model, the manager's, printed as $0 or left "
    "blank) goes on a line of its own "
    "with the rent part empty and its market rent, if printed, as the fifth "
    "part (e.g. `unit | 2/1.5 ; 1 ; 931 ; ; $1,499`); never leave such a unit out. "
    "When the current rent is printed only as a range, copy the range as the rent "
    "and the line's own current monthly total, if printed, as a sixth part (e.g. "
    "`unit | Studio ; 3 ; 400 ; $995 - $1,195 ; $1,195 ; $3,285`).\n"
    "- income | income as printed ; annual amount as printed\n"
    "  One line per income line of the current operating statement other than "
    "the rent itself: RUBS or utility reimbursements, laundry, parking, pet, "
    "storage, fees, other income -- as separate as the OM prints them. Leave out "
    "rent, gross potential rent or income, vacancy, concessions and totals.\n"
    "- expense | expense as printed ; annual amount as printed ; category\n"
    "  One line per expense line of the current (in-place, not pro forma) "
    "operating statement, as separate as the OM prints them. Leave out totals, "
    "NOI, vacancy and income lines. category is the closest of: "
    + ", ".join(OPEX_CATEGORIES) + "."
)

#: Every set of numbers the OM prints (FOLLOWUPS 268 slice 3): T-12 actuals,
#: annualized current / in-place, the broker's pro forma. The fields and lines
#: above are the current / in-place set, model 1, read as before; each other
#: set is a model of its own, its numbers on lines prefixed ``m<n>.``.
#: These are the fields a model carries; the rest (price, units, address,
#: the rent roll...) are shared.
MODEL_FIELDS: tuple[str, ...] = (
    "gross_rent", "other_income", "vacancy_loss", "loss_to_lease", "effective_gross_income",
    "operating_expenses", "noi", "cap_rate", "replacement_reserve",
)
#: The most sets read from one OM (the current one included).
MAX_MODELS = 4
#: A stored field path or line path that belongs to model n >= 2.
MODEL_PATH = re.compile(r"^m([2-9])\.(.+)$")

MODEL_INSTRUCTIONS = (
    "\n\nMany OMs print more than one set of numbers: the trailing 12 months' "
    "actuals (T-12, historical), the current or annualized in-place figures, and "
    "the broker's pro forma (budget, projected, stabilized). The fields and lines "
    "above are the current / in-place set, as the rules above say. Then:\n"
    "- `model | 1 ; heading as printed ; kind` for that set: the heading of its "
    "column or table as printed (e.g. `Current`, `Annualized`, `T-12 Actual`) and "
    "its kind, one of: actual (trailing or historical actuals), current (current, "
    "annualized or in-place figures), pro forma (pro forma, budget, projected, "
    "stabilized).\n"
    "- For each OTHER set the OM prints, at most three more, numbered 2, 3, 4: "
    "`model | 2 ; heading as printed ; kind`, then that set's own figures, each on "
    "a line that starts with its number and is cited the same way: "
    + ", ".join(f"`m2.{k}`" for k in MODEL_FIELDS)
    + ", and its lines `m2.income | ...` and `m2.expense | ...` in the form above. "
    "Write only what that set prints; never copy a figure from another set into it. "
    "A projection over several years is one set: its first full year. The rent roll "
    "is shared: do not copy it again. Leave out a per-unit, per-SF or percent column, "
    "and a set that only repeats another's figures.\n"
    "- When there are two or more sets, one line `recommend | m<n> ; reason in one "
    "short sentence`: the set to build the deal on. Lean to what the property earns "
    "today: the trailing 12 months' actuals when the OM prints them complete (a full "
    "year, every expense line), else the current / in-place set; the broker's "
    "projection only when it is all there is."
)


SYSTEM = (
    "You read commercial real estate offering memorandums (OMs) and the broker "
    "emails they arrive with, for an underwriting team that checks every number "
    "against the page it came from."
)


def instructions() -> str:
    lines = "\n".join(f"- {f.key}: {f.hint}" for f in FIELDS)
    return (
        "Read the documents above and write one line per field below that they "
        "state, in exactly this form:\n\n"
        "key | value exactly as printed\n\n"
        "Rules:\n"
        "- Cite the passage each value comes from. Put only the value after the "
        "bar: do not repeat its label or a quote of the passage after it.\n"
        "- Copy the value exactly as printed (keep $, commas, %, units). Do not "
        "round, convert, compute or estimate. Skip any field the documents do not "
        "state outright.\n"
        "- Where a figure appears as both current/in-place and pro forma, give the "
        "current/in-place one. When the only operating statement is a pro forma, "
        "read it anyway -- its income, expense, NOI and expense lines -- and add one "
        "note saying the statement is a pro forma.\n"
        "- Property taxes: copy the statement's tax line as printed, and give the "
        "assessor's or tax statement's figure as assessor_tax. Never write a note "
        "about the two differing (that is checked in code).\n"
        "- Where the summary or marketing pages and the operating statement or rent "
        "roll give different figures for the same thing, give the statement's (or "
        "rent roll's) figure and add a note naming both.\n"
        "- A current occupancy (e.g. '100% occupied today') and the occupancy or "
        "vacancy the financials underwrite (e.g. 95% occupancy, 5% vacancy) are "
        "different things, not a conflict: never write a note about the two.\n"
        "- Building SF and the rent roll's unit SF differ by design (gross vs "
        "rentable): write a note about it only when they are more than 20% apart.\n"
        "- Never write a note about: comparable properties (sale or rent comps); "
        "a year built given as a construction span (e.g. 2023/2024) that ends in "
        "the year printed elsewhere; where the ZIP code or a part of the address "
        "appears; income lines having no printed total; anything you only read "
        "from an image (say nothing about that -- it is shown anyway).\n"
        "- Brokers: give every broker or agent the OM names as a contact for the "
        "sale (cover, contact page, footer), co-listing agents from another firm "
        "included: the first as broker_*, then broker2_*, broker3_*. The email "
        "was forwarded by the underwriting "
        "team; whoever sent or forwarded it is not necessarily the listing broker, "
        "so never comment on that.\n"
        "- One line per field, keys spelled exactly as listed, nothing else on "
        "the line. After the fields you may add lines starting `note |` for "
        "anything the underwriter should check (conflicting figures, scanned "
        "pages you could not cite). Cite the passages a note refers to. Do not "
        "write a note that only repeats a field above.\n\n"
        f"Fields:\n{lines}\n\n"
        + LINE_ITEM_INSTRUCTIONS
        + MODEL_INSTRUCTIONS
    )


# --- what comes back ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Source:
    """One cited passage: which document, which page(s), the quoted text."""

    doc: int
    quote: str
    start_page: int | None = None  # PDFs only, 1-based
    end_page: int | None = None  # PDFs only, exclusive


@dataclass
class OmField:
    key: str
    printed: str
    sources: list[Source] = field(default_factory=list)
    #: boxed (on the PDF page) | email (quoted from the email text) |
    #: quoted (cited, but the value is not printed on the cited page) |
    #: unsourced (no citation that holds the value)
    state: str = "unsourced"
    doc: int | None = None
    page: int | None = None
    quote: str = ""
    boxes: list[Box] = field(default_factory=list)
    normalized: str | None = None
    #: The staged file (Redis task id) the source page belongs to.
    task_id: str | None = None

    @property
    def prefill(self) -> bool:
        """Every value Claude read goes into the deal (Steph 12-14).

        Steph: "if Claude read it, write it in." Numbers printed only inside
        an image (or worded differently from the cited passage) cannot be
        boxed on the page; they are filled in all the same, marked on the
        review page, and the arithmetic checks still test them.
        """
        return self.normalized is not None


@dataclass
class OmNote:
    """A note the reader left, with the passages it cites.

    ``cites`` pairs each cited span of the note's text with its source;
    ``pins`` (set by :func:`verify_notes`) are where those passages sit, so
    the review page can show each one: ``{"task_id", "page", "boxes",
    "quote"}`` for a PDF page, ``{"email": True, "quote"}`` for the email.
    """

    text: str
    cites: list[tuple[str, Source]] = field(default_factory=list)
    pins: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"text": self.text, "pins": self.pins}


@dataclass
class OmLine:
    """One unit-mix, expense or other-income line, with where it sits.

    ``parts`` are the line's pieces as printed: unit type, units, SF, rent,
    market rent for a ``unit`` line; label, annual amount, category for an
    ``expense`` line; label, annual amount for an ``income`` line (RUBS,
    laundry, parking...). Checked like a field: the amount must be on the
    cited page. FOLLOWUPS 264 / 268.

    ``rent_set`` and ``basis`` are set by ``om_rent.settle_rents`` when the
    deal's rent is not the printed one: the rent roll's rents carry RUBS and
    other income (scaled to the statement's rent), or the unit has no current
    rent (given the statement's remainder, its market rent, or its type's
    average). ``basis`` says which, in plain words.
    """

    kind: str  # unit | expense | income
    parts: list[str]
    sources: list[Source] = field(default_factory=list)
    state: str = "unsourced"
    doc: int | None = None
    page: int | None = None
    quote: str = ""
    boxes: list[Box] = field(default_factory=list)
    task_id: str | None = None
    rent_set: float | None = None
    basis: str = ""
    #: An expense amount the deal takes instead of the printed one (the
    #: assessor's tax, ``om_rent.settle_taxes``), with ``basis`` saying so.
    amount_set: float | None = None
    #: A line the OM does not print but the deal makes from it (``om_rent.RENT_GAP``:
    #: the statement's rent less the rent roll's, Steph 12-23). Not other income
    #: the statement prints, so never counted as such; its amount may be negative.
    made: str = ""

    def _part(self, i: int) -> str:
        return self.parts[i].strip() if len(self.parts) > i else ""

    @property
    def amount_printed(self) -> str:
        """The printed figure that must be on the page.

        The rent or the amount; for a unit with no current rent, its market
        rent, else its unit type (the unit is still found on the rent roll).
        """
        if self.kind != "unit":
            return self._part(1)
        return self._part(3) or self._part(4) or self._part(0)

    @property
    def printed_rent(self) -> Decimal | None:
        """The unit's current rent; None when blank or printed as $0.

        A $0 is a unit with no current rent like any other (a vacant unit, the
        manager's): Steph 12-14 and 12-16, filled by ``om_rent.settle_rents``.
        A rent printed as a range is the line's monthly total shared over its
        units when that is printed, else the middle of the range
        (``om_rent.settle_rents`` then fits the lines to the statement's rent).
        """
        if self.kind != "unit":
            return None
        if self.rent_range:
            total = self.range_total
            if total is not None:
                return (total / _number(self._part(1))).quantize(Decimal("0.01"))
            low, high = self.rent_range
            return (low + high) / 2
        return _money(self._part(3)) or None

    @property
    def rent_range(self) -> tuple[Decimal, Decimal] | None:
        """(low, high) when the current rent is printed as a range."""
        ends = [abs(Decimal(n.replace(",", ""))) for n in _NUM.findall(self._part(3))]
        if self.kind != "unit" or len(ends) != 2 or not 0 < ends[0] < ends[1]:
            return None
        return ends[0], ends[1]

    @property
    def range_total(self) -> Decimal | None:
        """A range line's printed monthly total, when it fits the range."""
        count, total = _number(self._part(1)), _money(self._part(5))
        rng = self.rent_range
        if not rng or not count or not total or not rng[0] <= total / count <= rng[1]:
            return None
        return total

    @property
    def market_rent(self) -> Decimal | None:
        return (_money(self._part(4)) or None) if self.kind == "unit" else None

    @property
    def prefill(self) -> bool:
        v = self.values()
        return v is not None and not (self.kind == "unit" and v["rent"] is None)

    def values(self) -> dict[str, Any] | None:
        """The line as the deal stores it, or None when it cannot be read.

        A unit with no rent printed or worked out keeps ``rent`` None (it is
        shown, not ticked).
        """
        p = [*self.parts, "", "", "", "", ""]
        if self.kind == "unit":
            name = p[0].strip()
            if not name:
                return None
            printed = self.printed_rent
            rent = self.rent_set if self.rent_set is not None else (
                float(printed) if printed is not None else None)
            count = _number(p[1])
            sqft = _number(p[2])
            out: dict[str, Any] = {
                "name": name[:120], "count": int(count) if count is not None else 0,
                "sqft": float(sqft) if sqft is not None else 0.0, "rent": rent}
            if self.basis:
                out["basis"] = self.basis
                out["printed_rent"] = float(printed) if printed is not None else None
            market = self.market_rent
            if market is not None:
                out["market"] = float(market)
            return out
        label, amount = p[0].strip(), _money(p[1])
        if not label or amount is None:
            return None
        if self.kind == "income":
            if self.made:
                return {"label": label[:120], "amount": float(amount), "type": "other",
                        "basis": self.basis, "made": self.made}
            return {"label": label[:120], "amount": float(abs(amount)),
                    "type": income_type(label)}
        out = {"label": label[:120], "amount": float(abs(amount)), "category": _category(p[2])}
        if self.amount_set is not None:
            out["printed_amount"] = out["amount"]
            out["amount"] = self.amount_set
            out["basis"] = self.basis
        return out


def income_type(label: str) -> str:
    """The deal's income stream type for an other-income line, by its words."""
    low = label.lower()
    if "parking" in low or "garage" in low or "carport" in low:
        return "parking"
    if "laundry" in low:
        return "laundry"
    return "other"


def _category(text: str) -> str:
    want = re.sub(r"[^a-z]", "", text.lower())
    for cat in OPEX_CATEGORIES:
        if re.sub(r"[^a-z]", "", cat.lower()) == want:
            return cat
    return "Other"


@dataclass
class OmReading:
    fields: list[OmField]
    notes: list[OmNote]
    usage: dict[str, int]
    model: str
    raw_text: str
    lines: list[OmLine] = field(default_factory=list)
    #: om_checks.CheckReport: the arithmetic ties (FOLLOWUPS 267).
    checks: Any = None
    #: Every set of numbers the OM prints (268 slice 3), model 1 first; empty
    #: when the OM prints one set. Model 1's numbers are ``fields``/``lines``.
    models: list[OmModel] = field(default_factory=list)
    #: The model Claude recommends building the deal on, and why.
    recommended: int = 1
    reason: str = ""

    def models_dict(self) -> dict[str, Any] | None:
        """What ``inbound_emails.om_models`` stores; None for a one-set OM."""
        if len(self.models) < 2:
            return None
        out = []
        for m in self.models:
            view_fields = self.fields if m.n == 1 else model_fields(self.fields, m)
            view_lines = self.lines if m.n == 1 else [*m.units, *m.lines]
            checks = self.checks if m.n == 1 else m.checks
            out.append({
                "n": m.n, "name": m.name, "kind": m.kind,
                "totals": model_totals(view_fields, view_lines),
                "checks": checks.as_dict() if checks is not None else None,
                "notes": list(m.notes),
            })
        ns = {m.n for m in self.models}
        return {"recommended": self.recommended if self.recommended in ns else 1,
                "reason": self.reason, "picked": None, "models": out}


@dataclass
class OmModel:
    """One set of numbers the OM prints (268 slice 3).

    Model 1 is the current / in-place set, read as always: its numbers are the
    reading's own fields and lines, and only its name and kind live here. A
    model n >= 2 carries its own deal-shaping fields (``MODEL_FIELDS``) and
    income / expense lines; ``units`` are its copy of the shared rent roll,
    with rents fitted to its own statement's rent.
    """

    n: int
    name: str = ""
    #: actual | current | pro forma
    kind: str = "current"
    fields: list[OmField] = field(default_factory=list)
    lines: list[OmLine] = field(default_factory=list)
    units: list[OmLine] = field(default_factory=list)
    checks: Any = None
    notes: list[str] = field(default_factory=list)

    @property
    def prefix(self) -> str:
        return "" if self.n == 1 else f"m{self.n}."


def model_kind(text: str) -> str:
    """actual | current | pro forma, from the kind Claude wrote (or a heading)."""
    low = text.lower()
    if re.search(r"pro\s*-?\s*forma|budget|project|stabili|forecast|underwrit", low):
        return "pro forma"
    if re.search(r"actual|t\s*-?\s*12|trailing|histor", low):
        return "actual"
    return "current"


def model_fields(shared: Sequence[OmField], model: OmModel) -> list[OmField]:
    """The fields a model n >= 2 is judged and built on: the shared ones (price,
    units...) with its own deal-shaping fields in place of model 1's. A field
    the model does not print stays out: never borrowed from another set."""
    return [f for f in shared if f.key not in MODEL_FIELDS] + list(model.fields)


def model_totals(fields: Sequence[OmField], lines: Sequence[OmLine]) -> dict[str, Any]:
    """The key totals shown side by side on the review page, as numbers."""
    from app.services.om_checks import field_values  # noqa: PLC0415
    from app.services.om_rent import other_income_total  # noqa: PLC0415

    v = field_values(fields)
    other = v.get("other_income")
    if other is None:
        other = other_income_total(fields, lines)
    out: dict[str, Any] = {}
    for key, value in (("gross_rent", v.get("gross_rent")), ("other_income", other),
                       ("vacancy_loss", v.get("vacancy_loss")),
                       ("effective_gross_income", v.get("effective_gross_income")),
                       ("operating_expenses", v.get("operating_expenses")),
                       ("noi", v.get("noi")), ("cap_rate", v.get("cap_rate"))):
        out[key] = float(value) if value is not None else None
    if "vacancy_pct" in v:
        out["vacancy_pct"] = float(v["vacancy_pct"])
    return out


@dataclass(frozen=True, slots=True)
class OmDocument:
    """One document sent to the reader: a PDF (bytes) or the email text."""

    title: str
    pdf: bytes | None = None
    text: str | None = None
    task_id: str | None = None


_LINE = re.compile(r"^\s*[-*]?\s*`?((?:m\d\.)?[a-z0-9_]+)`?\s*\|\s*(.+?)\s*$")
_PREFIXED = re.compile(r"^m(\d)\.(.+)$")


def _line_value(key: str, whole: str, segs: list[tuple[str, bool]]) -> str:
    """The value on one line, without a supporting quote Claude may add.

    Claude sometimes writes the value and then a cited quote that repeats it
    with its label (`apn | R337354` + cited `Parcel ID: R337354`). The value
    is the first piece after the bar, cited or not; a pages field keeps its
    `(pages X-Y)` part wherever it sits.
    """
    pieces = [t.strip() for t, _cited in segs if t.strip()]
    if not pieces:
        return whole
    value = pieces[0]
    if FIELD_BY_KEY[key].kind == "pages" and not _PAGES.search(value):
        m = _PAGES.search(whole)
        if m:
            value = f"{value} {m.group(0).strip()}"
    return value


def _sources_of(cits: list[Any]) -> list[Source]:
    out: list[Source] = []
    for c in cits:
        ctype = getattr(c, "type", "")
        if ctype == "page_location":
            out.append(Source(c.document_index, c.cited_text or "",
                              c.start_page_number, c.end_page_number))
        elif ctype == "char_location":
            out.append(Source(c.document_index, c.cited_text or ""))
    return out


def parse_response(blocks: Sequence[Any]) -> tuple[list[OmField], list[OmNote], str]:
    """Fields and notes from the reply (see :func:`parse_reply`)."""
    fields, notes, _items, text = parse_reply(blocks)
    return fields, notes, text


def parse_reply(
    blocks: Sequence[Any],
) -> tuple[list[OmField], list[OmNote], list[OmLine], str]:
    """Turn the reply's text blocks into fields with the citations on each line.

    Cited spans come back as their own text blocks, so a line can be split
    across blocks; every citation on any block that overlaps a line belongs to
    that line. Model 1 only: :func:`parse_all` also returns the other sets.
    """
    parsed = parse_all(blocks)
    return parsed.fields, parsed.notes, parsed.items, parsed.text


@dataclass
class ParsedReply:
    fields: list[OmField]
    notes: list[OmNote]
    items: list[OmLine]
    text: str
    #: Models n >= 2 that carry at least one number, by number; model 1's
    #: header (name, kind) when written.
    models: dict[int, OmModel] = field(default_factory=dict)
    head: OmModel | None = None
    recommended: int | None = None
    reason: str = ""


def _model_head(whole: str) -> tuple[int, str, str] | None:
    """``1 ; Current ; current`` -> (1, "Current", "current")."""
    parts = [x.strip() for x in whole.split(";")]
    m = re.search(r"\d", parts[0])
    if not m:
        return None
    name = parts[1] if len(parts) > 1 else ""
    kind = model_kind(parts[2] if len(parts) > 2 and parts[2] else name)
    return int(m.group(0)), name[:80], kind


def parse_all(blocks: Sequence[Any]) -> ParsedReply:
    """Every line of the reply: model 1's fields, notes and lines as always,
    plus each other set's (``m<n>.`` lines), the model headers and the
    recommendation (268 slice 3)."""
    text = ""
    spans: list[tuple[int, int, list[Any]]] = []
    for block in blocks:
        if getattr(block, "type", None) != "text":
            continue
        start = len(text)
        text += block.text
        spans.append((start, len(text), list(getattr(block, "citations", None) or [])))

    fields: dict[str, OmField] = {}
    notes: list[OmNote] = []
    items: list[OmLine] = []
    models: dict[int, OmModel] = {}
    model_fields_seen: dict[int, dict[str, OmField]] = {}
    out = ParsedReply(fields=[], notes=notes, items=items, text=text)
    pos = 0
    for raw in text.split("\n"):
        line_start, line_end = pos, pos + len(raw)
        pos = line_end + 1
        m = _LINE.match(raw)
        if not m:
            continue
        key, whole = m.group(1), m.group(2).strip()
        value_start = line_start + m.start(2)
        value_end = line_start + m.end(2)
        n = 1
        pm = _PREFIXED.match(key)
        if pm:
            n, key = int(pm.group(1)), pm.group(2)
            if not 1 <= n <= MAX_MODELS:
                continue
        if key == "model" and n == 1:
            head = _model_head(whole)
            if head is not None and 1 <= head[0] <= MAX_MODELS:
                mn, name, kind = head
                if mn == 1:
                    out.head = OmModel(1, name, kind)
                else:
                    model = models.setdefault(mn, OmModel(mn))
                    model.name, model.kind = name, kind
            continue
        if key == "recommend" and n == 1:
            parts = [x.strip() for x in whole.split(";", 1)]
            d = re.search(r"\d", parts[0])
            if d:
                out.recommended = int(d.group(0))
                out.reason = (parts[1] if len(parts) > 1 else "").strip()[:300]
            continue
        if key == "note":
            if whole:
                note = OmNote(text=whole)
                for s0, s1, cits in spans:
                    lo, hi = max(s0, value_start), min(s1, value_end)
                    if lo < hi and cits:
                        for src in _sources_of(cits):
                            note.cites.append((text[lo:hi].strip(), src))
                notes.append(note)
            continue
        if key in ("unit", "expense", "income"):
            if not whole or (n > 1 and key == "unit"):  # the rent roll is shared
                continue
            item = OmLine(kind=key, parts=[x.strip() for x in whole.split(";")])
            for s0, s1, cits in spans:
                if s1 <= line_start or s0 >= line_end:
                    continue
                item.sources.extend(_sources_of(cits))
            if n == 1:
                items.append(item)
            else:
                models.setdefault(n, OmModel(n)).lines.append(item)
            continue
        if n == 1:
            target = fields
        elif key in MODEL_FIELDS:
            target = model_fields_seen.setdefault(n, {})
        else:
            continue
        if key not in FIELD_BY_KEY or key in target or not whole:
            continue
        segs: list[tuple[str, bool]] = []
        sources: list[Source] = []
        for s0, s1, cits in spans:
            lo, hi = max(s0, value_start), min(s1, value_end)
            if lo < hi:
                segs.append((text[lo:hi], bool(cits)))
            if s1 <= line_start or s0 >= line_end:
                continue
            sources.extend(_sources_of(cits))
        target[key] = OmField(key=key, printed=_line_value(key, whole, segs), sources=sources)
    for n, fs in model_fields_seen.items():
        models.setdefault(n, OmModel(n)).fields = list(fs.values())
    out.fields = list(fields.values())
    # A model with no number of its own is only a header: not a set to pick.
    out.models = {n: md for n, md in sorted(models.items()) if md.fields or md.lines}
    for md in out.models.values():
        md.name = md.name or f"Set {md.n}"
    return out


# --- checking each field against the PDF ----------------------------------

_PAGES = re.compile(r"\(?\s*pages?\s*(\d{1,4})(?:\s*[-–to]+\s*(\d{1,4}))?\s*\)?", re.I)


def _printed_part(f: OmField) -> str:
    """What should literally be on the page: a pages field's heading only."""
    if FIELD_BY_KEY[f.key].kind == "pages":
        return _PAGES.sub("", f.printed).strip(" -,;")
    return f.printed


def verify(
    fields: list[OmField],
    docs: Sequence[OmDocument],
    page_reader: Callable[[bytes, int], Any] = read_page,
) -> None:
    """Set each field's state, page, quote and boxes from its citations."""
    for f in fields:
        want = _printed_part(f)
        quoted_doc: Source | None = None
        for src in f.sources:
            if not 0 <= src.doc < len(docs):
                continue
            doc = docs[src.doc]
            if doc.pdf is None:
                if squash(want) and squash(want) in squash(src.quote):
                    f.state, f.doc, f.quote = "email", src.doc, src.quote
                    break
                continue
            first = src.start_page or 1
            last = max((src.end_page or first + 1) - 1, first)
            for n in range(first, last + 1):
                page = page_reader(doc.pdf, n)
                if page is None:
                    continue
                boxes = locate(page, want, src.quote)
                if boxes:
                    f.state, f.doc, f.page, f.quote, f.boxes = "boxed", src.doc, n, src.quote, boxes
                    break
            if f.state == "boxed":
                break
            if quoted_doc is None and squash(want) in squash(src.quote):
                quoted_doc = src
        if f.state == "unsourced" and quoted_doc is not None:
            f.state, f.doc, f.page, f.quote = "quoted", quoted_doc.doc, quoted_doc.start_page, quoted_doc.quote
        if f.doc is not None:
            f.task_id = docs[f.doc].task_id
        f.normalized = normalize(f)


def verify_notes(
    notes: list[OmNote],
    docs: Sequence[OmDocument],
    page_reader: Callable[[bytes, int], Any] = read_page,
) -> None:
    """Pin each note's cited passages to their page (boxed where found).

    One pin per page (or one for the email); a passage that cannot be found
    on its cited page still pins the page, unboxed, so Steph can look.
    """
    for note in notes:
        by_page: dict[tuple[str, int], dict[str, Any]] = {}
        email_pin: dict[str, Any] | None = None
        for seg, src in note.cites:
            if not 0 <= src.doc < len(docs):
                continue
            doc = docs[src.doc]
            if doc.pdf is None:
                if email_pin is None:
                    email_pin = {"email": True, "quote": src.quote}
                continue
            first = src.start_page or 1
            last = max((src.end_page or first + 1) - 1, first)
            found_page, found_boxes = first, []
            for n in range(first, last + 1):
                page = page_reader(doc.pdf, n)
                boxes = locate(page, seg, src.quote) if page is not None else []
                if boxes:
                    found_page, found_boxes = n, boxes
                    break
            pin = by_page.setdefault((doc.task_id or "", found_page), {
                "task_id": doc.task_id, "page": found_page, "boxes": [], "quote": src.quote,
            })
            pin["boxes"].extend(b.as_dict() for b in found_boxes)
        note.pins = sorted(by_page.values(), key=lambda p: (p["task_id"] or "", p["page"]))
        if email_pin is not None:
            note.pins.append(email_pin)


def verify_lines(
    items: list[OmLine],
    docs: Sequence[OmDocument],
    page_reader: Callable[[bytes, int], Any] = read_page,
) -> None:
    """Box each line's amount on its cited page, like :func:`verify` does."""
    for item in items:
        want = item.amount_printed
        if not want:
            continue
        for src in item.sources:
            if not 0 <= src.doc < len(docs):
                continue
            doc = docs[src.doc]
            if doc.pdf is None:
                if squash(want) and squash(want) in squash(src.quote):
                    item.state, item.doc, item.quote = "email", src.doc, src.quote
                    break
                continue
            first = src.start_page or 1
            last = max((src.end_page or first + 1) - 1, first)
            for n in range(first, last + 1):
                page = page_reader(doc.pdf, n)
                boxes = locate(page, want, src.quote) if page is not None else []
                if boxes:
                    item.state, item.doc, item.page, item.quote, item.boxes = (
                        "boxed", src.doc, n, src.quote, boxes)
                    break
            if item.state == "boxed":
                break
            if item.state == "unsourced":
                item.state, item.doc, item.page, item.quote = "quoted", src.doc, first, src.quote
        if item.doc is not None:
            item.task_id = docs[item.doc].task_id


# --- turning printed values into stored ones -------------------------------

_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def _number(text: str) -> Decimal | None:
    m = _NUM.search(text.replace("$", ""))
    if not m:
        return None
    try:
        return Decimal(m.group(0).replace(",", ""))
    except InvalidOperation:
        return None


_WORDS = {w: i for i, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split(), 1)}
_WORDS |= {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def _count_of(text: str) -> Decimal | None:
    """A count in digits or in words: "22", "six", "Twenty-Four Units"."""
    n = _number(text)
    if n is not None:
        return n
    total = 0
    for word in re.findall(r"[a-z]+", text.lower()):
        if word == "hundred":
            return None  # rare, and half-read is worse than blank
        if word in _WORDS:
            total += _WORDS[word]
        elif total:
            break
    return Decimal(total) if total else None


def _money(text: str) -> Decimal | None:
    """"$2,450,000" -> 2450000; "$2.45M" / "$2.45 million" -> 2450000."""
    m = _NUM.search(text)
    if not m:
        return None
    try:
        n = Decimal(m.group(0).replace(",", ""))
    except InvalidOperation:
        return None
    after = text[m.end():].lower()
    if re.match(r"\s*(mm\b|m\b|million)", after):
        n *= Decimal(1_000_000)
    elif re.match(r"\s*(k\b|thousand)", after):
        n *= Decimal(1_000)
    return n


def normalize(f: OmField) -> str | None:
    """The value as the deal stores it, or None when it cannot be read."""
    kind = FIELD_BY_KEY[f.key].kind
    text = f.printed
    if kind == "text":
        return text.strip() or None
    if kind == "pages":
        m = _PAGES.search(text)
        if m:
            a, b = m.group(1), m.group(2)
            return f"{a}-{b}" if b and b != a else a
        return str(f.page) if f.page else None
    if kind == "money":
        n = _money(text)
        return str(n.quantize(Decimal("1"))) if n is not None else None
    if kind == "pct":
        n = _number(text)
        return str(n) if n is not None else None
    if kind == "int":
        n = _count_of(text)
        return str(int(n)) if n is not None else None
    if kind == "year":
        m = re.search(r"\b(1[7-9]\d\d|20\d\d)\b", text)
        return m.group(1) if m else None
    if kind in ("area", "lot"):
        n = _number(text)
        if n is None:
            return None
        if kind == "lot" and re.search(r"\bac(re)?s?\b|\bac\.", text.lower()):
            n = n * Decimal(43560)
        return str(n.quantize(Decimal("1")))
    return None


# --- the call ---------------------------------------------------------------


def build_content(docs: Sequence[OmDocument]) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = []
    for doc in docs:
        if doc.pdf is not None:
            source = {"type": "base64", "media_type": "application/pdf",
                      "data": base64.standard_b64encode(doc.pdf).decode()}
        else:
            source = {"type": "text", "media_type": "text/plain", "data": doc.text or ""}
        content.append({"type": "document", "source": source, "title": doc.title[:200],
                        "citations": {"enabled": True}})
    content.append({"type": "text", "text": instructions()})
    return content


def _line_of(f: OmField) -> str:
    return f"{f.key} | {f.printed}"


def _item_of(item: OmLine) -> str:
    return f"{item.kind} | {' ; '.join(item.parts)}"


def second_look_text(
    fields: Sequence[OmField],
    items: Sequence[OmLine],
    off: Sequence[Any],
    models: Sequence[tuple[OmModel, Sequence[Any]]] = (),
) -> str:
    """The question for the second look: only what the failed totals involve.

    ``models`` are the other sets with checks that do not tie (268 slice 3):
    the same single second look covers them, each asked for its own ``m<n>.``
    lines only.
    """
    earlier: list[str] = []
    wanted: list[str] = []
    problems: list[str] = []
    if off:
        keys = {k for c in off for k in c.fields}
        kinds = {k for c in off for k in c.kinds}
        earlier += [_line_of(f) for f in fields if f.key in keys]
        earlier += [_item_of(i) for i in items if i.kind in kinds]
        problems += [f"- {c.label}: {c.detail}" for c in off]
        wanted.append(", ".join(sorted(keys))
                      + (" and every " + " and ".join(f"`{k}`" for k in sorted(kinds)) + " line"
                         if kinds else ""))
    for model, model_off in models:
        if not model_off:
            continue
        p = model.prefix
        keys = {k for c in model_off for k in c.fields if k in MODEL_FIELDS}
        kinds = {k for c in model_off for k in c.kinds if k != "unit"}
        earlier.append(f"model | {model.n} ; {model.name} ; {model.kind}")
        earlier += [p + _line_of(f) for f in model.fields if f.key in keys]
        earlier += [p + _item_of(i) for i in model.lines if i.kind in kinds]
        problems += [f"- {model.name} ({p.rstrip('.')}): {c.label}: {c.detail}" for c in model_off]
        wanted.append(f"for the set {model.name}, its `model | {model.n}` line and "
                      + ", ".join(f"{p}{k}" for k in sorted(keys))
                      + (" and every " + " and ".join(f"`{p}{k}`" for k in sorted(kinds)) + " line"
                         if kinds else ""))
    return (
        "\n\nAn earlier reading of these documents gave:\n"
        + ("\n".join(earlier) or "(nothing for these totals)")
        + "\n\nThese do not add up:\n"
        + "\n".join(problems)
        + "\n\nLook again at the pages involved. Write only these fields ("
        + "; ".join(wanted)
        + ")"
        + ", in the form above and cited the same way: the corrected value where the "
        "earlier reading misread or missed one (an income, vacancy or expense line it "
        "left out), the same value where it was right. Write all the lines of a kind "
        "again, not only the changed ones. If the document itself does not add up, "
        "copy its figures exactly as printed anyway and add one `note |` saying which "
        "column or total does not add up and by how much."
    )


def _ask(client: Any, model: str, effort: str, content: list[dict[str, Any]]) -> Any:
    with client.beta.messages.stream(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        message = stream.get_final_message()
    if getattr(message, "stop_reason", None) == "refusal":
        raise RuntimeError("Claude declined to read this document")
    return message


def _usage(message: Any) -> dict[str, int]:
    usage = getattr(message, "usage", None)
    return {
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
    }


def _merge(old: list[Any], new: list[Any], key: Callable[[Any], str]) -> list[Any]:
    """``old`` with every entry whose key ``new`` has replaced by ``new``'s."""
    replaced = {key(x) for x in new}
    kept = [x for x in old if key(x) not in replaced]
    return kept + list(new)


def _model_report(fields: Sequence[OmField], model: OmModel, units: Sequence[OmLine], **kw: Any) -> Any:
    from app.services import om_checks  # noqa: PLC0415

    return om_checks.report(model_fields(fields, model), [*units, *model.lines],
                            statement_only=True, **kw)


def read_om(
    docs: Sequence[OmDocument],
    *,
    api_key: str,
    model: str,
    effort: str = "medium",
    client: Any = None,
    page_reader: Callable[[bytes, int], Any] | None = None,
) -> OmReading:
    """Send the documents to Claude, parse the cited lines, check each one.

    Then tie the numbers (``om_checks``), for every set of numbers the OM
    prints (268 slice 3); when a total does not tie, ask once more about only
    those numbers (one second look for all the sets), and keep a set's second
    answer only if more of its totals tie with it (its notes are kept either way).
    """
    from app.services import om_checks  # noqa: PLC0415
    from app.services.om_pages import PdfPages  # noqa: PLC0415

    if page_reader is None:  # each PDF read once, in the PDF sandbox
        page_reader = PdfPages()
    if client is None:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key, timeout=600.0)
    message = _ask(client, model, effort, build_content(docs))
    parsed = parse_all(message.content)
    fields, notes, items, raw = parsed.fields, parsed.notes, parsed.items, parsed.text
    alts = list(parsed.models.values())
    verify(fields, docs, page_reader)
    verify_notes(notes, docs, page_reader)
    verify_lines(items, docs, page_reader)
    for alt in alts:
        verify(alt.fields, docs, page_reader)
        verify_lines(alt.lines, docs, page_reader)
    use = _usage(message)
    report = om_checks.report(fields, items)
    units = [i for i in items if i.kind == "unit"]
    for alt in alts:
        alt.checks = _model_report(fields, alt, units)

    off = om_checks.off_checks(report.checks)
    alt_off = [(alt, om_checks.off_checks(alt.checks.checks)) for alt in alts]
    if off or any(o for _a, o in alt_off):
        content = build_content(docs)
        content[-1] = {"type": "text",
                       "text": instructions() + second_look_text(fields, items, off, alt_off)}
        again = _ask(client, model, effort, content)
        for k, n in _usage(again).items():
            use[k] = use.get(k, 0) + n
        parsed2 = parse_all(again.content)
        f2, n2, i2, raw2 = parsed2.fields, parsed2.notes, parsed2.items, parsed2.text
        verify(f2, docs, page_reader)
        verify_notes(n2, docs, page_reader)
        verify_lines(i2, docs, page_reader)
        if off:
            kinds = {i.kind for i in i2}
            fields2 = _merge(fields, f2, lambda f: f.key)
            items2 = [i for i in items if i.kind not in kinds] + i2
            report2 = om_checks.report(fields2, items2, second_look=True, before=report.checks)
            if report2.tied > report.tied:
                fields, items, report = fields2, items2, report2
            else:
                report.second_look = True
        units = [i for i in items if i.kind == "unit"]
        for alt, alt_was_off in alt_off:
            again_alt = parsed2.models.get(alt.n)
            if not alt_was_off:
                alt.checks = _model_report(fields, alt, units)
                continue
            if again_alt is None:
                alt.checks.second_look = True
                continue
            verify(again_alt.fields, docs, page_reader)
            verify_lines(again_alt.lines, docs, page_reader)
            kinds = {i.kind for i in again_alt.lines}
            trial = OmModel(alt.n, alt.name, alt.kind,
                            fields=_merge(alt.fields, again_alt.fields, lambda f: f.key),
                            lines=[i for i in alt.lines if i.kind not in kinds] + again_alt.lines)
            trial_report = _model_report(fields, trial, units, second_look=True,
                                         before=alt.checks.checks)
            if trial_report.tied > alt.checks.tied:
                alt.fields, alt.lines, alt.checks = trial.fields, trial.lines, trial_report
            else:
                alt.checks.second_look = True
        notes = notes + n2
        raw = raw + "\n\n--- second look ---\n" + raw2

    # The deal's rent per unit (Steph 12-14): RUBS taken out of a rent roll
    # that carries it, units with no current rent given one. After the checks,
    # which judge the numbers as printed. Each other set gets its own copy of
    # the rent roll, fitted to its own statement's rent (Steph 12-16).
    import copy  # noqa: PLC0415

    from app.services.om_rent import fit_to_rent, rent_gap, settle_rents, settle_taxes  # noqa: PLC0415

    for alt in alts:
        alt.units = [copy.copy(u) for u in items if u.kind == "unit"]
    notes = notes + [OmNote(text=t) for t in settle_rents(fields, items) + settle_taxes(fields, items)]
    # The rent roll and the statement's rent disagree (Steph 12-23, Ford
    # Street): the units keep the rent roll's rents and the difference is one
    # other-income line, so the deal's income adds up to the statement. Model 1
    # only: another set's units are fitted to its own rent (fit_to_rent).
    gap, said = rent_gap(fields, items)
    if gap is not None:
        items = [*items, gap]
        om_checks.note_rent_gap(report.checks, said)
    for alt in alts:
        view, lines = model_fields(fields, alt), [*alt.units, *alt.lines]
        alt.notes = settle_rents(view, lines) + settle_taxes(view, lines) + fit_to_rent(view, alt.units, alt.name)

    models: list[OmModel] = []
    if alts:
        head = parsed.head or OmModel(1, "Current", "current")
        head.name = head.name or "Current"
        models = [head, *alts]
    recommended = parsed.recommended if parsed.recommended in {m.n for m in models} else 1
    return OmReading(fields=fields, notes=notes, usage=use,
                     model=str(getattr(message, "model", model)), raw_text=raw, lines=items,
                     checks=report, models=models, recommended=recommended,
                     reason=parsed.reason if models else "")
