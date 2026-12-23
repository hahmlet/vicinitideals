"""Arithmetic ties for an OM reading (FOLLOWUPS 267).

An OM restates its numbers: the expense lines and their total, income less
expenses and NOI, NOI over the price and the cap rate, the rent roll against
the unit count and the gross rent. When the reading ties, a misread number
would have to be cancelled by a second one; when it does not, the reader takes
a second look at only those numbers (``om_reader.read_om``) before Steph is
asked.

Steph's rule (12-13): where the marketing pages and the operating statement or
rent roll disagree, the statement wins (a note, not a question); where one
table disagrees with itself (a column does not sum), Steph is asked.

Pure functions over the reader's fields and lines; no I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

#: Bump when a check is added or its tolerance changes (the ledger groups by it).
CHECKS_VERSION = 5  # 5: loss to lease / concessions come off rent (EGI, NOI, rent roll), the rent difference made a line; 4: income printed below "effective gross income" counts, rent + other - vacancy = EGI; 3: vacant units filled from gross rent tie; 2: rent roll carrying RUBS / other income ties; blank units count

#: Fields the checks read; the second look re-copies the ones a failed check names.
CHECK_FIELDS: tuple[str, ...] = (
    "asking_price", "unit_count", "noi", "cap_rate", "gross_rent", "other_income",
    "vacancy_loss", "loss_to_lease", "effective_gross_income", "operating_expenses",
)


@dataclass
class Check:
    key: str
    label: str
    #: ties | off | cannot (the OM does not print what the check needs)
    outcome: str
    #: ask: one table disagrees with itself, Steph decides.
    #: note: two places disagree; the statement or rent roll is used.
    severity: str
    detail: str
    #: Tied only after the second look.
    fixed: bool = False
    fields: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label, "outcome": self.outcome,
                "severity": self.severity, "detail": self.detail, "fixed": self.fixed}


@dataclass
class CheckReport:
    checks: list[Check] = field(default_factory=list)
    second_look: bool = False
    #: Things the deal needs that the OM does not print (plain labels).
    missing: list[str] = field(default_factory=list)

    @property
    def tied(self) -> int:
        return sum(1 for c in self.checks if c.outcome == "ties")

    @property
    def run(self) -> int:
        return sum(1 for c in self.checks if c.outcome != "cannot")

    @property
    def asks(self) -> list[Check]:
        return [c for c in self.checks if c.outcome == "off" and c.severity == "ask"]

    @property
    def notes(self) -> list[Check]:
        return [c for c in self.checks if c.outcome == "off" and c.severity == "note"]

    @property
    def complete(self) -> bool:
        """Every check that could run ties, at least one ran, nothing is missing."""
        return self.run > 0 and self.tied == self.run and not self.missing

    def as_dict(self) -> dict[str, Any]:
        return {"version": CHECKS_VERSION, "second_look": self.second_look,
                "checks": [c.as_dict() for c in self.checks], "missing": list(self.missing)}


def money(d: Decimal | float | None) -> str:
    if d is None:
        return "?"
    return "${:,.0f}".format(Decimal(str(d)))


def field_values(fields: Sequence[Any]) -> dict[str, Decimal]:
    """The numbers the checks use, from what was printed (cents kept)."""
    from app.services.om_reader import _count_of, _money, _number  # noqa: PLC0415

    out: dict[str, Decimal] = {}
    for f in fields:
        if f.key not in CHECK_FIELDS:
            continue
        text = f.printed or ""
        if f.key == "vacancy_loss" and "%" in text:
            pct = _number(text)
            if pct is not None:
                out["vacancy_pct"] = abs(pct)
            continue
        n = (_number(text) if f.key == "cap_rate" else _count_of(text) if f.key == "unit_count"
             else _money(text))
        if n is not None:
            out[f.key] = abs(n) if f.key == "loss_to_lease" else n
    return out


def _lines(lines: Sequence[Any], kind: str) -> list[dict[str, Any]]:
    return [v for ln in lines if ln.kind == kind and (v := ln.values()) is not None]


def _vacant_fill(units: Sequence[dict[str, Any]], rented: Sequence[dict[str, Any]],
                 gross: Decimal, year: Decimal) -> Decimal | None:
    """What gross rent leaves each unit with no current rent, when believable.

    Half to one and a half times the rented units' average (as om_rent fills
    them); None otherwise.
    """
    n_blank = sum(u["count"] for u in units if _printed(u) is None)
    n_rented = sum(u["count"] for u in rented)
    if not n_blank or not n_rented or gross <= year:
        return None
    each = (gross - year) / 12 / n_blank
    avg = year / 12 / n_rented
    return each if avg / 2 <= each <= avg * Decimal("1.5") else None


def _printed(unit: dict[str, Any]) -> float | None:
    """A unit line's rent as printed (``rent`` may be a worked-out one)."""
    return unit["printed_rent"] if "printed_rent" in unit else unit.get("rent")


