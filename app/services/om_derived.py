"""Fields the OM implies but does not print, worked out from what it does.

Steph 2026-12-16 (Walnut Apartments): the statement printed a 5% vacancy and
two other-income lines but no occupancy and no other-income total, so the
review page left both blank and the sum looked short of the EGI.

- Other income: the sum of the other-income lines, when no total is printed.
- Occupancy: 100% less the statement's vacancy, when no occupancy is printed.

Each is stored like a read field (``source_type`` om_reader), its
``printed_value`` starting with "= " and saying how it was worked out, and its
source the passage(s) it came from. Only blank fields are filled.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from typing import Any, Sequence

from app.services.om_reader import MODEL_PATH

#: ``printed_value`` of a worked-out field starts with this.
MARK = "= "


def _dec(text: Any) -> Decimal | None:
    try:
        n = Decimal(str(text).replace("$", "").replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() else None


def _money(n: Decimal) -> str:
    return "${:,.0f}".format(n)


def _pct(n: Decimal) -> str:
    return f"{n:.1f}".rstrip("0").rstrip(".")


def _off_round(pct: Decimal) -> Decimal:
    """How far a percent is from the nearest half percent."""
    frac = pct * 2 % 1
    return min(frac, 1 - frac)


def _source(rows: Sequence[Any]) -> dict[str, Any]:
    """Where the worked-out value points: the first row's page, its boxes and
    those of the others on the same page."""
    first = rows[0]
    same = [r for r in rows if (r.source_task_id, r.source_page) == (first.source_task_id, first.source_page)]
    return {
        "source_state": "boxed" if all(r.source_state == "boxed" for r in rows) else first.source_state,
        "source_task_id": first.source_task_id,
        "source_page": first.source_page,
        "source_quote": first.source_quote,
        "source_boxes": [b for r in same for b in (r.source_boxes or [])] or None,
    }


def derive(rows: Sequence[Any]) -> list[dict[str, Any]]:
    """New suggestion values (as column dicts) for the blank fields ``rows`` imply."""
    by_path = {r.field_path: r for r in rows}

    def blank(path: str) -> bool:
        r = by_path.get(path)
        return r is None or not r.suggested_value

    out: list[dict[str, Any]] = []
    incomes = [(r, json.loads(r.suggested_value)) for r in rows
               if r.field_path.startswith("om_income_") and r.suggested_value]
    # The rent-difference line (om_rent.rent_gap) is made, not other income printed.
    incomes = [(r, v) for r, v in incomes if not v.get("made")]
    total = sum((Decimal(str(v["amount"])) for _, v in incomes), Decimal(0))
    if not incomes and not blank("other_income"):
        total = _dec(by_path["other_income"].suggested_value) or Decimal(0)
    if blank("other_income") and incomes:
        out.append({"field_path": "other_income", "suggested_value": str(total.quantize(Decimal(1))),
                    "printed_value": MARK + " + ".join(_money(Decimal(str(v["amount"]))) for _, v in incomes),
                    **_source([r for r, _ in incomes])})

    vac, gross = by_path.get("vacancy_loss"), by_path.get("gross_rent")
    if blank("occupancy") and vac is not None and vac.suggested_value:
        amount, printed = _dec(vac.suggested_value), vac.printed_value or ""
        if amount is not None:
            if "%" in printed:
                pct, how = abs(amount), f"{_pct(abs(amount))}% vacancy"
            elif gross is not None and (rent := _dec(gross.suggested_value)):
                # Brokers take vacancy on rent, or on rent and other income;
                # the base that gives a round percent is the one they used.
                bases = [(rent, "rent")] + ([(rent + total, "rent and other income")] if total else [])
                base, name = min(bases, key=lambda b: _off_round(abs(amount) / b[0] * 100))
                pct = abs(amount) / base * 100
                how = f"{_pct(pct)}% vacancy ({_money(abs(amount))} of {_money(base)} {name})"
            else:
                pct = None
            if pct is not None and 0 <= pct <= 50:
                out.append({"field_path": "occupancy", "suggested_value": _pct(100 - pct),
                            "printed_value": f"{MARK}100% less the statement's {how}",
                            **_source([vac])})
    return out


#: The suggestion columns ``derive`` reads, besides the path.
_COLUMNS = ("suggested_value", "printed_value", "source_state", "source_task_id",
            "source_page", "source_quote", "source_boxes")


async def add_derived(session: Any, email_id: Any) -> int:
    """Add the worked-out fields to one OM's reading; how many. Caller commits."""
    from sqlalchemy import delete, select

    from app.models.email_ingest import EmailDealSuggestion

    rows = list((await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == email_id,
                                          EmailDealSuggestion.source_type == "om_reader")
    )).scalars().all())
    new = derive([r for r in rows if not MODEL_PATH.match(r.field_path)])
    # Each other set the OM prints (268 slice 3): its other income from its
    # own lines. Its occupancy is not worked out (the deal's comes from the
    # organization's setting either way).
    prefixes = sorted({m.group(0)[: -len(m.group(2))] for r in rows if (m := MODEL_PATH.match(r.field_path))})
    for prefix in prefixes:
        own = [SimpleNamespace(**{c: getattr(r, c) for c in _COLUMNS}, field_path=r.field_path[len(prefix):])
               for r in rows if r.field_path.startswith(prefix)]
        new += [{**d, "field_path": prefix + d["field_path"]} for d in derive(own)
                if d["field_path"] == "other_income"]
    stale = [r.id for r in rows if r.field_path in {n["field_path"] for n in new}]
    if stale:  # a blank row the reader left for the field
        await session.execute(delete(EmailDealSuggestion).where(EmailDealSuggestion.id.in_(stale)))
    for values in new:
        session.add(EmailDealSuggestion(inbound_email_id=email_id, opportunity_id=None,
                                        source_type="om_reader", confidence=1.0, **values))
    return len(new)
