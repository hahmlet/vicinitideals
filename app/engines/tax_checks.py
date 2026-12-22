"""Warnings for the federal tax rules on tax-exempt 501(c)(3) housing bonds
(FOLLOWUPS 285 slice 10, outline area 12).

Flags, never stops: nothing here sizes a loan or moves a dollar. Bond counsel
decides whether bonds are tax exempt; these checks keep a model from showing a
structure counsel would reject without saying so. The rules are summarised in
``freddie-ce-bible/04-501c3-tax-rules.md``.

They run on a deal with at least one loan marked ``tax_status:
"tax_exempt"`` and are stored on the first such loan, ``source
["tax_check_result"]`` (the cash flow engine does the reading and writing;
this module is settings and arithmetic only). The checks:

* **Costs of issuance** (IRC 147(g)): tax-exempt bonds may pay costs of
  issuance up to 2% of their proceeds. A loan here has one financing-cost
  figure (its "Total Finance Costs" line), so that whole figure is measured.
  What is over 2% has to be paid with other money (taxable debt, equity,
  grants): the check passes when the deal has that much of it.
* **Good use** (IRC 145(a)): at least 95% of the tax-exempt proceeds must go
  to the charity's own purpose. Costs of issuance paid from them count
  against the 5%, with any costs typed as private use (space let to a
  business, for instance). What is over 5% has to be paid with other money.
* **Residential rental** (IRC 145(d)), property by property: bonds may not
  buy existing rental housing unless it is first used under this issue (new
  construction), substantially rehabilitated, or set aside for low-income
  residents under IRC 142(d): 20% of the homes at 50% of area median income
  or 40% at 60%.
* **Earnings on bond money** (IRC 148): money held from the bonds (a reserve,
  the construction fund) should not earn more than the bonds' own yield;
  what it earns above that is owed back.

Typed facts sit on a tax-exempt loan, ``source["tax_checks"]``:

    {"private_use_amount": 250000}   # costs that are not the charity's own use
    {"set_aside": "40_60"}           # what the regulatory agreement commits to
                                     # ("20_50" or "40_60"), every property

No tax-exempt loan: no result, and nothing else changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0")
HUNDRED = Decimal("100")

#: IRC 147(g): costs of issuance payable from tax-exempt proceeds.
ISSUANCE_COST_MAX_PCT = Decimal("2")
#: IRC 145(a)(2): private use of a qualified 501(c)(3) bond's proceeds.
PRIVATE_USE_MAX_PCT = Decimal("5")
#: IRC 142(d)(1): the two set-asides, as (key, share of homes %, income limit % of AMI).
SET_ASIDES: tuple[tuple[str, Decimal, Decimal], ...] = (
    ("20_50", Decimal("20"), Decimal("50")),
    ("40_60", Decimal("40"), Decimal("60")),
)
SET_ASIDE_WORDS = {
    "20_50": "20% of the homes at 50% of area median income",
    "40_60": "40% of the homes at 60% of area median income",
}
RESULT_KEY = "tax_check_result"
SETTINGS_KEY = "tax_checks"


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _dollars(value: Decimal) -> str:
    return str(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _pct(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _money(value: Decimal) -> str:
    return f"${value.quantize(Decimal('1'), rounding=ROUND_HALF_UP):,}"


def _has(other: Decimal, need: Decimal) -> str:
    """How the deal's other money compares with what a check needs of it."""
    if need <= other:
        return f"the deal has {_money(other)} of it."
    return f"the deal has only {_money(other)} of it." if other > ZERO else "the deal has none."


@dataclass(frozen=True)
class TaxFacts:
    """What someone typed about the deal that the app cannot see."""

    private_use_amount: Decimal = ZERO
    set_aside: str | None = None

    def as_dict(self) -> dict:
        out: dict = {}
        if self.private_use_amount > ZERO:
            out["private_use_amount"] = float(self.private_use_amount)
        if self.set_aside:
            out["set_aside"] = self.set_aside
        return out


def read_tax_facts(source: dict | None) -> TaxFacts:
    """Read ``source["tax_checks"]``; the defaults when nothing usable is set."""
    raw = (source or {}).get(SETTINGS_KEY)
    if not isinstance(raw, dict):
        return TaxFacts()
    amount = _dec(raw.get("private_use_amount"))
    set_aside = str(raw.get("set_aside") or "")
    return TaxFacts(
        private_use_amount=amount if amount is not None and amount > ZERO else ZERO,
        set_aside=set_aside if set_aside in SET_ASIDE_WORDS else None,
    )


