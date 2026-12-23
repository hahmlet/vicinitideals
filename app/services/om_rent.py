"""The deal's rent per unit, from the rent roll and the statement (FOLLOWUPS 268).

Steph's rules (12-14, from Willamette Pointe):

1. When the rent roll's rents carry RUBS and other income -- its total a year
   equals the statement's rent plus its other income, not the rent alone --
   the deal takes the statement's rent and keeps RUBS and other income as
   their own lines. Each unit's rent is scaled by the same share, so the
   units add up to the statement's rent.
2. A unit the rent roll lists with no current rent, left blank or printed as
   $0 (vacant, or the manager's), is leased, its rent just
   not in yet: it gets what the statement's rent leaves after the listed
   units, shared evenly when there are several. When that leaves nothing
   believable (the statement left the unit out too), its printed market rent,
   else the average rent of its unit type, else of all listed units.

Pure: sets ``rent_set`` / ``basis`` on the reader's unit lines and returns
plain notes for the review page. The checks (``om_checks``) run on the
printed rents, before this.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

#: Tolerance for "the rent roll equals rent + other income": 0.5% (as the
#: rent-roll check), at least $50 a year.
_TOL = Decimal("0.005")

#: A remainder share is believable between half and one and a half times the
#: listed units' average rent.
_LOW, _HIGH = Decimal("0.5"), Decimal("1.5")


def _cents(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _money(d: Decimal) -> str:
    return "${:,.0f}".format(d)


def _count(line: Any) -> int:
    v = line.values() or {}
    return int(v.get("count") or 0) or 1


def other_income_total(fields: Sequence[Any], lines: Sequence[Any]) -> Decimal | None:
    """The statement's income besides rent: its lines summed, else the printed field."""
    from app.services.om_reader import _money as parse_money  # noqa: PLC0415

    amounts = [v["amount"] for ln in lines if ln.kind == "income" and (v := ln.values())]
    if amounts:
        return sum((Decimal(str(a)) for a in amounts), Decimal(0))
    for f in fields:
        if f.key == "other_income":
            return parse_money(f.printed or "")
    return None


def range_factor(fields: Sequence[Any], lines: Sequence[Any]) -> Decimal | None:
    """What the range-only unit lines are scaled by to add up to the gross rent.

    None when there are none, when a unit has no current rent (its share of
    the remainder is worked out separately), or when the scale needed is not
    believable (beyond half or one and a half times the middle of the ranges).
    """
    from app.services.om_reader import _money as parse_money  # noqa: PLC0415

    units = [ln for ln in lines if ln.kind == "unit" and ln.values() is not None]
    loose = [ln for ln in units if ln.rent_range and ln.range_total is None]
    gross = next((parse_money(f.printed or "") for f in fields if f.key == "gross_rent"), None)
    if not loose or not gross or any(ln.printed_rent is None for ln in units):
        return None
    fixed = sum((ln.printed_rent * _count(ln) for ln in units if ln not in loose), Decimal(0))
    middle = sum((ln.printed_rent * _count(ln) for ln in loose), Decimal(0))
    factor = (gross / 12 - fixed) / middle
    return factor if _LOW <= factor <= _HIGH else None