def run_checks(fields: Sequence[Any], lines: Sequence[Any]) -> list[Check]:
    v = field_values(fields)
    expenses = _lines(lines, "expense")
    units = _lines(lines, "unit")
    out: list[Check] = []

    # 1. The statement's expense lines add up to its total.
    label = "Expense lines add up to total expenses"
    total = v.get("operating_expenses")
    if expenses and total is not None:
        s = sum((Decimal(str(e.get("printed_amount", e["amount"]))) for e in expenses), Decimal(0))
        gap = abs(s - total)
        ok = gap <= len(expenses) + 1
        detail = (f"{len(expenses)} lines add to {money(s)}; the total is {money(total)}"
                  + ("." if ok else f" ({money(gap)} apart)."))
        out.append(Check("expenses", label, "ties" if ok else "off", "ask", detail,
                         fields=("operating_expenses",), kinds=("expense",)))
    else:
        out.append(Check("expenses", label, "cannot", "ask",
                         ("No expense lines." if total is None
                          else f"Only a total is printed, {money(total)}, and no expense lines.")
                         if not expenses else "No total expenses.",
                         fields=("operating_expenses",), kinds=("expense",)))

    # 2. Income less expenses equals NOI.
    label = "Income less expenses equals NOI"
    noi, opex = v.get("noi"), v.get("operating_expenses")
    from app.services.om_rent import other_income_total  # noqa: PLC0415

    other = other_income_total(fields, lines) or Decimal(0)
    income = v.get("effective_gross_income")
    below = ""
    if income is not None and noi is not None and opex is not None and other:
        # Some brokers print utility and fee income under the line they call
        # effective gross income, and take NOI from the sum (batch of 12-16).
        if abs(income - opex - noi) > 3 and abs(income + other - opex - noi) <= 3:
            below = f" ({money(income)} plus other income {money(other)})"
            income += other
    if income is None and v.get("gross_rent") is not None:
        gross = v["gross_rent"]
        vac = v.get("vacancy_loss")
        if vac is None and "vacancy_pct" in v:
            vac = gross * v["vacancy_pct"] / 100
        income = gross + other - abs(vac or Decimal(0)) - v.get("loss_to_lease", Decimal(0))
    noi_fields = ("noi", "operating_expenses", "effective_gross_income", "gross_rent",
                  "other_income", "vacancy_loss", "loss_to_lease")
    if noi is not None and opex is not None and income is not None:
        got = income - opex
        gap = abs(got - noi)
        ok = gap <= 3
        detail = (f"Income {money(income)}{below} less expenses {money(opex)} is {money(got)}; "
                  f"NOI is {money(noi)}" + ("." if ok else f" ({money(gap)} apart)."))
        out.append(Check("noi", label, "ties" if ok else "off", "ask", detail, fields=noi_fields))
    else:
        out.append(Check("noi", label, "cannot", "ask",
                         "The OM does not print income, expenses and NOI together.",
                         fields=noi_fields))

    # 2b. Rent plus other income less vacancy is the EGI (Steph 12-16). A
    # statement that prints its other income below the EGI line ties without it.
    label = "Rent and other income less vacancy equals EGI"
    egi, gross, vac = v.get("effective_gross_income"), v.get("gross_rent"), v.get("vacancy_loss")
    if vac is None and gross is not None and "vacancy_pct" in v:
        vac = gross * v["vacancy_pct"] / 100
    egi_fields = ("effective_gross_income", "gross_rent", "other_income", "vacancy_loss", "loss_to_lease")
    ltl = v.get("loss_to_lease")
    if egi is not None and gross is not None:
        got = gross + other - abs(vac or Decimal(0)) - (ltl or Decimal(0))
        ok = abs(got - egi) <= 3 or (other and abs(got - other - egi) <= 3)
        detail = (f"Rent {money(gross)}" + (f" plus other income {money(other)}" if other else "")
                  + (f" less vacancy {money(abs(vac))}" if vac else "")
                  + (f" less loss to lease {money(ltl)}" if ltl else "") + f" is {money(got)}; EGI is {money(egi)}"
                  + ("." if abs(got - egi) <= 3 else " without the other income, printed below it." if ok
                     else f" ({money(abs(got - egi))} apart)."))
        out.append(Check("egi", label, "ties" if ok else "off", "ask", detail,
                         fields=egi_fields, kinds=("income",)))
    else:
        out.append(Check("egi", label, "cannot", "ask",
                         "The OM does not print rent and EGI together.", fields=egi_fields))

    # 3. NOI over the price is the cap rate.
    label = "NOI ÷ price matches the cap rate"
    price, cap = v.get("asking_price"), v.get("cap_rate")
    if noi is not None and price and cap is not None:
        got_cap = noi / price * 100
        ok = abs(got_cap - cap) <= Decimal("0.06")
        detail = (f"{money(noi)} ÷ {money(price)} is {got_cap:.2f}%; the OM says {cap}%.")
        out.append(Check("cap_rate", label, "ties" if ok else "off", "note", detail,
                         fields=("noi", "asking_price", "cap_rate")))
    else:
        out.append(Check("cap_rate", label, "cannot", "note",
                         "The OM does not print NOI, price and cap rate together.",
                         fields=("noi", "asking_price", "cap_rate")))

    # 4. The rent roll's units add up to the unit count.
    label = "Rent roll units match the unit count"
    count = v.get("unit_count")
    counted = [u for u in units if u["count"]]
    if counted and len(counted) == len(units) and count is not None:
        n = sum(u["count"] for u in units)
        ok = n == int(count)
        detail = (f"The rent roll lists {n} units; the OM says {int(count)}."
                  + ("" if ok else " The deal uses the rent roll."))
        out.append(Check("units", label, "ties" if ok else "off", "note", detail,
                         fields=("unit_count",), kinds=("unit",)))
    else:
        out.append(Check("units", label, "cannot", "note",
                         "No rent roll with unit counts." if count is not None or not units
                         else "No unit count.", fields=("unit_count",), kinds=("unit",)))

    # 5. The rent roll times twelve is the gross rent. A rent roll whose rents
    # carry RUBS and other income ties to rent plus other income (Steph 12-14;
    # om_rent then takes those out of the unit rents). Units with no current
    # rent are left out of the sum. A gap left over becomes a line of its own
    # (Steph 12-23, om_rent.rent_gap; ``note_rent_gap`` says so here).
    label = "Rent roll × 12 matches gross rent"
    gross = v.get("gross_rent")
    rented = [u for u in units if _printed(u) is not None]
    if counted and len(counted) == len(units) and rented and gross:
        from app.services.om_rent import range_factor  # noqa: PLC0415

        year = sum((Decimal(str(_printed(u))) * u["count"] for u in rented), Decimal(0)) * 12
        tol = gross * Decimal("0.005")
        blank = len(units) - len(rented)
        left = f" ({blank} unit type{'s' if blank > 1 else ''} with no current rent left out)" if blank else ""
        if abs(year - gross) <= tol:
            out.append(Check("rent_roll", label, "ties", "note",
                             f"The rent roll comes to {money(year)} a year{left}; gross rent is "
                             f"{money(gross)}.", fields=("gross_rent",), kinds=("unit",)))
        elif ltl and abs(year - (gross - ltl)) <= tol:
            out.append(Check("rent_roll", label, "ties", "note",
                             f"The rent roll comes to {money(year)} a year{left}; gross rent "
                             f"{money(gross)} less loss to lease {money(ltl)} is {money(gross - ltl)}.",
                             fields=("gross_rent", "loss_to_lease"), kinds=("unit",)))
        elif other and abs(year - (gross + other)) <= max(tol, Decimal(50)):
            out.append(Check("rent_roll", label, "ties", "note",
                             f"The rent roll comes to {money(year)} a year{left}: gross rent "
                             f"{money(gross)} plus other income {money(other)}, so its rents "
                             "include RUBS and other income. The deal's unit rents are lowered "
                             "to the statement's rent.", fields=("gross_rent",), kinds=("unit",)))
        elif not blank and range_factor(fields, lines) is not None:
            out.append(Check("rent_roll", label, "ties", "note",
                             f"The rent roll prints rents as ranges; their middles come to "
                             f"{money(year)} a year. The deal splits gross rent {money(gross)} "
                             "over the unit types so they add up to it.",
                             fields=("gross_rent",), kinds=("unit",)))
        elif blank and _vacant_fill(units, rented, gross, year):
            each = _vacant_fill(units, rented, gross, year)
            n_blank = sum(u["count"] for u in units if _printed(u) is None)
            out.append(Check("rent_roll", label, "ties", "note",
                             f"The rent roll comes to {money(year)} a year for the units with rent; "
                             f"gross rent {money(gross)} leaves {money(each)} a month for each of the "
                             f"{n_blank} units with no current rent, in line with the others.",
                             fields=("gross_rent",), kinds=("unit",)))
        else:
            out.append(Check("rent_roll", label, "off", "note",
                             f"The rent roll comes to {money(year)} a year{left}; gross rent is "
                             f"{money(gross)}" + (f" less loss to lease {money(ltl)}" if ltl else "")
                             + ". The deal's rent lines come from the rent roll.",
                             fields=("gross_rent", "loss_to_lease"), kinds=("unit",)))
    else:
        out.append(Check("rent_roll", label, "cannot", "note",
                         "No rent roll with unit counts, or no gross rent.",
                         fields=("gross_rent",), kinds=("unit",)))
    return out