@dataclass(frozen=True)
class PropertyFacts:
    """One property, as the residential rental rule sees it."""

    name: str
    new_construction: bool = False
    acquisition: Decimal = ZERO          # what was paid for the property
    construction: Decimal = ZERO         # hard costs of the work on it
    units: int = 0
    restricted_units: int = 0            # homes an affordable plan restricts
    restricted_ami_pct: Decimal | None = None   # at this share of area median income
    #: Of those, homes that count only once their rents are cut to the
    #: program's limits, which the cash flow does not do (the exemption plan
    #: is off): a soft flag in the note, the verdict is unchanged (FOLLOWUPS 321).
    uncut_units: int = 0
    #: The city when no exemption program is known there (no home can count).
    outside_program: str | None = None


def _set_aside_met(units: int, restricted: int, ami_pct: Decimal | None) -> str | None:
    """The 142(d) set-aside an affordable plan meets (the 20% one first), or None."""
    if units <= 0 or restricted <= 0 or ami_pct is None:
        return None
    share = Decimal(restricted) * HUNDRED / Decimal(units)
    for key, need, limit in SET_ASIDES:
        if ami_pct <= limit and share >= need:
            return key
    return None


def _property_check(p: PropertyFacts, typed_set_aside: str | None) -> dict:
    out: dict = {"property": p.name, "units": p.units, "restricted_units": p.restricted_units,
                 "restricted_ami_pct": float(p.restricted_ami_pct) if p.restricted_ami_pct is not None else None}
    if p.new_construction:
        return {**out, "ok": True, "basis": "first_use",
                "note": "New construction: first used under these bonds."}
    if p.acquisition > ZERO and p.construction > p.acquisition:
        return {**out, "ok": True, "basis": "substantial_rehabilitation", "note": (
            f"The work on it ({_money(p.construction)}) costs more than the property did "
            f"({_money(p.acquisition)}): substantially rehabilitated or newly built, if the work "
            "starts within two years of buying it.")}
    if p.acquisition <= ZERO and p.construction > ZERO:
        return {**out, "ok": True, "basis": "first_use",
                "note": "Nothing is paid for an existing building: first used under these bonds."}
    met = _set_aside_met(p.units, p.restricted_units, p.restricted_ami_pct)
    uncut = min(max(p.uncut_units, 0), p.restricted_units)
    if met is not None and uncut and _set_aside_met(
            p.units, p.restricted_units - uncut, p.restricted_ami_pct) is None:
        # The set-aside rests on rent cuts the cash flow does not make.
        return {**out, "ok": True, "basis": f"set_aside_{met}", "rents_not_cut": uncut, "note": (
            f"{p.restricted_units} of {p.units} homes would be restricted at "
            f"{p.restricted_ami_pct:g}% of area median income, which meets {SET_ASIDE_WORDS[met]}, "
            f"but {uncut} of them count only once their rents are cut to the program's limits. "
            "The tax exemption plan is off, so the cash flow keeps their current rents: this "
            "check passes on rents the model does not charge. Turn the plan on, or state the "
            "set-aside the regulatory agreement commits to on this loan.")}
    if met is not None:
        return {**out, "ok": True, "basis": f"set_aside_{met}", "note": (
            f"{p.restricted_units} of {p.units} homes are restricted at "
            f"{p.restricted_ami_pct:g}% of area median income: meets {SET_ASIDE_WORDS[met]}.")}
    if typed_set_aside:
        return {**out, "ok": True, "basis": f"typed_{typed_set_aside}", "note": (
            f"Stated on the loan: the property is set aside as {SET_ASIDE_WORDS[typed_set_aside]}.")}
    shown = (
        f"the deal shows {p.restricted_units} of {p.units} at {p.restricted_ami_pct:g}%"
        if p.units > 0 and p.restricted_units > 0 and p.restricted_ami_pct is not None
        else "the deal shows none"
    )
    if p.outside_program and p.restricted_units <= 0:
        shown += (f" (no tax exemption program is known in {p.outside_program}, so no home "
                  "counts as set aside under one)")
    return {**out, "ok": False, "basis": None, "note": (
        "Existing rental housing bought with tax-exempt bonds must be set aside for low-income "
        f"residents: {SET_ASIDE_WORDS['20_50']} or {SET_ASIDE_WORDS['40_60']}; {shown}.")}