def settle_rents(fields: Sequence[Any], lines: Sequence[Any]) -> list[str]:
    """Apply the two rules to the unit lines; the notes saying what was done."""
    from app.services.om_reader import _money as parse_money  # noqa: PLC0415

    units = [ln for ln in lines if ln.kind == "unit" and ln.values() is not None]
    listed = [ln for ln in units if ln.printed_rent is not None]
    blank = [ln for ln in units if ln.printed_rent is None]
    if not units:
        return []
    gross = next((parse_money(f.printed or "") for f in fields if f.key == "gross_rent"), None)
    other = other_income_total(fields, lines)
    notes: list[str] = []

    monthly = {id(ln): ln.printed_rent for ln in listed}

    # Rents printed as ranges (Steph 12-16, The Drake): the statement's rent is
    # the truth, the unit types a rough split of it that adds up to it.
    ranged = [ln for ln in listed if ln.rent_range]
    factor = range_factor(fields, lines)
    for ln in ranged:
        low, high = ln.rent_range
        if ln.range_total is not None:
            how = "its line's monthly total shared over its units"
        elif factor is not None:
            monthly[id(ln)] = _cents(ln.printed_rent * factor)
            how = "set so the unit types add up to the statement's rent"
        else:
            how = "the middle of the range"
        ln.rent_set = float(monthly[id(ln)])
        ln.basis = f"printed {_money(low)} to {_money(high)}: {how}"
    if ranged:
        notes.append("The rent roll prints rents as ranges, so each unit type is one line at an "
                     "average rent: a rough split of the statement's rent"
                     + (", which the unit types add up to." if factor is not None or all(
                         ln.range_total is not None for ln in ranged) else
                        "; the statement's rent could not be matched, so the middle of each "
                        "range is used."))
    roll_year = sum((monthly[id(ln)] * _count(ln) for ln in listed), Decimal(0)) * 12

    # Rule 1: the rent roll carries RUBS and other income.
    if gross and other and roll_year:
        tol = max(roll_year * _TOL, Decimal(50))
        if abs(roll_year - (gross + other)) <= tol and abs(roll_year - gross) > tol:
            factor = gross / roll_year
            share = (Decimal(1) - factor) * 100
            for ln in listed:
                monthly[id(ln)] = _cents(ln.printed_rent * factor)
                ln.rent_set = float(monthly[id(ln)])
                ln.basis = (f"printed {_money(ln.printed_rent)}, less its {share:.1f}% share of "
                            "RUBS and other income")
            notes.append(
                f"The rent roll's rents include RUBS and other income: they add to "
                f"{_money(roll_year)} a year, the statement's rent {_money(gross)} plus its other "
                f"income {_money(other)}. Each unit's rent is lowered by {share:.1f}% so the units "
                f"add to the statement's rent; RUBS and other income are their own lines.")

    # Rule 2: units with no current rent.
    if blank:
        listed_units = sum(_count(ln) for ln in listed)
        listed_month = sum((monthly[id(ln)] * _count(ln) for ln in listed), Decimal(0))
        average = listed_month / listed_units if listed_units else None
        blank_units = sum(_count(ln) for ln in blank)
        remainder = (gross / 12 - listed_month) if gross else None
        each = remainder / blank_units if remainder is not None and blank_units else None
        use_remainder = (each is not None and average is not None
                         and average * _LOW <= each <= average * _HIGH)
        given: dict[tuple[str, str], list[str]] = {}
        for ln in blank:
            name = (ln.values() or {}).get("name") or "unit"
            if use_remainder:
                rent = _cents(each)
                ln.basis = (f"no current rent on the rent roll: the statement's rent less the listed units"
                            f"{', shared evenly' if blank_units > 1 else ''}")
            elif ln.market_rent is not None:
                rent = ln.market_rent
                ln.basis = "no current rent on the rent roll: its market rent"
            else:
                same = [monthly[id(o)] for o in listed
                        if (o.values() or {}).get("name") == name for _ in range(_count(o))]
                pool = same or [monthly[id(o)] for o in listed for _ in range(_count(o))]
                if not pool:
                    continue
                rent = _cents(sum(pool, Decimal(0)) / len(pool))
                ln.basis = ("no current rent on the rent roll: the average of its unit type" if same
                            else "no current rent on the rent roll: the average listed rent")
            ln.rent_set = float(rent)
            given.setdefault((_money(rent), ln.basis.split(": ", 1)[1]), []).extend(
                [name] * _count(ln))
        why = ""
        if not use_remainder and remainder is not None:
            why = (" The statement's rent leaves nothing for them." if remainder < 1
                   else f" The statement's rent leaves {_money(remainder)} a month, not "
                        "believable for them.")
        for (rent_text, how), names in given.items():
            counted = ", ".join(f"{n} × {k}" if n > 1 else k
                                for k, n in sorted(Counter(names).items()))
            notes.append(f"{len(names)} unit{'s' if len(names) > 1 else ''} with no current rent "
                         f"on the rent roll ({counted}) taken as leased at {rent_text} a month: "
                         f"{how}.{why}")
    return notes


