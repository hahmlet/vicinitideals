"""Form-save logic for CapitalModule rows (Sources panel)."""
from __future__ import annotations

import uuid as _uuid_mod
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.dev_fee import BASIS_BUCKET_KEYS
from app.models.capital import CapitalModule, DrawSource, WaterfallTier  # noqa: F401
from app.models.deal import OperationalInputs, UseLine
from app.models.project import Project
from app.utils.form_helpers import _fd, _fi

# active_phase_start → milestone key that ends the phase window. Used to
# derive the deprecated `active_phase_end` server-side from the Exit Vehicle.
# Keys must stay within app.schemas.vocab.ACTIVE_PHASE_KEYS (contract-tested).
_APS_TO_MS = {
    "acquisition": "close", "close": "close",
    "pre_construction": "pre_development",
    "construction": "construction",
    "lease_up": "operation_lease_up", "operation_lease_up": "operation_lease_up",
    "stabilized": "operation_stabilized", "operation_stabilized": "operation_stabilized",
    "exit": "divestment", "divestment": "divestment",
}


_COVERAGE_KEYS = (
    "dscr_test", "dscr_test_from_year", "dscr_test_to_year",
    "counts_in_coverage", "par_round_to",
)


def parse_coverage_form(form) -> dict:
    """Coverage test + par rounding fields from the debt drawer (250 C).

    Defaults (stabilized test, counts in coverage, no rounding) store nothing.
    """
    out: dict = {}
    if (form.get("source_dscr_test") or "").strip() == "every_year":
        out["dscr_test"] = "every_year"
        for key in ("dscr_test_from_year", "dscr_test_to_year"):
            n = _fi(form.get(f"source_{key}"), 0)
            if n and 0 < n <= 100:
                out[key] = n
    if form.get("source_counts_in_coverage") not in ("1", "on", "true"):
        out["counts_in_coverage"] = False
    step = _fd(form.get("source_par_round_to"))
    if step is not None and Decimal(str(step)) > 0:
        out["par_round_to"] = float(step)
    return out


def parse_leftover_cash_form(form) -> dict | None:
    """``source.leftover_cash`` from the drawer (250 D); None = the loan pays
    on its schedule (the default)."""
    if (form.get("source_payment_type") or "").strip() != "leftover_cash":
        return None
    out: dict = {}
    share = _fd(form.get("source_leftover_share_pct"))
    if share is not None and Decimal("0") <= Decimal(str(share)) < Decimal("100"):
        out["share_pct"] = float(share)
    if form.get("source_leftover_compounds") in ("1", "on", "true"):
        out["compounds"] = True
    # Junior bond terms (FOLLOWUPS 285): each absent = the plain rules.
    if (form.get("source_leftover_share_of") or "").strip() == "pool":
        out["share_of"] = "pool"
    if form.get("source_leftover_interest_only") in ("1", "on", "true"):
        out["pays"] = "interest"
    if form.get("source_leftover_lapses") in ("1", "on", "true"):
        out["cumulative"] = False
    # Several fees behind the loan, in order (FOLLOWUPS 401): a list once
    # there is more than one.
    fees = [f for f in (_parse_leftover_fee(form, prefix)
                        for prefix in ("source_leftover_fee", *LEFTOVER_MORE_FEE_PREFIXES)) if f]
    if fees:
        out["fee_after"] = fees[0] if len(fees) == 1 else fees
    out.update(_parse_junior_rules(form))
    return out


#: The drawer's rows for a second and third fee behind a junior loan.
LEFTOVER_MORE_FEE_PREFIXES = ("source_leftover_fee2", "source_leftover_fee3")


def _money(form, name: str):
    return _fd(str(form.get(name) or "").replace(",", "").replace("$", "").strip())


def _ticked(form, name: str) -> bool:
    return form.get(name) in ("1", "on", "true")


def _parse_junior_rules(form) -> dict:
    """The junior papers' rules from the drawer (FOLLOWUPS 401): a deposit
    ahead of the loan, a target paydown schedule, a current-pay rate,
    overdue interest at a spread, redemption from surplus, reserves held.
    Blank boxes store nothing; each is read back by the engine's reader."""
    from app.engines.equity_flows import held_reserves, leftover_fee, target_schedule

    out: dict = {}
    raw_dep = {
        "label": str(form.get("source_leftover_deposit_label") or "").strip(),
        "annual_amount": _money(form, "source_leftover_deposit_amount"),
        "growth_pct": _money(form, "source_leftover_deposit_growth_pct"),
        "cumulative": _ticked(form, "source_leftover_deposit_cumulative"),
    }
    dep = leftover_fee(raw_dep, "Deposit")
    if dep is not None and dep.annual_amount > 0:
        out["deposit_before"] = {"label": dep.label, "annual_amount": float(dep.annual_amount)}
        if dep.growth > 0:
            out["deposit_before"]["growth_pct"] = float(dep.growth * 100)
        if dep.cumulative:
            out["deposit_before"]["cumulative"] = True
    text = str(form.get("source_leftover_target_balances") or "")
    balances = [float(b) for b in (_fd(x) for x in _balance_tokens(text)) if b is not None]
    if balances:
        every = _fi(form.get("source_leftover_target_every_months"), 6) or 6
        first = _fi(form.get("source_leftover_target_first_month"), every) or every
        raw_t = {"every_months": every, "first_month": first, "balances": balances}
        if target_schedule(raw_t) is not None:
            out["target_balances"] = raw_t
    for key, hi in (("current_rate_pct", 100), ("overdue_spread_pct", 25)):
        v = _fd(form.get(f"source_leftover_{key}"))
        if v is not None and 0 <= Decimal(str(v)) <= hi:
            out[key] = float(v)
    if _ticked(form, "source_leftover_surplus"):
        out["redeemed_from_surplus"] = True
    raw_r = {
        "amount": _money(form, "source_leftover_reserves_amount"),
        "earnings_rate_pct": _fd(form.get("source_leftover_reserves_rate_pct")),
        "released_at_payoff": _ticked(form, "source_leftover_reserves_released"),
        "counts_in_senior_coverage": _ticked(form, "source_leftover_reserves_in_coverage"),
    }
    held = held_reserves({"leftover_cash": {"reserves": raw_r}})
    if held is not None:
        out["reserves"] = {"amount": float(held.amount)}
        if held.earnings_rate > 0:
            out["reserves"]["earnings_rate_pct"] = float(held.earnings_rate * 100)
        if held.released_at_payoff:
            out["reserves"]["released_at_payoff"] = True
        if held.counts_in_coverage:
            out["reserves"]["counts_in_senior_coverage"] = True
    return out


