"""County records for deals already made from OMs (Steph 12-23).

``om_county_facts`` fills what an OM leaves out as it is read. Deals made
before it (the Topanga: R number printed, no lot size, no tax) are brought
up to date here, by ``scripts/om_county_facts_backfill.py``:

Steph 12-23: "We only look up county figures if the OM doesn't offer them
and trust the OM if they do." So:

- a deal property fact (lot size, year built, building size) is filled only
  when the OM printed none and the deal's is still empty;
- the OM review page's rows the OM left out get the county's figures,
  marked as the county's (as a new reading shows them);
- the tax: when the OM printed any tax figure (the assessor's page or a
  statement tax line) the deal's tax line is never touched, and the
  county's bill is only shown on the review page for information. When the
  OM printed no tax at all, the deal's Real Estate Taxes line takes the
  county's bill, if that line is still empty ($0).

Each change is planned first and described in plain words; nothing is
written until the caller applies the plan. Calculate is never run.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import om_county_facts as ocf

#: Review-page field -> Opportunity attribute.
DEAL_FIELDS = {"lot_size": "lot_sqft", "year_built": "year_built", "building_sf": "gba_sqft"}
_READ = ("apn", "address", *ocf.KEYS)
TAX_CATEGORY = "Real Estate Taxes"


@dataclass
class Plan:
    email_id: Any
    name: str
    changes: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    steps: list[Callable[[], None]] = field(default_factory=list)

    def apply(self) -> None:
        for step in self.steps:
            step()


def _money(n: Any) -> str:
    return f"${Decimal(str(n)).quantize(Decimal(1)):,}"


async def emails_to_check(session: AsyncSession, email_id: Any = None) -> list[Any]:
    """Every OM-read email a deal was made from (or the one named)."""
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail  # noqa: PLC0415

    q = (select(InboundEmail).where(InboundEmail.opportunity_id.is_not(None))
         .where(InboundEmail.id.in_(select(EmailDealSuggestion.inbound_email_id)
                                    .where(EmailDealSuggestion.source_type == "om_reader")))
         .order_by(InboundEmail.received_at))
    if email_id is not None:
        q = q.where(InboundEmail.id == email_id)
    return list((await session.execute(q)).scalars().all())


async def plan_email(session: AsyncSession, email_row: Any, *, web: ocf.WebLike,
                     flats: ocf.FlatsReader | None = None, tax_line: bool = True) -> Plan:
    """What county records would change for one OM's deal."""
    from app.models.email_ingest import EmailDealSuggestion  # noqa: PLC0415
    from app.models.opportunity import Opportunity  # noqa: PLC0415
    from app.services.om_reader import OmField  # noqa: PLC0415

    rows = list((await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == email_row.id,
                                          EmailDealSuggestion.source_type == "om_reader")
    )).scalars().all())
    by_path = {r.field_path: r for r in rows}
    opp = await session.get(Opportunity, email_row.opportunity_id)
    plan = Plan(email_row.id, (getattr(opp, "listing_name", None) or email_row.subject or "").strip())
    if opp is None:
        plan.skipped.append("its deal's property is gone")
        return plan

    def om(key: str) -> Any:
        r = by_path.get(key)
        return r if r is not None and r.suggested_value else None

    reading = SimpleNamespace(fields=[
        OmField(key=k, printed=r.printed_value or "", normalized=r.suggested_value,
                state=r.source_state or "unsourced")
        for k in _READ if (r := by_path.get(k)) is not None and (r.suggested_value or r.printed_value)
    ], lines=[], models=[], notes=[])
    om_tax = om("assessor_tax") is not None or bool(_statement_taxes(rows))
    om_left_out = [k for k in ocf.KEYS if (not om_tax if k == "assessor_tax" else om(k) is None)]
    deal_empty = [k for k, attr in DEAL_FIELDS.items()
                  if k in om_left_out and getattr(opp, attr) in (None, "")]
    page_empty = [k for k in om_left_out if om(k) is None]
    if not deal_empty and not page_empty:
        plan.skipped.append("nothing the OM left out is empty")
        return plan
    apn, om_text, address = ocf.reading_inputs(reading)
    apn = apn or opp.apn
    address = address or opp.address_raw
    if not apn and not address:
        plan.skipped.append("no tax lot number or address to look up")
        return plan
    # The tax bill rides along: for the deal when the OM printed none, else
    # for information beside the OM's own.
    found = await ocf.look_up(apn, om_text or (address or ""), address=address, web=web, flats=flats,
                              want=sorted({*deal_empty, *page_empty, "assessor_tax"}))
    if found is None or not found.facts:
        plan.skipped.append(f"no county figures found for {apn or address!r}")
        return plan

    for key, attr in DEAL_FIELDS.items():
        fact = found.facts.get(key)
        if fact is None or key not in deal_empty:
            continue
        value = int(fact.value) if key == "year_built" else fact.value

        def set_deal(attr: str = attr, value: Any = value) -> None:
            setattr(opp, attr, value)

        plan.changes.append(f"deal {ocf.LABELS[key].lower()}: empty -> {fact.shown} ({fact.source})")
        plan.steps.append(set_deal)

    for key in page_empty:
        fact = found.facts.get(key)
        if fact is not None:
            _plan_row(session, plan, email_row, key, fact, by_path.get(key), info=False)

    tax = found.facts.get("assessor_tax")
    if tax is None:
        return plan
    if om_tax:
        if by_path.get(ocf.INFO + "assessor_tax") is None:
            _plan_row(session, plan, email_row, ocf.INFO + "assessor_tax", tax, None, info=True)
        plan.skipped.append(f"tax line: the OM prints its own tax; kept ({ocf.tax_who(tax)} {tax.shown} "
                            "shown for information only)")
    elif tax_line:
        await _plan_tax_line(session, plan, opp, tax)
    return plan


