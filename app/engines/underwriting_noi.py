"""A lender's own NOI for sizing a loan (FOLLOWUPS 285 slice 2).

A lender sizes on its underwriting of the property, not the sponsor's pro
forma: it floors vacancy and the management fee, takes a replacement reserve
per unit, and may carry property tax at a figure of its own. Those settings
live on the loan, ``CapitalModule.source["underwriting"]``:

    {
      "vacancy_floor_pct": 5,              # of potential rent
      "management_fee_floor_pct": 3,       # of underwritten income
      "replacement_reserve_per_unit": 300, # dollars a unit a year
      "property_tax_annual": 185000,       # the lender's figure, replaces the deal's
      "other_deduction_annual": 0,         # any other haircut (positive lowers NOI)
      "noi_override_annual": null          # the lender's NOI itself; replaces the lot
    }

Every key is optional; no block (or nothing set) is today's behaviour, and the
loan is sized on the deal's NOI as before. The underwritten NOI is used ONLY
to size and test that loan. The deal's cash flow, returns and reported NOI
keep the pro forma figure.

All figures are a stabilized year in today's dollars. Nothing here is
specific to one lender.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")

_KEYS = (
    "vacancy_floor_pct", "management_fee_floor_pct", "replacement_reserve_per_unit",
    "property_tax_annual", "other_deduction_annual", "noi_override_annual",
)


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except Exception:
        return None
    return d if d.is_finite() else None


@dataclass(frozen=True)
class UnderwritingTerms:
    vacancy_floor_pct: Decimal | None = None
    management_fee_floor_pct: Decimal | None = None
    replacement_reserve_per_unit: Decimal | None = None
    property_tax_annual: Decimal | None = None
    other_deduction_annual: Decimal | None = None
    noi_override_annual: Decimal | None = None

    @property
    def is_default(self) -> bool:
        return self == UnderwritingTerms()

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        return {k: float(getattr(self, k)) for k in _KEYS if getattr(self, k) is not None}


def terms_from_source(source: dict | None) -> UnderwritingTerms | None:
    """Read ``source["underwriting"]``; None when nothing usable is set."""
    raw = (source or {}).get("underwriting")
    if not isinstance(raw, dict):
        return None

    def pct(key: str) -> Decimal | None:
        v = _dec(raw.get(key))
        return v if v is not None and ZERO < v < HUNDRED else None

    def positive(key: str) -> Decimal | None:
        v = _dec(raw.get(key))
        return v if v is not None and v > ZERO else None

    tax = _dec(raw.get("property_tax_annual"))
    other = _dec(raw.get("other_deduction_annual"))
    terms = UnderwritingTerms(
        vacancy_floor_pct=pct("vacancy_floor_pct"),
        management_fee_floor_pct=pct("management_fee_floor_pct"),
        replacement_reserve_per_unit=positive("replacement_reserve_per_unit"),
        property_tax_annual=tax if tax is not None and tax >= ZERO else None,
        other_deduction_annual=other if other else None,
        noi_override_annual=positive("noi_override_annual"),
    )
    return None if terms.is_default else terms


@dataclass(frozen=True)
class DealFigures:
    """The deal's own stabilized-year figures the adjustments are measured
    against (annual, today's dollars)."""

    rent_potential: Decimal = ZERO     # rental streams at full occupancy
    rent_collected: Decimal = ZERO     # after vacancy, bad debt and concessions
    other_income: Decimal = ZERO       # non-rent streams, as collected
    management: Decimal = ZERO         # the deal's management fee lines
    reserve_in_noi: Decimal = ZERO     # replacement reserve already taken out of the NOI given
    property_tax: Decimal = ZERO       # the deal's property tax lines
    units: Decimal = ZERO


def underwrite(pro_forma_noi: Decimal, terms: UnderwritingTerms, deal: DealFigures) -> dict:
    """The bridge from the deal's NOI to the lender's.

    Returns ``{"pro_forma_noi", "rows": [{"label", "amount"}], "underwritten_noi",
    "adjustment_annual"}``; amounts are signed (negative lowers NOI) and whole
    cents. A floor only ever lowers NOI; the lender's tax figure replaces the
    deal's either way.
    """
    rows: list[tuple[str, Decimal]] = []
    if terms.noi_override_annual is not None:
        rows.append(("Lender's own NOI used instead", terms.noi_override_annual - pro_forma_noi))
    else:
        vacancy_extra = ZERO
        if terms.vacancy_floor_pct is not None and deal.rent_potential > ZERO:
            required = deal.rent_potential * terms.vacancy_floor_pct / HUNDRED
            vacancy_extra = max(ZERO, required - (deal.rent_potential - deal.rent_collected))
            if vacancy_extra > ZERO:
                rows.append((f"Vacancy raised to {_trim(terms.vacancy_floor_pct)}% of rent", -vacancy_extra))
        if terms.management_fee_floor_pct is not None:
            income = deal.rent_collected - vacancy_extra + deal.other_income
            extra = max(ZERO, income * terms.management_fee_floor_pct / HUNDRED - deal.management)
            if extra > ZERO:
                rows.append((
                    f"Management fee raised to {_trim(terms.management_fee_floor_pct)}% of income", -extra,
                ))
        if terms.replacement_reserve_per_unit is not None and deal.units > ZERO:
            extra = max(ZERO, terms.replacement_reserve_per_unit * deal.units - deal.reserve_in_noi)
            if extra > ZERO:
                rows.append((
                    f"Replacement reserve at ${_trim(terms.replacement_reserve_per_unit)} a unit", -extra,
                ))
        if terms.property_tax_annual is not None:
            change = terms.property_tax_annual - deal.property_tax
            if change != ZERO:
                rows.append(("Property tax at the lender's figure", -change))
        if terms.other_deduction_annual:
            rows.append(("Other lender adjustment", -terms.other_deduction_annual))
    cents = Decimal("0.01")
    rows = [(label, amount.quantize(cents)) for label, amount in rows]
    adjustment = sum((a for _l, a in rows), ZERO)
    return {
        "pro_forma_noi": float(pro_forma_noi.quantize(cents)),
        "rows": [{"label": label, "amount": float(amount)} for label, amount in rows],
        "underwritten_noi": float((pro_forma_noi + adjustment).quantize(cents)),
        "adjustment_annual": float(adjustment),
    }


def _trim(value: Decimal) -> str:
    """4.50 -> '4.5', 300.00 -> '300'."""
    text = format(value.normalize(), "f")
    return text if "." not in text else text.rstrip("0").rstrip(".")