def _balance_tokens(text: str) -> list[str]:
    """Figures typed one per line, or separated by spaces, semicolons or
    commas; a comma inside a figure ("15,250,000") groups thousands."""
    import re

    out: list[str] = []
    for token in text.replace("$", "").replace(";", " ").split():
        token = token.strip(",")
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", token):
            out.append(token.replace(",", ""))
        else:
            out.extend(t for t in token.split(",") if t)
    return out


def _parse_leftover_fee(form, prefix: str = "source_leftover_fee") -> dict:
    """``leftover_cash.fee_after`` from the drawer; {} without an amount.
    Normalised by the engine's own reader so the two never disagree.
    ``prefix`` names the row (the first fee, or a second or third)."""
    from app.engines.equity_flows import leftover_fee

    def number(name: str):
        return _money(form, f"{prefix}_{name}")

    raw: dict = {
        "label": str(form.get(f"{prefix}_label") or "").strip(),
        "annual_amount": number("amount"),
        "growth_pct": number("growth_pct"),
        "growth_years": number("growth_years"),
        "cumulative": _ticked(form, f"{prefix}_cumulative"),
        "revenue_pct": number("revenue_pct"),
        # FOLLOWUPS 405b: paid from the owner's part; steps each January 1.
        "from_owner_share": _ticked(form, f"{prefix}_owner_share"),
        "steps_on": "calendar_year" if _ticked(form, f"{prefix}_calendar_steps") else None,
    }
    fee = leftover_fee(raw)
    if fee is None:
        return {}
    out: dict = {"label": fee.label, "annual_amount": float(fee.annual_amount)}
    if fee.revenue_share > 0:
        out["revenue_pct"] = float(fee.revenue_share * 100)
    if fee.growth > 0:
        out["growth_pct"] = float(fee.growth * 100)
    if fee.growth_years is not None:
        out["growth_years"] = fee.growth_years
    if fee.cumulative:
        out["cumulative"] = True
    if fee.from_owner_share:
        out["from_owner_share"] = True
    if fee.calendar_steps:
        out["steps_on"] = "calendar_year"
    # Counted in the sponsor earnings table (app/engines/sponsor_earnings.py).
    if _ticked(form, f"{prefix}_to_sponsor"):
        out["to_sponsor"] = True
    return out


def parse_fund_caps_form(form) -> list[dict]:
    """``source.fund_caps`` from the drawer (250 F): one cost group and the
    most this loan may fund of it, as % of the loan. [] = no limit."""
    from app.engines.dev_fee import BASIS_BUCKET_KEYS

    group = (form.get("source_fund_cap_group") or "").strip()
    pct = _fd(form.get("source_fund_cap_pct"))
    if group not in BASIS_BUCKET_KEYS or pct is None:
        return []
    if not (Decimal("0") <= Decimal(str(pct)) < Decimal("100")):
        return []
    return [{"buckets": [group], "max_pct": float(pct)}]


#: Fee rows the debt drawer offers (FOLLOWUPS 285).
ANNUAL_FEE_ROWS = 5


def parse_annual_fees_form(form) -> list[dict]:
    """``source.annual_fees`` from the drawer (FOLLOWUPS 285): yearly fees
    charged on the loan's balance. A row without a rate is dropped, unless it
    has an "at least" amount: then it is a flat yearly fee (rate 0). [] = none.
    Normalised by the engine's own reader so the two never disagree."""
    from app.engines.loan_fees import fees_from_source

    rows = []
    for i in range(ANNUAL_FEE_ROWS):
        rate = _fd(form.get(f"source_fee_rate_{i}"))
        floor = _fd(str(form.get(f"source_fee_min_{i}") or "").replace("$", ""))
        if rate is None and floor is not None:
            rate = Decimal("0")  # a flat yearly fee (FOLLOWUPS 316)
        if rate is None:
            continue
        rows.append({
            "label": str(form.get(f"source_fee_label_{i}") or "").strip(),
            "rate_pct": float(rate),
            "basis": (form.get(f"source_fee_basis_{i}") or "outstanding").strip(),
            "counts_in_coverage": form.get(f"source_fee_counts_{i}") in ("1", "on", "true"),
            "applies": (form.get(f"source_fee_applies_{i}") or "always").strip(),
            "min_annual": floor,
            "max_annual": _fd(str(form.get(f"source_fee_max_{i}") or "").replace("$", "")),
        })
    return [
        {"label": f.label, "rate_pct": float(f.rate_pct), "basis": f.basis,
         "counts_in_coverage": f.counts_in_coverage,
         # Stored only when the fee has its own start or end (a loan that converts).
         **({"applies": f.applies} if f.applies != "always" else {}),
         # And only when it has a yearly dollar floor or cap (FOLLOWUPS 309).
         **({"min_annual": float(f.min_annual)} if f.min_annual is not None else {}),
         **({"max_annual": float(f.max_annual)} if f.max_annual is not None else {})}
        for f in fees_from_source({"annual_fees": rows})
    ]


_UNDERWRITING_FIELDS = (
    "vacancy_floor_pct", "management_fee_floor_pct", "replacement_reserve_per_unit",
    "property_tax_annual", "other_deduction_annual", "noi_override_annual",
)


def parse_underwriting_form(form) -> dict:
    """``source.underwriting`` from the drawer (FOLLOWUPS 285): the lender's
    own NOI settings. Blank boxes store nothing; {} = size on the deal's NOI.
    Normalised by the engine's own reader so the two never disagree."""
    from app.engines.underwriting_noi import terms_from_source

    raw = {}
    for key in _UNDERWRITING_FIELDS:
        value = _fd(str(form.get(f"source_uw_{key}") or "").replace(",", "").replace("$", "").strip())
        if value is not None:
            raw[key] = float(value)
    terms = terms_from_source({"underwriting": raw})
    return terms.as_dict() if terms is not None else {}


def parse_sizing_tests_form(form) -> dict:
    """``source.sizing_tests`` from the drawer (FOLLOWUPS 285 slice 3): how
    the lender tests the loan's size. {} = the usual tests. Normalised by the
    engine's own reader so the two never disagree."""
    from app.engines.sizing_tests import read_sizing_tests

    def number(key: str):
        return _fd(str(form.get(f"source_st_{key}") or "").replace(",", "").replace("$", "").strip())

    raw: dict = {
        "payment": str(form.get("source_st_payment") or "").strip(),
        "value_cap": str(form.get("source_st_value_cap") or "").strip(),
    }
    for key in ("amort_years", "rate_addon_pct", "appraised_value", "value_cap_addon_pct"):
        value = number(key)
        if value is not None:
            raw[key] = float(value)
    tests = read_sizing_tests({"sizing_tests": raw})
    return tests.as_dict() if tests is not None else {}


_VARIABLE_RATE_FIELDS = (
    "index_pct", "spread_pct", "cap_strike_pct", "cap_term_years", "cap_cost_pct", "cap_escrow_pct",
)