def _statement_taxes(rows: list[Any]) -> list[dict]:
    """The OM statement's tax lines, as stored on the review page."""
    out = []
    for r in rows:
        if r.field_path.startswith("om_expense_") and (r.suggested_value or r.printed_value):
            try:
                v = json.loads(r.suggested_value or r.printed_value)
            except ValueError:
                continue
            if v.get("category") == TAX_CATEGORY:
                out.append(v)
    return out


def _plan_row(session: AsyncSession, plan: Plan, email_row: Any, path: str, fact: ocf.Fact,
              stale: Any, *, info: bool) -> None:
    """A review-page row with the county's figure: pre-filled when the OM
    left it out, or (``info``) shown beside the OM's own and never used."""
    from app.models.email_ingest import EmailDealSuggestion  # noqa: PLC0415

    value = None if info else fact.normalized

    def add_row() -> None:
        if stale is not None:
            stale.suggested_value = value
            stale.printed_value = fact.shown
            stale.source_state = ocf.STATE
            stale.source_quote = fact.quote
            stale.source_task_id = stale.source_page = stale.source_boxes = None
            stale.confidence = 0.9
            return
        session.add(EmailDealSuggestion(
            inbound_email_id=email_row.id, opportunity_id=None, field_path=path,
            suggested_value=value, confidence=0.0 if info else 0.9, source_type="om_reader",
            printed_value=fact.shown, source_state=ocf.STATE, source_quote=fact.quote))

    key = path.removeprefix(ocf.INFO)
    what = "for information only" if info else "filled"
    plan.changes.append(f"review page {ocf.LABELS[key].lower()} ({what}): {fact.shown} ({fact.source})")
    plan.steps.append(add_row)


async def _plan_tax_line(session: AsyncSession, plan: Plan, opp: Any, tax: ocf.Fact) -> None:
    """The OM printed no tax at all: the deal's empty tax line takes the bill."""
    from app.models.deal import OperatingExpenseLine  # noqa: PLC0415
    from app.models.project import Project  # noqa: PLC0415

    who = ocf.tax_who(tax)
    new = tax.value.quantize(Decimal(1))
    lines = list((await session.execute(
        select(OperatingExpenseLine).join(Project, Project.id == OperatingExpenseLine.project_id)
        .where(Project.opportunity_id == opp.id, OperatingExpenseLine.label == TAX_CATEGORY)
    )).scalars().all())
    if not lines:
        plan.skipped.append(f"tax line: the deal has no Real Estate Taxes line; {who} is {tax.shown}")
        return
    note = f"Property tax from {who} ({tax.shown}); the OM printed no tax."
    for line in lines:
        now = Decimal(str(line.annual_amount or 0))
        if now != 0:
            plan.skipped.append(f"tax line: holds {_money(now)} already; left alone ({who} is {tax.shown})")
            continue

        def set_line(line: Any = line) -> None:
            line.annual_amount = new
            line.notes = "\n".join(x for x in (line.notes, note) if x)

        plan.changes.append(f"deal Real Estate Taxes: $0 -> {_money(new)} ({who}; the OM printed no tax)")
        plan.steps.append(set_line)
