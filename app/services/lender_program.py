"""A loan's settings saved as a reusable lender program (FOLLOWUPS 285 area 1).

A lender program is a Source Vehicle preset (``source_vehicles``) whose
``source_config`` / ``carry_config`` / ``exit_config`` hold everything that is
the lender's and nothing that is one deal's: rate, amortization, coverage
floor and test, loan-to-value, yearly fees on the balance, the lender's NOI
floors, the lender's sizing tests, payment calendar, issue price, funding
limits. Deal Setup already
copies a picked preset's configs whole into the loan it creates
(``finish_deal_setup``), so a program saved from one deal's loan sizes the
next deal's loan the same way.

Left out of a program: the amount, anything the engine wrote from a compute,
and the dollar figures of one property (the lender's tax figure, a typed NOI,
an appraised value, the property tax added in a refinance check).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.source_vehicle import SourceVehicle

#: One deal's numbers and engine output: never part of a program.
_DEAL_ONLY_SOURCE = frozenset({
    "amount", "fixed_amount", "maximum", "construction_retirement",
    "coverage_by_year", "dscr_binding_year", "binding_constraint", "fund_cap_excess",
    "loan_cost", "underwriting_noi", "sizing_summary", "refi_test_result",
    "leftover_cash_fee_paid", "leftover_cash_deposit_paid", "leftover_cash_first_month", "stack_test_result",
    "results_by_project", "issue_summary",
    "conversion_result", "tax_check_result", "variable_rate_result",
    # Names one of the deal's own properties.
    "pass_extra",
})
#: Dollar figures of one property inside ``source.underwriting``.
_DEAL_ONLY_UNDERWRITING = frozenset({
    "property_tax_annual", "other_deduction_annual", "noi_override_annual",
})
#: Dollar figures of one property inside ``source.sizing_tests``.
_DEAL_ONLY_SIZING_TESTS = frozenset({"appraised_value"})
#: Dollar figures of one property inside ``source.refi_test``.
_DEAL_ONLY_REFI_TEST = frozenset({"added_tax_annual"})
#: Dollar figures of one deal inside ``source.reserve_fund``.
_DEAL_ONLY_RESERVE_FUND = frozenset({"amount"})
#: Dollar figures of one deal inside ``source.tax_escrow`` (the months, the
#: tax rate and when the exemption arrives travel).
_DEAL_ONLY_TAX_ESCROW = frozenset({"amount"})
#: Dollar figures of one deal inside ``source.tax_checks`` (the set-aside the
#: program commits to travels).
_DEAL_ONLY_TAX_CHECKS = frozenset({"private_use_amount"})
#: What the engine writes on a loan at each compute: one deal's results,
#: never a setting (a saved template drops them too).
ENGINE_OUTPUT_SOURCE_KEYS = frozenset({
    "coverage_by_year", "dscr_binding_year", "fund_cap_excess", "loan_cost",
    "underwriting_noi", "sizing_summary", "refi_test_result", "leftover_cash_fee_paid", "leftover_cash_deposit_paid",
    "leftover_cash_first_month",
    "stack_test_result", "results_by_project", "issue_summary", "conversion_result",
    "tax_check_result", "variable_rate_result",
})
#: One property's dollar figures inside a loan's lender settings, by block.
PROPERTY_ONLY_SETTINGS = {
    "underwriting": _DEAL_ONLY_UNDERWRITING,
    "sizing_tests": _DEAL_ONLY_SIZING_TESTS,
    "refi_test": _DEAL_ONLY_REFI_TEST,
    "reserve_fund": _DEAL_ONLY_RESERVE_FUND,
    "tax_escrow": _DEAL_ONLY_TAX_ESCROW,
    "tax_checks": _DEAL_ONLY_TAX_CHECKS,
    "pass_extra": frozenset({"from"}),
}
#: Engine-written keys inside ``carry.payments``.
_DEAL_ONLY_PAYMENTS = frozenset({"linked_factor"})
#: Lender-program keys a Settings edit of the preset must not drop (its form
#: knows only the basic terms).
PROGRAM_SOURCE_KEYS = (
    "annual_fees", "underwriting", "sizing_tests", "refi_test", "dscr_test", "dscr_test_from_year",
    "dscr_test_to_year",
    "counts_in_coverage", "par_round_to", "issue_price_pct", "fund_caps", "leftover_cash",
    "stack_tests", "tax_status", "financing_group", "placeholder_note", "amount_pct_of_price", "held_by_sponsor",
    "reserve_returned_at_payoff", "reserve_fund", "tax_escrow", "conversion", "tax_checks", "variable_rate",
)


def program_from_loan(source: dict | None, carry: dict | None, exit_terms: dict | None) -> tuple[dict, dict, dict]:
    """``(source_config, carry_config, exit_config)`` for a preset, from a loan."""
    src = {k: v for k, v in (source or {}).items() if k not in _DEAL_ONLY_SOURCE}
    uw = src.get("underwriting")
    if isinstance(uw, dict):
        uw = {k: v for k, v in uw.items() if k not in _DEAL_ONLY_UNDERWRITING}
        if uw:
            src["underwriting"] = uw
        else:
            src.pop("underwriting", None)
    tests = src.get("sizing_tests")
    if isinstance(tests, dict):
        tests = {k: v for k, v in tests.items() if k not in _DEAL_ONLY_SIZING_TESTS}
        if tests:
            src["sizing_tests"] = tests
        else:
            src.pop("sizing_tests", None)
    refi = src.get("refi_test")
    if isinstance(refi, dict):
        src["refi_test"] = {k: v for k, v in refi.items() if k not in _DEAL_ONLY_REFI_TEST}
    fund = src.get("reserve_fund")
    if isinstance(fund, dict):
        fund = {k: v for k, v in fund.items() if k not in _DEAL_ONLY_RESERVE_FUND}
        if fund:
            src["reserve_fund"] = fund
        else:
            src.pop("reserve_fund", None)
    escrow = src.get("tax_escrow")
    if isinstance(escrow, dict):
        escrow = {k: v for k, v in escrow.items() if k not in _DEAL_ONLY_TAX_ESCROW}
        if escrow:
            src["tax_escrow"] = escrow
        else:
            src.pop("tax_escrow", None)
    lc = src.get("leftover_cash")
    if isinstance(lc, dict) and ("target_balances" in lc or isinstance(lc.get("reserves"), dict)):
        # One deal's dollars (FOLLOWUPS 401): the target balances and the
        # reserves held. The reserves' rate and release tick travel.
        lc = {k: v for k, v in lc.items() if k != "target_balances"}
        if isinstance(lc.get("reserves"), dict):
            reserves = {k: v for k, v in lc["reserves"].items() if k != "amount"}
            if reserves:
                lc["reserves"] = reserves
            else:
                lc.pop("reserves")
        src["leftover_cash"] = lc
    facts = src.get("tax_checks")
    if isinstance(facts, dict):
        facts = {k: v for k, v in facts.items() if k not in _DEAL_ONLY_TAX_CHECKS}
        if facts:
            src["tax_checks"] = facts
        else:
            src.pop("tax_checks", None)
    car = dict(carry or {})
    if isinstance(car.get("payments"), dict):
        payments = {k: v for k, v in car["payments"].items() if k not in _DEAL_ONLY_PAYMENTS}
        if payments:
            car["payments"] = payments
        else:
            car.pop("payments", None)
    ext = dict(exit_terms or {})
    # A loan another loan retires points at that loan by id: meaningless elsewhere.
    for key in ("vehicle", "exit_vehicle"):
        if ext.get(key) not in (None, "maturity", "sale"):
            ext.pop(key, None)
    return src, car, ext


def keep_program_keys(new_source: dict | None, existing_source: dict | None) -> dict | None:
    """Carry a preset's lender-program keys across an edit that rebuilt its
    ``source_config`` from the basic-terms form."""
    kept = {k: (existing_source or {})[k] for k in PROGRAM_SOURCE_KEYS if k in (existing_source or {})}
    if not kept:
        return new_source
    return {**kept, **(new_source or {})}


def program_summary(source_config: dict | None) -> list[str]:
    """Short plain-English notes on what a preset holds beyond the basic terms."""
    src = source_config or {}
    notes = []
    fees = [f for f in src.get("annual_fees") or [] if isinstance(f, dict)]
    if fees:
        total = sum(float(f.get("rate_pct") or 0) for f in fees)
        notes.append(f"{len(fees)} yearly fee{'s' if len(fees) != 1 else ''} ({total:g}% a year)")
    if isinstance(src.get("underwriting"), dict) and src["underwriting"]:
        notes.append("lender's own NOI rules")
    if isinstance(src.get("sizing_tests"), dict) and src["sizing_tests"]:
        notes.append("lender's sizing tests")
    if isinstance(src.get("refi_test"), dict) and src["refi_test"]:
        notes.append("refinance check")
    if isinstance(src.get("conversion"), dict) and src["conversion"]:
        notes.append("converts part-way")
    if isinstance(src.get("variable_rate"), dict) and src["variable_rate"]:
        notes.append("variable rate")
    if isinstance(src.get("tax_escrow"), dict) and src["tax_escrow"]:
        notes.append("tax escrow until the exemption")
    if isinstance(src.get("stack_tests"), dict) and src["stack_tests"]:
        notes.append("limits across all the loans")
    if src.get("dscr_test") == "every_year":
        notes.append("coverage tested every year")
    return notes


async def save_loan_as_program(
    session: AsyncSession, user: Any, module: Any, name: str,
) -> tuple[SourceVehicle, bool]:
    """Create the preset ``name`` from a loan, or update it: the
    organization's when the user is an org admin (the rule for org presets
    everywhere), otherwise the user's own. Returns ``(preset, created)``.
    Does not commit."""
    name = name.strip()[:200]
    scope, owner_id = (
        ("org", user.org_id) if getattr(user, "is_org_admin", False) else ("user", user.id)
    )
    source_cfg, carry_cfg, exit_cfg = program_from_loan(
        getattr(module, "source", None), getattr(module, "carry", None),
        getattr(module, "exit_terms", None),
    )
    preset = (await session.execute(
        select(SourceVehicle).where(
            SourceVehicle.scope == scope, SourceVehicle.owner_id == owner_id,
            SourceVehicle.label == name,
        )
    )).scalar_one_or_none()
    created = preset is None
    if preset is None:
        preset = SourceVehicle(
            scope=scope, owner_id=owner_id, label=name, created_by=user.id,
            vehicle_type=module.vehicle_type or "debt",
        )
        session.add(preset)
    preset.vehicle_type = module.vehicle_type or "debt"
    preset.equity_role = getattr(module, "equity_role", None)
    preset.source_config = source_cfg or None
    preset.carry_config = carry_cfg or None
    preset.exit_config = exit_cfg or None
    preset.active_phase_start = getattr(module, "active_phase_start", None)
    preset.active_phase_end = getattr(module, "active_phase_end", None)
    preset.updated_by = user.id
    # The basic-terms columns the Settings form and the drawer prefill read.
    rate = source_cfg.get("interest_rate_pct")
    preset.interest_rate_pct = rate if rate is not None else None
    amort = source_cfg.get("amort_term_years")
    preset.amort_term_years = int(amort) if amort else None
    return preset, created