def parse_variable_rate_form(form) -> dict:
    """``source.variable_rate`` from the drawer (FOLLOWUPS 285 slice 10): a
    rate that floats on an index, with a rate cap. {} = a fixed rate (no index
    typed). Normalised by the engine's own reader so the two never disagree."""
    from app.engines.variable_rate import read_variable_rate

    raw: dict = {
        "index_label": str(form.get("source_vr_index_label") or "").strip(),
        # Loan years 2 on, typed as figures separated by commas.
        "index_later_years": str(form.get("source_vr_index_later_years") or ""),
    }
    for key in _VARIABLE_RATE_FIELDS:
        value = _fd(str(form.get(f"source_vr_{key}") or "").replace(",", "").replace("%", "").strip())
        if value is not None:
            raw[key] = float(value)
    terms = read_variable_rate({"variable_rate": raw})
    return terms.as_dict() if terms is not None else {}


_REFI_TEST_FIELDS = (
    "at_year", "rate_pct", "amort_years", "dscr_min", "ltv_pct", "cap_rate_pct",
    "added_tax_annual", "cost_pct",
)


def parse_refi_test_form(form) -> dict:
    """``source.refi_test`` from the drawer (FOLLOWUPS 285): can the loan be
    refinanced when the lender's commitment ends. {} = no test (it needs the
    year and the rate). Normalised by the engine's own reader."""
    from app.engines.refi_test import read_refi_test

    raw = {}
    for key in _REFI_TEST_FIELDS:
        value = _fd(str(form.get(f"source_rt_{key}") or "").replace(",", "").replace("$", "").strip())
        if value is not None:
            raw[key] = float(value)
    if str(form.get("source_rt_replace") or "").strip().lower() in ("1", "true", "on", "yes"):
        raw["replace"] = True
    test = read_refi_test({"refi_test": raw})
    return test.as_dict() if test is not None else {}


def parse_conversion_form(form) -> dict:
    """``source.conversion`` from the drawer (FOLLOWUPS 285 area 10): the
    loan converts part-way (at a milestone, or so many months after it
    starts), with its permanent lender's test. {} = it does not convert.
    Normalised by the engine's own reader."""
    from app.engines.conversion import read_conversion

    def number(key: str):
        return _fd(str(form.get(f"source_cv_{key}") or "").replace(",", "").replace("%", "").strip())

    when = str(form.get("source_cv_when") or "").strip()
    raw: dict = {}
    if when == "months":
        months = number("after_months")
        if months is not None:
            raw["after_months"] = float(months)
    elif when:
        raw["at"] = when
    for key in ("dscr_min", "ltv_pct", "cap_rate_pct"):
        value = number(key)
        if value is not None:
            raw[key] = float(value)
    if str(form.get("source_cv_pay_down") or "").strip().lower() in ("1", "true", "on", "yes"):
        raw["pay_down"] = True
    conversion = read_conversion({"conversion": raw})
    return conversion.as_dict() if conversion is not None else {}


def parse_reserve_fund_form(form) -> dict:
    """``source.reserve_fund`` from the drawer (FOLLOWUPS 290): the loan's
    own reserve fund, as months of its payments or a set amount. {} = none.
    Normalised by the engine's own reader."""
    from app.engines.reserve_fund import read_reserve_fund

    raw = {}
    for key in ("months", "amount"):
        value = _fd(str(form.get(f"source_rf_{key}") or "").replace(",", "").replace("$", "").strip())
        if value is not None:
            raw[key] = float(value)
    if form.get("source_rf_pays_interest"):
        raw["pays_interest"] = True
    fund = read_reserve_fund({"reserve_fund": raw})
    return fund.as_dict() if fund is not None else {}


def parse_tax_escrow_form(form) -> dict:
    """``source.tax_escrow`` from the drawer (FOLLOWUPS 285): property tax
    held with the loan until the tax exemption is granted, as months of the
    yearly tax or a set amount, when it comes back, and whether the
    exemption reaches back to closing (no property tax, FOLLOWUPS 304).
    {} = none. Normalised by the engine's own reader."""
    from app.engines.reserve_fund import read_tax_escrow

    raw = {}
    for key in ("months", "tax_rate_pct", "amount", "released_month", "exempt_share_pct"):
        value = _fd(str(form.get(f"source_te_{key}") or "").replace(",", "").replace("$", "").replace("%", "").strip())
        if value is not None:
            raw[key] = float(value)
    if form.get("source_te_no_tax"):
        raw["no_tax"] = True
    escrow = read_tax_escrow({"tax_escrow": raw})
    return escrow.as_dict() if escrow is not None else {}


def parse_amount_mode_form(form) -> dict | None:
    """How a loan's amount is set, from the drawer (FOLLOWUPS 285).

    Returns the source keys to write, or None when the form did not choose:
    ``{"auto_size": True}``; ``{"auto_size": False, "amount": <typed>}``;
    ``{"auto_size": False, "amount_pct_of_price": <pct>}`` (the engine sets
    the amount). A fixed mode with nothing usable typed is no choice, and so
    is a form that still holds what the drawer opened with (its ``*_was``
    fields): a save that leaves the amount alone moves nothing."""
    def _num(key: str):
        return _fd(str(form.get(key) or "").replace(",", "").replace("$", "").replace("%", "").strip())

    mode = str(form.get("source_amount_mode") or "").strip()
    amount, pct = _num("source_set_amount"), _num("source_share_of_purchase_pct")
    if mode and mode == str(form.get("source_amount_mode_was") or "").strip() and (
        mode == "auto"
        or (mode == "fixed" and amount == _num("source_set_amount_was"))
        or (mode == "pct_price" and pct == _num("source_share_of_purchase_pct_was"))
    ):
        return None
    if mode == "auto":
        return {"auto_size": True}
    if mode == "fixed":
        if amount is not None and amount >= 0:
            return {"auto_size": False, "amount": float(amount)}
    if mode == "pct_price":
        if pct is not None and 0 < pct <= 200:
            return {"auto_size": False, "amount_pct_of_price": float(pct)}
    return None


