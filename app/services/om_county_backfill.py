"""County records for deals already made from OMs (Steph 12-23).

``om_county_facts`` fills what an OM leaves out as it is read. Deals made
before it (the Topanga: R number printed, no lot size, no tax) are brought
up to date here, by ``scripts/om_county_facts_backfill.py``:

- the deal's property facts (lot size, year built, building size) that
  are still empty are filled from the county's figures; one already set is
  never changed;
- the OM review page's empty rows get the county's figures, marked as the
  county's (as a new reading shows them);
- when the OM printed no assessor's tax and the county's tax bill is
  found, the deal's one Real Estate Taxes line takes it (Steph 12-14: the
  deal's tax is the assessor's) -- only while it still holds the amount the
  OM's statement printed; a line changed by hand is left alone.

Each change is planned first and described in plain words; nothing is
written until the caller applies the plan. Calculate is never run.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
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
    deal_empty = [k for k, attr in DEAL_FIELDS.items() if getattr(opp, attr) in (None, "")]
    page_empty = [k for k in ocf.KEYS if om(k) is None]
    if not deal_empty and not page_empty:
        plan.skipped.append("nothing empty")
        return plan
    apn, om_text, address = ocf.reading_inputs(reading)
    apn = apn or opp.apn
    address = address or opp.address_raw
    if not apn and not address:
        plan.skipped.append("no tax lot number or address to look up")
        return plan
    found = await ocf.look_up(apn, om_text or (address or ""), address=address, web=web, flats=flats,
                              want=sorted(set(deal_empty) | set(page_empty)))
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
        if fact is None:
            continue
        stale = by_path.get(key)

        def add_row(key: str = key, fact: ocf.Fact = fact, stale: Any = stale) -> None:
            if stale is not None:
                stale.suggested_value = fact.normalized
                stale.printed_value = fact.shown
                stale.source_state = ocf.STATE
                stale.source_quote = fact.quote
                stale.source_task_id = stale.source_page = stale.source_boxes = None
                stale.confidence = 0.9
                return
            session.add(EmailDealSuggestion(
                inbound_email_id=email_row.id, opportunity_id=None, field_path=key,
                suggested_value=fact.normalized, confidence=0.9, source_type="om_reader",
                printed_value=fact.shown, source_state=ocf.STATE, source_quote=fact.quote))

        plan.changes.append(f"review page {ocf.LABELS[key].lower()}: {fact.shown} ({fact.source})")
        plan.steps.append(add_row)

    tax = found.facts.get("assessor_tax")
    if tax is not None and "assessor_tax" in page_empty and tax_line:
        await _plan_tax_line(session, plan, email_row, rows, opp, tax)
    return plan


async def _plan_tax_line(session: AsyncSession, plan: Plan, email_row: Any, rows: list[Any], opp: Any,
                         tax: ocf.Fact) -> None:
    """The deal's tax line takes the county's tax bill, while untouched."""
    from app.models.deal import OperatingExpenseLine  # noqa: PLC0415
    from app.models.project import Project  # noqa: PLC0415

    who = ocf.tax_who(tax)
    statement = []
    for r in rows:
        if r.field_path.startswith("om_expense_") and r.suggested_value:
            try:
                v = json.loads(r.suggested_value)
            except ValueError:
                continue
            if v.get("category") == TAX_CATEGORY:
                statement.append((r, v))
    if len(statement) != 1:
        plan.skipped.append(f"tax line: the OM's statement has {len(statement)} tax lines; left as is")
        return
    row, values = statement[0]
    printed = Decimal(str(values.get("printed_amount", values["amount"])))
    new = tax.value.quantize(Decimal(1))
    lines = list((await session.execute(
        select(OperatingExpenseLine).join(Project, Project.id == OperatingExpenseLine.project_id)
        .where(Project.opportunity_id == opp.id, OperatingExpenseLine.label == TAX_CATEGORY)
    )).scalars().all())
    if not lines:
        plan.skipped.append("tax line: the deal has no Real Estate Taxes line")
        return
    if abs(printed - new) < 1:
        plan.skipped.append(f"tax line: the statement's {_money(printed)} already matches {who}")
        return
    note = f"Property tax from {who} ({tax.shown}); the OM's statement printed {_money(printed)}."
    for line in lines:
        now = Decimal(str(line.annual_amount or 0))
        if abs(now - printed) >= 1:
            plan.skipped.append(f"tax line: {_money(now)} was changed by hand (the OM printed "
                                f"{_money(printed)}); left alone, {who} is {tax.shown}")
            continue

        def set_line(line: Any = line) -> None:
            line.annual_amount = new
            line.notes = "\n".join(x for x in (line.notes, note) if x)

        plan.changes.append(f"deal Real Estate Taxes: {_money(now)} -> {_money(new)} ({who})")
        plan.steps.append(set_line)

    gap = abs(printed - new) / new

    def set_page(row: Any = row, values: dict = values) -> None:
        row.suggested_value = row.printed_value = json.dumps({
            **values, "amount": float(new), "printed_amount": float(printed),
            "basis": f"{who}; the statement prints {_money(printed)}"})
        if gap > ocf.ASK:
            text = (f"Property tax: {who} is {_money(new)} a year and the statement shows {_money(printed)} "
                    f"({gap * 100:.0f}% apart). The deal uses the county's figure. "
                    f"(County records, added {date.today().isoformat()}.)")
            email_row.reader_notes = [*(email_row.reader_notes or []), {"text": text, "pins": []}]

    plan.steps.append(set_page)