def run_tax_checks(
    *,
    facts: TaxFacts,
    tax_exempt_proceeds: Decimal,
    issuance_costs: Decimal,
    other_money: Decimal,
    properties: list[PropertyFacts],
    earning_rates: list[tuple[str, Decimal]] | None = None,
    bond_yield_pct: Decimal | None = None,
) -> dict | None:
    """The result stored on the loan, or None with no tax-exempt proceeds.

    ``tax_exempt_proceeds`` = what the tax-exempt loans raise (their amounts
    less any issue discount); ``issuance_costs`` = their financing costs;
    ``other_money`` = every other source of cash (taxable loans, equity,
    grants; not a deferred fee, which is a cost left unpaid);
    ``earning_rates`` = (what earns it, % a year) for bond money held;
    ``bond_yield_pct`` = the tax-exempt bonds' own yield, when known.
    """
    if tax_exempt_proceeds <= ZERO:
        return None
    other = max(ZERO, other_money)
    checks: list[dict] = []

    allowed = tax_exempt_proceeds * ISSUANCE_COST_MAX_PCT / HUNDRED
    over = max(ZERO, issuance_costs - allowed)
    checks.append({
        "key": "issuance_costs",
        "label": "Costs of issuance paid from tax-exempt bonds",
        "amount": _dollars(issuance_costs),
        "pct": _pct(issuance_costs * HUNDRED / tax_exempt_proceeds),
        "max_pct": float(ISSUANCE_COST_MAX_PCT),
        "allowed": _dollars(allowed),
        "over": _dollars(over),
        "ok": over <= other,
        "note": (
            "Within the 2% the tax-exempt bonds may pay." if over <= ZERO else
            f"{_money(over)} is over the 2% the tax-exempt bonds may pay and needs other money; "
            + _has(other, over)
        ),
    })

    bad = issuance_costs + facts.private_use_amount
    allowed_bad = tax_exempt_proceeds * PRIVATE_USE_MAX_PCT / HUNDRED
    over_bad = max(ZERO, bad - allowed_bad)
    checks.append({
        "key": "good_use",
        "label": "Tax-exempt bond money not used for the charity's own purpose",
        "amount": _dollars(bad),
        "private_use_amount": _dollars(facts.private_use_amount),
        "pct": _pct(bad * HUNDRED / tax_exempt_proceeds),
        "max_pct": float(PRIVATE_USE_MAX_PCT),
        "allowed": _dollars(allowed_bad),
        "over": _dollars(over_bad),
        "ok": over_bad <= other,
        "note": (
            "Costs of issuance"
            + (f" and {_money(facts.private_use_amount)} typed as private use" if facts.private_use_amount > ZERO else "")
            + (": within the 5% allowed." if over_bad <= ZERO else
               f": {_money(over_bad)} over the 5% allowed, to be paid with other money; "
               + _has(other, over_bad))
        ),
    })

    by_property = [_property_check(p, facts.set_aside) for p in properties]
    if by_property:
        failing = [p["property"] for p in by_property if p["ok"] is False]
        uncut = [p["property"] for p in by_property if p.get("rents_not_cut")]
        if failing:
            # FOLLOWUPS 321 (S7): it said only "Not shown for: <name>."
            note = (
                f"Not met for {', '.join(failing)}: tax-exempt bonds may buy existing rental "
                "housing only when it is substantially rehabilitated (the work costs more than "
                "the property did) or set aside for low-income residents "
                f"({SET_ASIDE_WORDS['20_50']}, or {SET_ASIDE_WORDS['40_60']}), and the deal shows "
                "neither. If the regulatory agreement sets homes aside, choose it under \"Homes set "
                "aside for low-income residents\" on this loan.")
        else:
            note = "Every property is new, substantially rehabilitated or set aside."
            if uncut:
                note += (f" For {', '.join(uncut)} that rests on rent cuts the cash flow does not "
                         "make: see below.")
        checks.append({
            "key": "residential_rental",
            "label": "Existing rental housing is set aside for low-income residents",
            "ok": not failing,
            "note": note,
        })

    rates = [(label, rate) for label, rate in (earning_rates or []) if rate > ZERO]
    if rates:
        highest = max(rate for _label, rate in rates)
        above = [label for label, rate in rates if bond_yield_pct is not None and rate > bond_yield_pct]
        checks.append({
            "key": "earnings",
            "label": "Earnings on bond money held",
            "pct": _pct(highest),
            "max_pct": _pct(bond_yield_pct) if bond_yield_pct is not None else None,
            "ok": None if bond_yield_pct is None else not above,
            "note": (
                "The bonds' yield is not worked out for this deal, so this cannot be checked."
                if bond_yield_pct is None else
                "Nothing held earns more than the bonds' yield." if not above else
                "Earns more than the bonds' yield (" + ", ".join(above)
                + "): what is earned above it is owed back to the Treasury."
            ),
        })

    verdicts = [c["ok"] for c in checks if c["ok"] is not None]
    return {
        "tax_exempt_proceeds": _dollars(tax_exempt_proceeds),
        "other_money": _dollars(other),
        "checks": checks,
        "properties": by_property,
        "warnings": sum(1 for v in verdicts if v is False),
        "passes": all(verdicts) if verdicts else None,
    }