def parse_stack_tests_form(form) -> dict:
    """The whole-stack check settings from the drawer (FOLLOWUPS 285 slice
    6): ``{"stack_tests", "tax_status", "financing_group"}``, set keys only.
    Normalised by the engine's own readers."""
    from app.engines.stack_tests import read_financing_group, read_stack_tests, read_tax_status

    raw = {}
    for key in ("taxable_share_max_pct", "combined_dscr_min", "combined_ltv_max_pct"):
        value = _fd(str(form.get(f"source_sk_{key}") or "").replace(",", "").replace("%", "").strip())
        if value is not None:
            raw[key] = float(value)
    out: dict = {}
    tests = read_stack_tests({"stack_tests": raw})
    if tests is not None:
        out["stack_tests"] = tests.as_dict()
    status = read_tax_status({"tax_status": form.get("source_tax_status")})
    if status:
        out["tax_status"] = status
    group = read_financing_group({"financing_group": form.get("source_financing_group")})
    if group:
        out["financing_group"] = group
    # Typed facts for the tax-exempt bond warnings (app/engines/tax_checks.py).
    from app.engines.tax_checks import read_tax_facts

    facts = read_tax_facts({"tax_checks": {
        "private_use_amount": _fd(
            str(form.get("source_tx_private_use_amount") or "").replace(",", "").replace("$", "").strip()),
        "set_aside": form.get("source_tx_set_aside"),
    }}).as_dict()
    if facts:
        out["tax_checks"] = facts
    return out


def parse_issue_price_form(form) -> float | None:
    """Debt drawer "Issue price" (per $100 of face) → ``source.issue_price_pct``.

    Below 100 = sold at a discount, above 100 (up to 150) = sold at a premium
    (FOLLOWUPS 250 leftover 1). Blank, 100 (par) or out of range → None.
    """
    price = _fd(form.get("source_issue_price_pct"))
    if price is None:
        return None
    d = Decimal(str(price))
    if d <= 0 or d > 150 or d == 100:
        return None
    return float(price)


def parse_payments_form(form) -> dict:
    """``carry.payments`` from the drawer fields; {} when all defaults."""
    out: dict = {}
    for key in ("interest_every_months", "principal_every_months"):
        n = _fi(form.get(f"payments_{key}"), 1) or 1
        if n in (3, 6, 12):
            out[key] = n
    style = (form.get("payments_amortization") or "level").strip()
    if style == "equal_principal":
        out["amortization"] = style
    elif style == "custom":
        pcts: list[float] = []
        for part in str(form.get("payments_principal_schedule_pct") or "").replace(";", ",").split(","):
            v = _fd(part.strip().rstrip("%"))
            if v is not None and Decimal(str(v)) >= 0:
                pcts.append(float(v))  # a 0 holds its place (no principal that time)
        if any(p > 0 for p in pcts):
            out["amortization"] = "custom"
            out["principal_schedule_pct"] = pcts
    round_to = _fd(form.get("payments_principal_round_to"))
    if round_to is not None and Decimal(str(round_to)) > 0:
        out["principal_round_to"] = float(round_to)
    # Linked loans (FOLLOWUPS 250 E): loans sharing a name are paid as one issue.
    linked = str(form.get("payments_linked_issue") or "").strip()[:80]
    if linked:
        out["linked_issue"] = linked
        out["payoff_order"] = max(1, min(_fi(form.get("payments_payoff_order"), 1) or 1, 99))
    return out