#: What a full deal needs from the OM, with the plain name used in the summary.
NEEDED: tuple[tuple[str, str], ...] = (
    ("asking_price", "Asking price"),
    ("unit_count", "Unit count"),
    ("gross_rent", "Gross rent"),
    ("operating_expenses", "Total operating expenses"),
    ("noi", "NOI"),
)


def missing(fields: Sequence[Any], lines: Sequence[Any]) -> list[str]:
    """What the deal needs that the reading did not find."""
    have = {f.key for f in fields if f.printed}
    out = [label for key, label in NEEDED if key not in have]
    if not _lines(lines, "unit"):
        out.append("Rent roll")
    expenses = _lines(lines, "expense")
    if not expenses:
        out.append("Expense lines")
    else:
        cats = {e["category"] for e in expenses}
        if "Real Estate Taxes" not in cats:
            out.append("Property taxes")
        if "Insurance" not in cats:
            out.append("Insurance")
    return out


#: The checks of a set's own statement (268 slice 3). Another set of numbers
#: than the current one (a T-12, a pro forma) shares the rent roll, so the
#: rent roll checks are model 1's alone: a pro forma's rent is not the
#: rent roll's by design, and the deal fits the units to it.
STATEMENT_CHECKS: tuple[str, ...] = ("expenses", "noi", "egi", "cap_rate")