def fit_to_rent(fields: Sequence[Any], units: Sequence[Any], name: str) -> list[str]:
    """Fit a set's copy of the rent roll to that set's own rent (268 slice 3).

    Another set of numbers than the current one (a pro forma, a T-12) shares
    the rent roll, whose rents are today's. Steph 12-16: the statement is the
    truth and the unit types a rough split of it, so each unit's rent is
    raised or lowered by the same share until the units add up to the set's
    gross rent. Nothing changes when the set prints no gross rent or already
    adds up. Returns the note saying what was done.
    """
    from app.services.om_reader import _money as parse_money  # noqa: PLC0415

    gross = next((parse_money(f.printed or "") for f in fields if f.key == "gross_rent"), None)
    rows = [ln for ln in units if ln.kind == "unit" and ln.values() is not None]
    rent = {id(ln): (Decimal(str(ln.rent_set)) if ln.rent_set is not None else ln.printed_rent)
            for ln in rows}
    have = [ln for ln in rows if rent[id(ln)] is not None]
    year = sum((rent[id(ln)] * _count(ln) for ln in have), Decimal(0)) * 12
    if not gross or not year or abs(year - gross) <= max(year * _TOL, Decimal(50)):
        return []
    factor = gross / year
    change = (factor - 1) * 100
    how = f"{'raised' if change > 0 else 'lowered'} {abs(change):.1f}%"
    for ln in have:
        before = rent[id(ln)]
        ln.rent_set = float(_cents(before * factor))
        ln.basis = (f"today's {_money(before)}, {how} so the units add up to {name}'s rent")
    return [f"The rent roll comes to {_money(year)} a year; {name} prints rent of {_money(gross)}. "
            f"Each unit's rent is {how} so the unit types add up to it."]


#: The assessor's tax and the statement's differ "enough to ask" past 5%.
TAX_ASK = Decimal("0.05")


def settle_taxes(fields: Sequence[Any], lines: Sequence[Any], *, who: str = "") -> list[str]:
    """The deal's property tax is the assessor's (Steph 12-14).

    The statement's tax line keeps its printed amount (so its column still
    adds up in the checks); the deal takes the assessor's figure. Only a gap
    of more than 5% becomes a note -- Steph still wants to be asked then.

    ``who`` names a tax the OM does not print, taken from the county's own
    records (``om_county_facts``: "Multnomah County's 2026-27 tax bill");
    its figure is the field's ``normalized`` value.
    """
    from app.services.om_reader import _money as parse_money  # noqa: PLC0415

    f = next((f for f in fields if f.key == "assessor_tax"), None)
    if f is None:
        return []
    assessor = parse_money((f.normalized if who else f.printed) or "")
    if not assessor:
        return []
    taxes = [ln for ln in lines if ln.kind == "expense" and (v := ln.values())
             and v["category"] == "Real Estate Taxes"]
    if len(taxes) != 1:
        return []  # none to replace, or split in parts: leave as printed
    line = taxes[0]
    printed = Decimal(str(line.values()["amount"]))
    if line.amount_set is not None:
        printed = Decimal(str(line.values()["printed_amount"]))
    if printed == assessor:
        return []
    line.amount_set = float(assessor)
    whose = who or "the assessor's tax"
    line.basis = f"{whose}; the statement prints {_money(printed)}"
    gap = abs(printed - assessor) / assessor
    if gap > TAX_ASK:
        if who:
            return [f"Property tax: {who} is {_money(assessor)} a year and the statement shows "
                    f"{_money(printed)} ({gap * 100:.0f}% apart). The deal uses the county's figure."]
        return [f"Property tax: the assessor's page shows {_money(assessor)} a year and the "
                f"statement {_money(printed)} ({gap * 100:.0f}% apart). The deal uses the "
                "assessor's figure."]
    return []