async def save_capital_module(
    session: AsyncSession,
    model_id: UUID,
    project_id: UUID | None,
    default_project,
    item_id: str,
    form,
) -> None:
    """Persist a CapitalModule create or update from form data."""
    source_d: dict = {}
    if src_amt := _fd(form.get("source_amount")):
        source_d["amount"] = float(src_amt)
    # Grant cap (per-Use eligibility). When set, source.amount is engine-
    # computed each compute pass and ignored from form input above.
    if src_max := _fd(form.get("source_maximum")):
        source_d["maximum"] = float(src_max)
    if src_pct := _fd(form.get("source_pct")):
        source_d["pct_of_total_cost"] = float(src_pct)
    if src_rate := _fd(form.get("source_interest_rate")):
        source_d["interest_rate_pct"] = float(src_rate)
    # Per-Source override for the auto Total Finance Costs UseLine.
    # Blank / 0 falls back to engine global default (DEFAULT_FINANCE_COST_PCT).
    if "source_finance_cost_pct" in form:
        _fc_raw = form.get("source_finance_cost_pct")
        if _fc_raw is None or str(_fc_raw).strip() == "":
            source_d["finance_cost_pct"] = None
        else:
            _fc_val = _fd(_fc_raw)
            source_d["finance_cost_pct"] = float(_fc_val) if _fc_val is not None else None
    if cp := form.get("compounding_period"):
        source_d["compounding_period"] = cp
    if amort := _fi(form.get("amort_term_years"), None):
        source_d["amort_term_years"] = amort
    if hold_term := _fi(form.get("hold_term_years"), None):
        source_d["hold_term_years"] = hold_term
    if ppct := _fd(form.get("prepay_penalty_pct")):
        source_d["prepay_penalty_pct"] = float(ppct)
    if ltv := _fd(form.get("ltv_pct")):
        source_d["ltv_pct"] = float(ltv)
    # Per-loan DSCR floor for debt sizing. Engine precedence:
    # source.dscr_min → debt_terms staging → PLACEHOLDER_DSCR (1.25).
    if dscr_min := _fd(form.get("dscr_min")):
        source_d["dscr_min"] = float(dscr_min)
    if draw_type_raw := (form.get("draw_type") or "").strip():
        source_d["draw_type"] = draw_type_raw if draw_type_raw in ("draw_down", "fully_drawn") else None
    # Float-earnings on Day-1 draws — opt-in flag on parent source.
    # Engine reads this flag together with `draw_type=fully_drawn` to
    # decide whether to compute T-bond yield on the drawn balance.
    if form.get("balance_earns_interest") in ("on", "true", "1"):
        source_d["balance_earns_interest"] = True
    # Float-earnings child-source fields (only meaningful when
    # `vehicle_type == "float_earnings"`; engine ignores them otherwise).
    if parent_mod_raw := (form.get("parent_module_id") or "").strip():
        try:
            source_d["parent_module_id"] = str(UUID(parent_mod_raw))
        except ValueError:
            pass
    if yield_pct := _fd(form.get("yield_pct")):
        source_d["yield_pct"] = float(yield_pct)
    if wf_ms_raw := (form.get("waterfall_milestone_id") or "").strip():
        try:
            source_d["waterfall_milestone_id"] = str(UUID(wf_ms_raw))
        except ValueError:
            pass
    constr_carry_type = form.get("construction_carry_type", "none")
    # Carry rate: use source rate so the engine finds it in both places
    _carry_rate = _fd(form.get("source_interest_rate"))

    _carry_schedule_mode = (form.get("carry_schedule_mode") or "simple").strip()
    if _carry_schedule_mode == "schedule":
        # Parse N-phase carry schedule from form arrays.
        _sched_labels = form.getlist("carry_phase_label[]")
        _sched_types = form.getlist("carry_phase_type[]")
        _sched_dur_types = form.getlist("carry_phase_duration_type[]")
        _sched_months = form.getlist("carry_phase_months[]")
        _sched_milestones = form.getlist("carry_phase_milestone_key[]")
        _sched_rates = form.getlist("carry_phase_rate_pct[]")
        _sched_amorts = form.getlist("carry_phase_amort_years[]")
        _schedule_phases: list[dict] = []
        for _si in range(len(_sched_types)):
            _p_ct = (_sched_types[_si] if _si < len(_sched_types) else "none").strip()
            if not _p_ct or _p_ct == "none":
                continue
            _p_dur_type = (_sched_dur_types[_si] if _si < len(_sched_dur_types) else "remainder").strip()
            if _p_dur_type == "months":
                _p_dur: dict = {"type": "months", "months": int((_sched_months[_si] if _si < len(_sched_months) else "") or 0)}
            elif _p_dur_type == "milestone":
                _p_dur = {"type": "milestone", "milestone_key": (_sched_milestones[_si] if _si < len(_sched_milestones) else "").strip()}
            else:
                _p_dur = {"type": "remainder"}
            _p: dict = {
                "label": (_sched_labels[_si] if _si < len(_sched_labels) else "").strip() or _p_ct,
                "carry_type": _p_ct,
                "duration": _p_dur,
            }
            _p_rate = _fd(_sched_rates[_si] if _si < len(_sched_rates) else None)
            if _p_rate is not None:
                _p["rate_pct"] = float(_p_rate)
            _p_amort = _fi(_sched_amorts[_si] if _si < len(_sched_amorts) else None, None)
            if _p_amort:
                _p["amort_term_years"] = _p_amort
            _schedule_phases.append(_p)
        carry_d: dict = {"schedule": _schedule_phases}
    else:
        constr_phase: dict = {
            "name": "construction",
            "carry_type": constr_carry_type,
            "payment_frequency": form.get("construction_payment_frequency", "monthly"),
        }
        if _carry_rate is not None:
            constr_phase["io_rate_pct"] = float(_carry_rate)
        if constr_carry_type == "converts_to_permanent":
            if perm_rate := _fd(form.get("perm_rate_pct")):
                constr_phase["perm_rate_pct"] = float(perm_rate)
            if perm_term := _fi(form.get("perm_term_years"), None):
                constr_phase["perm_term_years"] = perm_term
            if perm_trig := form.get("perm_conversion_trigger"):
                constr_phase["perm_conversion_trigger"] = perm_trig
        _op_phase: dict = {
            "name": "operation",
            "carry_type": form.get("operation_carry_type", "none"),
            "payment_frequency": form.get("operation_payment_frequency", "monthly"),
        }
        if _carry_rate is not None:
            _op_phase["io_rate_pct"] = float(_carry_rate)
        if amort:
            _op_phase["amort_term_years"] = amort
        carry_d = {"phases": [constr_phase, _op_phase]}
    # Payment calendar + amortization shape + issue price (debt drawer's
    # "Payments" block, FOLLOWUPS 250 A). Only touched when the block was on
    # the form; other forms keep the stored values (see the edit path below).
    _payments_section_present = form.get("payments_section") == "1"
    # How the loan's amount is set (FOLLOWUPS 285): "auto" (sized by the
    # app), "fixed" (a typed amount), "pct_price" (a percent of the purchase
    # price). None = not on the form or not chosen: left as it is.
    _amount_mode = parse_amount_mode_form(form) if _payments_section_present else None
    if _amount_mode is not None:
        source_d.pop("amount", None)
        source_d.update(_amount_mode)
    if _payments_section_present:
        _note = str(form.get("source_placeholder_note") or "").strip()[:300]
        if _note and form.get("source_placeholder_confirmed") != "1":
            source_d["placeholder_note"] = _note
        _pay = parse_payments_form(form)
        if _pay:
            carry_d["payments"] = _pay
        _price = parse_issue_price_form(form)
        if _price is not None:
            source_d["issue_price_pct"] = _price
        source_d.update(parse_coverage_form(form))
        _lc = parse_leftover_cash_form(form)
        if _lc is not None:
            source_d["leftover_cash"] = _lc
        _caps = parse_fund_caps_form(form)
        if _caps:
            source_d["fund_caps"] = _caps
        _fees = parse_annual_fees_form(form)
        if _fees:
            source_d["annual_fees"] = _fees
        _uw = parse_underwriting_form(form)
        if _uw:
            source_d["underwriting"] = _uw
        _st = parse_sizing_tests_form(form)
        if _st:
            source_d["sizing_tests"] = _st
        _rt = parse_refi_test_form(form)
        if _rt:
            source_d["refi_test"] = _rt
        _cv = parse_conversion_form(form)
        if _cv:
            source_d["conversion"] = _cv
        _vr = parse_variable_rate_form(form)
        if _vr:
            source_d["variable_rate"] = _vr
        source_d.update(parse_stack_tests_form(form))
        # A set amount that passes on what one property does not need
        # (app/engines/cashflow._pass_extra_between_properties): the property
        # it starts from. Not chosen = not stored.
        _px_from = str(form.get("source_pass_extra_from") or "").strip()
        if _px_from:
            try:
                _px_project = await session.get(Project, UUID(_px_from))
            except ValueError:
                _px_project = None
            if _px_project is not None and _px_project.scenario_id == model_id:
                source_d["pass_extra"] = {"from": str(_px_project.id)}
        # The sponsor or its affiliate holds this loan: its payments count in
        # the sponsor earnings table. Unticked = not stored.
        if form.get("source_held_by_sponsor") in ("1", "on", "true"):
            source_d["held_by_sponsor"] = True
        # The operating reserve is borrowed in full and handed back when this
        # loan is paid off (app/engines/cashflow._hold_reserve_until_payoff).
        if form.get("source_reserve_returned_at_payoff") in ("1", "on", "true"):
            source_d["reserve_returned_at_payoff"] = True
        # This loan's own reserve fund (app/engines/reserve_fund.py).
        _rf = parse_reserve_fund_form(form)
        if _rf:
            source_d["reserve_fund"] = _rf
        # Property tax held until the exemption is granted (reserve_fund.TaxEscrow).
        _te = parse_tax_escrow_form(form)
        if _te:
            source_d["tax_escrow"] = _te
    # Exit Vehicle: "maturity" | "sale" | "<module_uuid>" (retiring source).
    # Validate: must be one of the literals OR a UUID of another module on
    # the same scenario. Fall back to "maturity" if invalid.
    #
    # Non-debt vehicle types (equity, grants, etc.) are forced to
    # "maturity" as a no-op sentinel — their UI hides Exit Vehicle entirely.
    _vehicle_type = form.get("vehicle_type", "debt") or "debt"
    _equity_role = (form.get("equity_role") or "").strip() or None
    if _vehicle_type != "debt":
        _vehicle_value = "maturity"
    else:
        _vehicle_raw = (form.get("exit_vehicle") or "").strip()
        _vehicle_value = "maturity"
        if _vehicle_raw in {"maturity", "sale"}:
            _vehicle_value = _vehicle_raw
        elif _vehicle_raw:
            try:
                _vehicle_uuid = UUID(_vehicle_raw)
                _sibling = (await session.execute(
                    select(CapitalModule.id).where(
                        CapitalModule.scenario_id == model_id,
                        CapitalModule.id == _vehicle_uuid,
                    )
                )).scalar_one_or_none()
                if _sibling is not None and (not item_id or str(_sibling) != item_id):
                    _vehicle_value = str(_sibling)
            except (ValueError, AttributeError):
                pass
    exit_d = {
        "exit_type": form.get("exit_type", "full_payoff"),
        "vehicle": _vehicle_value,
    }

    # Derive `active_phase_end` + `active_to_milestone` from the vehicle.
    # `active_phase_end` is deprecated as a user input but still written
    # server-side from the vehicle so legacy read-paths (Gantt, reports)
    # keep working without a DB migration. Mapping is the module-level
    # _APS_TO_MS (hoisted so the vocab contract test can import it).
    _retirer_aps: str | None = None
    if _vehicle_value not in {"maturity", "sale"} and _vehicle_value:
        try:
            _retirer = await session.get(CapitalModule, UUID(_vehicle_value))
            if _retirer is not None:
                _retirer_aps = _retirer.active_phase_start
        except (ValueError, AttributeError):
            _retirer_aps = None
    if _vehicle_value == "sale":
        _derived_end_phase = "exit"
        _derived_to_ms = "divestment"
    elif _retirer_aps:
        _derived_end_phase = _retirer_aps
        _derived_to_ms = _APS_TO_MS.get(_retirer_aps, _retirer_aps)
    else:
        # "maturity" or unresolved → perpetuity sentinel; Gantt shows through exit.
        _derived_end_phase = "exit"
        _derived_to_ms = "divestment"
    explicit_pos = _fi(form.get("stack_position"), None)
    if not item_id and (not explicit_pos or explicit_pos == 0):
        # Auto-assign: place at end of current stack
        max_pos_result = await session.execute(
            select(func.max(CapitalModule.stack_position)).where(CapitalModule.scenario_id == model_id)
        )
        max_pos = max_pos_result.scalar_one_or_none() or 0
        explicit_pos = max_pos + 1
    final_pos = explicit_pos or 1
    # Uniqueness: if another module already holds this position, resolve the conflict.
    conflict_stmt = (
        select(CapitalModule)
        .where(CapitalModule.scenario_id == model_id, CapitalModule.stack_position == final_pos)
    )
    if item_id:
        conflict_stmt = conflict_stmt.where(CapitalModule.id != UUID(item_id))
    _conflict_mod = (await session.execute(conflict_stmt)).scalars().first()
    if _conflict_mod is not None:
        if item_id:
            # Edit: honor the user's chosen position — swap with the conflicting
            # module so it takes the edited module's previous slot.
            _editing_row = await session.get(CapitalModule, UUID(item_id))
            _old_pos = (_editing_row.stack_position if _editing_row else None) or final_pos
            _conflict_mod.stack_position = _old_pos
            session.add(_conflict_mod)
        else:
            # Create: bump the new module to the end of the stack.
            max_pos_result = await session.execute(
                select(func.max(CapitalModule.stack_position)).where(CapitalModule.scenario_id == model_id)
            )
            final_pos = (max_pos_result.scalar_one_or_none() or 0) + 1
    # Record which vehicle pre-filled this module (nullable; SET NULL on vehicle delete)
    _sv_id_raw = (form.get("source_vehicle_id") or "").strip()
    _sv_uuid: UUID | None = None
    if _sv_id_raw:
        try:
            _sv_uuid = UUID(_sv_id_raw)
        except (ValueError, AttributeError):
            pass

    # Developer Fee Rule (fee_terms JSONB + inheritance flag).
    # Section only renders on the edit form; presence of hidden sentinel
    # `fee_terms_section` controls whether we touch these columns. Wizard
    # creation skips this path entirely (defaults from migration: empty
    # dict + inherited_from_type=True).
    _ft_section_present = form.get("fee_terms_section") == "1"
    _ft_inherited = form.get("fee_terms_inherited") == "on"
    _ft_dict: dict = {}
    if _ft_section_present and not _ft_inherited:
        if (_mp := _fd(form.get("fee_terms_max_pct"))) is not None:
            _ft_dict["max_pct"] = float(_mp)
        if (_puc := _fd(form.get("fee_terms_per_unit_cap"))) is not None:
            _ft_dict["per_unit_cap"] = float(_puc)
        if (_ac := _fd(form.get("fee_terms_absolute_cap"))) is not None:
            _ft_dict["absolute_cap"] = float(_ac)
        # UI shows inclusions (all-checked default = full basis); persist
        # as the inverse `basis_exclusions` list of bucket keys the
        # engine reads. Only writes the field when at least one bucket
        # is excluded — keeps the JSONB minimal.
        _incl = {x.strip() for x in form.getlist("fee_terms_basis_inclusions[]") if x.strip()}
        _excl = sorted(BASIS_BUCKET_KEYS - _incl)
        if _excl:
            _ft_dict["basis_exclusions"] = _excl
        if form.get("fee_terms_regulated") == "on":
            _ft_dict["regulated"] = True
        if (_notes := (form.get("fee_terms_notes") or "").strip()):
            _ft_dict["notes"] = _notes

    # Source-Use routing tags (cost-category whitelist; empty = permissive).
    # Hidden sentinel `eligible_use_tags_section` marks forms that render the
    # tag editor — forms without it (wizard steps, legacy posts) leave the
    # column untouched so an edit elsewhere can't silently wipe the tags.
    _tags_section_present = form.get("eligible_use_tags_section") == "1"
    _use_tags = [
        t for t in ((s or "").strip() for s in form.getlist("eligible_use_tags")) if t
    ]

    data = {
        "label": form.get("label", ""),
        "vehicle_type": _vehicle_type,
        "equity_role": _equity_role,
        "stack_position": final_pos,
        "source": source_d,
        "carry": carry_d,
        "exit_terms": exit_d,
        "active_phase_end": _derived_end_phase,
        "source_vehicle_id": _sv_uuid,
    }
    if _tags_section_present:
        data["eligible_use_tags"] = _use_tags
    if _ft_section_present:
        data["fee_terms"] = _ft_dict
        data["fee_terms_inherited_from_type"] = _ft_inherited
    # Draw schedule fields from form.  `ds_active_to_milestone` is ignored —
    # the repayment milestone is derived from Exit Vehicle (above).
    _ds_from_ms = form.get("ds_active_from_milestone") or ""
    _ds_to_ms = _derived_to_ms
    _ds_from_offset = _fi(form.get("ds_active_from_offset_days"), 0) or 0
    _ds_to_offset = _fi(form.get("ds_active_to_offset_days"), 0) or 0
    _ds_frequency = _fi(form.get("ds_draw_every_n_months"), 1) or 1
    _ds_rate = source_d.get("interest_rate_pct", 0.0)

    if item_id:
        row = await session.get(CapitalModule, UUID(item_id))
        if row:
            # Preserve internal-only source keys (auto_size) when the form
            # did not say how the amount is set.
            if _amount_mode is None:
                if (row.source or {}).get("auto_size"):
                    source_d["auto_size"] = True
                if (row.source or {}).get("amount_pct_of_price") is not None:
                    source_d["amount_pct_of_price"] = (row.source or {})["amount_pct_of_price"]
                # A loan's amount is not a field on this form: keep the one
                # on record so the drawer still shows how it is set.
                if (data["vehicle_type"] == "debt" and "amount" not in source_d
                        and (row.source or {}).get("amount") is not None):
                    source_d["amount"] = (row.source or {})["amount"]
            if not _payments_section_present:
                if (row.carry or {}).get("payments"):
                    carry_d["payments"] = (row.carry or {})["payments"]
                for _k in ("issue_price_pct", "leftover_cash", "fund_caps", "annual_fees",
                           "underwriting", "sizing_tests", "refi_test", "stack_tests",
                           "tax_status", "financing_group", "placeholder_note",
                           "held_by_sponsor", "reserve_returned_at_payoff", "reserve_fund", "tax_escrow",
                           "conversion", "tax_checks", "variable_rate", "pass_extra") + _COVERAGE_KEYS:
                    if (row.source or {}).get(_k) is not None:
                        source_d[_k] = (row.source or {})[_k]
            # Set when the loan came with a saved template, never by the form.
            if (row.source or {}).get("stands_in_for") is not None:
                source_d["stands_in_for"] = (row.source or {})["stands_in_for"]
            # Engine-written coverage outputs survive an edit until the next compute.
            for _k in ("coverage_by_year", "dscr_binding_year", "fund_cap_excess", "loan_cost",
                       "underwriting_noi", "sizing_summary", "refi_test_result",
                       "leftover_cash_fee_paid", "leftover_cash_deposit_paid", "leftover_cash_first_month",
                       "stack_test_result",
                       "results_by_project", "issue_summary", "conversion_result",
                       "tax_check_result", "variable_rate_result"):
                if (row.source or {}).get(_k) is not None and _k not in source_d:
                    source_d[_k] = (row.source or {})[_k]
            _px_was = (row.source or {}).get("pass_extra")
            # A variable-rate loan pays its index plus its spread: put that
            # rate on the loan now, as the next Calculate would.
            from app.engines.variable_rate import apply_rate as _vr_apply_rate

            _vr_applied = _vr_apply_rate(source_d, carry_d)
            if _vr_applied is not None:
                source_d, carry_d = _vr_applied
                data["carry"] = carry_d
            data["source"] = source_d
            for k, v in data.items():
                setattr(row, k, v)
            # Fixed-amount sources (grant/forgivable_loan/tax_credit/equity): mirror the
            # new source.amount onto the active-project junction row so the engine
            # actually picks up the change. Without this the junction's stale amount
            # overlays source.amount in memory at engine load and the new value is
            # silently dropped.
            if data["vehicle_type"] in ("grant", "forgivable_loan", "tax_credit", "equity") or (
                data["vehicle_type"] == "debt" and _amount_mode is not None
            ):
                from app.models.capital import CapitalModuleProject as _CMP_edit
                _new_amt = Decimal(str(source_d.get("amount") or 0))
                _auto_size_for_row = bool((row.source or {}).get("auto_size"))
                _active_pid = project_id if project_id is not None else (
                    default_project.id if default_project else None
                )
                if _active_pid is not None:
                    _j_row = (await session.execute(
                        select(_CMP_edit).where(
                            _CMP_edit.capital_module_id == row.id,
                            _CMP_edit.project_id == _active_pid,
                        )
                    )).scalar_one_or_none()
                    if _j_row is None:
                        session.add(_CMP_edit(
                            capital_module_id=row.id,
                            project_id=_active_pid,
                            amount=_new_amt,
                            active_from=None,
                            active_to=row.active_phase_end,
                            auto_size=_auto_size_for_row,
                        ))
                    elif _amount_mode is None or "amount" in _amount_mode:
                        _j_row.amount = _new_amt
                    if _j_row is not None and _amount_mode is not None:
                        # The engine reads "sized by the app" off this row.
                        _j_row.auto_size = _auto_size_for_row
            # A set amount that passes on what one property does not need is
            # split between the properties by the engine. A newly typed
            # amount, or switching the passing off, puts the whole amount
            # back on the property it starts from (the next Calculate splits
            # it again when the passing is on).
            if data["vehicle_type"] == "debt" and _payments_section_present:
                _px_now = source_d.get("pass_extra")
                _px_home = (_px_now or _px_was or {}).get("from") if isinstance(_px_now or _px_was, dict) else None
                _typed = _amount_mode is not None and "amount" in _amount_mode
                if _px_home and ((_px_now and _typed) or (_px_was and not _px_now)):
                    from app.models.capital import CapitalModuleProject as _CMP_px
                    _px_rows = list((await session.execute(
                        select(_CMP_px).where(_CMP_px.capital_module_id == row.id)
                    )).scalars())
                    if any(str(_r.project_id) == str(_px_home) for _r in _px_rows):
                        _whole = (
                            Decimal(str(source_d.get("amount") or 0)) if _typed
                            else sum((Decimal(str(_r.amount or 0)) for _r in _px_rows), Decimal("0"))
                        )
                        for _r in _px_rows:
                            _r.amount = _whole if str(_r.project_id) == str(_px_home) else Decimal("0")
            # Mirror perm-debt hold_term_years / dscr_min to wizard staging
            # so re-opening Deal Setup wizard shows the latest value.
            if data["vehicle_type"] == "debt" and (
                "hold_term_years" in source_d or "dscr_min" in source_d
            ):
                _default_proj = (await session.execute(
                    select(Project).where(Project.scenario_id == model_id)
                    .order_by(Project.created_at.asc()).limit(1)
                )).scalar_one_or_none()
                if _default_proj is not None:
                    _oi = (await session.execute(
                        select(OperationalInputs).where(
                            OperationalInputs.project_id == _default_proj.id
                        )
                    )).scalar_one_or_none()
                    if _oi is not None:
                        _dt = dict(_oi.debt_terms or {})
                        _pd_entry = dict(_dt.get("permanent_debt", {}))
                        if "hold_term_years" in source_d:
                            _pd_entry["hold_term_years"] = source_d["hold_term_years"]
                        if "dscr_min" in source_d:
                            _pd_entry["dscr_min"] = source_d["dscr_min"]
                        _dt["permanent_debt"] = _pd_entry
                        _oi.debt_terms = _dt
                        session.add(_oi)
        # Update matching DrawSource (active window, offsets, frequency)
        _ds_id_raw = str(form.get("ds_id") or "").strip()
        if _ds_id_raw:
            try:
                _ds_row = await session.get(DrawSource, UUID(_ds_id_raw))
                if _ds_row and _ds_row.scenario_id == model_id:
                    if _ds_from_ms:
                        _ds_row.active_from_milestone = _ds_from_ms
                    if _ds_to_ms:
                        _ds_row.active_to_milestone = _ds_to_ms
                    _ds_row.active_from_offset_days = _ds_from_offset
                    _ds_row.active_to_offset_days = _ds_to_offset
                    _ds_row.draw_every_n_months = _ds_frequency
                    _ds_row.annual_interest_rate = Decimal(str(_ds_rate))
                    _ds_row.label = data["label"]
            except (ValueError, TypeError):
                pass
    else:
        _cm_id = _uuid_mod.uuid4()
        cm = CapitalModule(id=_cm_id, scenario_id=model_id, **data)
        session.add(cm)
        # Create CapitalModuleProject junction row(s) — the engine's per-project
        # query INNER JOINs on this table, so a module with no junction row is
        # invisible to sizing/cashflow. Put the full source.amount on the active
        # project; zero rows on other projects so the source appears in their
        # coverage lists without double-counting.
        from app.models.capital import CapitalModuleProject as _CMP_create
        _all_projects = (await session.execute(
            select(Project).where(Project.scenario_id == model_id).order_by(Project.created_at.asc())
        )).scalars().all()
        _src_amt_dec = Decimal(str(source_d.get("amount") or 0))
        _is_auto = bool(source_d.get("auto_size"))
        _primary_pid = project_id if project_id is not None else (default_project.id if default_project else None)
        # Project-specific vehicle types get one junction row (primary project only).
        # Shared types (debt/equity/forgivable_loan) get a row per project so the
        # source appears in every project's coverage list.
        _PROJECT_SPECIFIC_VT = {"deferred_developer_fee", "grant", "float_earnings"}
        _junc_projects = (
            [_p for _p in _all_projects if _p.id == _primary_pid]
            if _vehicle_type in _PROJECT_SPECIFIC_VT
            else _all_projects
        )
        for _p in _junc_projects:
            _amt = _src_amt_dec if (_p.id == _primary_pid) else Decimal("0")
            session.add(_CMP_create(
                capital_module_id=_cm_id,
                project_id=_p.id,
                amount=_amt,
                active_from=None,
                active_to=_derived_end_phase,
                auto_size=_is_auto,
            ))
        # Auto-create linked DrawSource.  Non-debt vehicle types map to source_type="equity".
        _src_type = "debt" if data["vehicle_type"] == "debt" else "equity"
        # Determine sort order for new DrawSource
        _max_sort = (await session.execute(
            select(func.max(DrawSource.sort_order)).where(DrawSource.scenario_id == model_id)
        )).scalar_one_or_none() or 0
        ds = DrawSource(
            scenario_id=model_id,
            label=data["label"],
            source_type=_src_type,
            sort_order=_max_sort + 1,
            draw_every_n_months=_ds_frequency,
            annual_interest_rate=Decimal(str(_ds_rate)),
            active_from_milestone=_ds_from_ms or "construction",
            active_to_milestone=_ds_to_ms or "maturity",
            active_from_offset_days=_ds_from_offset,
            active_to_offset_days=_ds_to_offset,
            capital_module_id=_cm_id,
        )
        session.add(ds)

    # ── Per-Use eligibility sync (source-side editor writes use-side column) ──
    # Form field `eligible_use_ids[]` lists Use UUIDs this grant funds.
    # Maintains `use_lines.eligible_module_ids` bidirectional consistency:
    #   - For each ticked Use → append this module's ID
    #   - For each previously-linked Use no longer ticked → remove this module's ID
    # Also validates the cap/eligibility combination: maximum requires
    # at least one Use checked, and any ticked Use requires a maximum.
    _module_uuid_for_sync: UUID | None = None
    if item_id:
        try:
            _module_uuid_for_sync = UUID(item_id)
        except (ValueError, AttributeError):
            _module_uuid_for_sync = None
    else:
        _module_uuid_for_sync = _cm_id if "_cm_id" in locals() else None

    # Sync only runs for fixed-amount vehicle types — the only forms that
    # render the `eligible_use_ids` checklist. Debt (etc.) forms never post
    # the field, so running the removal pass for them would silently strip
    # this module from use-side whitelists set via the Use-line form.
    _FIXED_AMOUNT_VTS = ("grant", "forgivable_loan", "tax_credit", "equity")
    if _vehicle_type not in _FIXED_AMOUNT_VTS:
        _module_uuid_for_sync = None

    if _module_uuid_for_sync is not None:
        _raw_ids = form.getlist("eligible_use_ids")
        _new_eligible: set[UUID] = set()
        for _rid in _raw_ids:
            _rid = (_rid or "").strip()
            if not _rid:
                continue
            try:
                _new_eligible.add(UUID(_rid))
            except (ValueError, AttributeError):
                continue

        _has_maximum = source_d.get("maximum") is not None
        # Validation: maximum + eligibility must agree
        if _has_maximum and not _new_eligible:
            raise HTTPException(
                status_code=422,
                detail="Maximum requires at least one eligible Use to be selected.",
            )
        if _new_eligible and not _has_maximum:
            raise HTTPException(
                status_code=422,
                detail="Eligible Uses selected — Maximum must be entered.",
            )

        # Apply bi-directional sync against all Uses on this scenario
        _all_uses = (await session.execute(
            select(UseLine)
            .join(Project, UseLine.project_id == Project.id)
            .where(Project.scenario_id == model_id)
        )).scalars().all()
        _mod_id_str = str(_module_uuid_for_sync)
        for _ul in _all_uses:
            _cur = [x for x in (_ul.eligible_module_ids or [])]
            _cur_strs = [str(x) for x in _cur]
            _should_include = _ul.id in _new_eligible
            _is_present = _mod_id_str in _cur_strs
            if _should_include and not _is_present:
                _ul.eligible_module_ids = _cur + [_module_uuid_for_sync]
            elif (not _should_include) and _is_present:
                _ul.eligible_module_ids = [
                    x for x in _cur if str(x) != _mod_id_str
                ]