def report(fields: Sequence[Any], lines: Sequence[Any], *, second_look: bool = False,
           before: Sequence[Check] = (), statement_only: bool = False) -> CheckReport:
    """Run the checks; a check that was off ``before`` and ties now is marked fixed.

    ``statement_only``: only the statement's own ties (``STATEMENT_CHECKS``),
    for a set of numbers other than the current one.
    """
    checks = run_checks(fields, lines)
    if statement_only:
        checks = [c for c in checks if c.key in STATEMENT_CHECKS]
    was_off = {c.key for c in before if c.outcome == "off"}
    for c in checks:
        if c.outcome == "ties" and c.key in was_off:
            c.fixed = True
    return CheckReport(checks=checks, second_look=second_look, missing=missing(fields, lines))


def summarize(stored: dict[str, Any] | None) -> dict[str, Any] | None:
    """A stored report (``CheckReport.as_dict``) with its head-line counts.

    Used by the review page and the ready email, so both say the same thing.
    """
    if not stored:
        return None
    checks = list(stored.get("checks") or [])
    ran = [c for c in checks if c.get("outcome") != "cannot"]
    tied = sum(1 for c in ran if c.get("outcome") == "ties")
    off = [c for c in ran if c.get("outcome") == "off"]
    missing = list(stored.get("missing") or [])
    return {
        "checks": checks,
        "run": len(ran),
        "tied": tied,
        "asks": [c for c in off if c.get("severity") == "ask"],
        "notes": [c for c in off if c.get("severity") != "ask"],
        "missing": missing,
        "second_look": bool(stored.get("second_look")),
        "complete": bool(ran) and tied == len(ran) and not missing,
    }


def note_rent_gap(checks: Sequence[Check], said: str) -> None:
    """The rent roll check, once the rent difference is a line of its own
    (Steph 12-23, ``om_rent.rent_gap``): no longer a gap, it says what was done."""
    for c in checks:
        if c.key != "rent_roll" or not said:
            continue
        if c.outcome == "off":
            c.outcome, c.detail = "ties", said
        elif c.outcome == "ties":
            c.detail = f"{c.detail} {said}"


def off_checks(checks: Sequence[Check]) -> list[Check]:
    return [c for c in checks if c.outcome == "off"]
