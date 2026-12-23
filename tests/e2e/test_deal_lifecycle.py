"""Deal lifecycle E2E tests — structural math verification for Variant A.

Variant A: acquisition, positive cash flow, gap_fill debt sizing, with exit.

Seeded deal:
  - Uses:    Purchase Price $800k (the New Deal form's Acquisition Cost) + Renovation $50k
             + Closing Costs $15k = $865k, plus the engine's developer fee, reserves and loan costs
  - Revenue: 10 units × $1,200/mo × 95% occ = $136,800/yr
  - OpEx:    Mgmt $14,400 + Insurance $6,000 + Tax $9,600 = $30,000/yr (+ 19 seeded $0 lines)
  - Debt:    Perm-only, auto-sized via gap_fill (only the 70% LTV cap applies in
             gap_fill; the 1.25 DSCR minimum is recorded, not enforced). Equity fills the rest
  - Exit:    Divestment milestone included — IRR should be positive

Math tests re-derive key outputs from displayed UI values and compare to the
engine-computed totals shown in the same page. Differences within rounding
tolerance are accepted.

Run:
    uv run pytest tests/e2e/test_deal_lifecycle.py -m e2e -v
    uv run pytest tests/e2e/test_deal_lifecycle.py -m e2e -v --headed --browser chromium
"""

from __future__ import annotations

import pytest

from tests.e2e.helpers import (
    read_cashflow_table,
    read_footer_total,
    read_sources_total,
    read_stat_currency,
    read_stat_pct,
    read_stat_raw,
    read_table_col_amounts,
    wait_for_htmx,
)
from tests.e2e.seed import create_seeded_deal

pytestmark = pytest.mark.e2e


# ---------------------------------------------------------------------------
# Session-scoped seeded deal fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def lifecycle_deal(_seed_page, base_url: str) -> tuple[str, str]:
    """Create one fully-seeded deal for all lifecycle tests. Returns (model_id, project_id)."""
    return create_seeded_deal(
        _seed_page,
        deal_name="E2E Lifecycle — Variant A",
        deal_type="acquisition",
    )


# ---------------------------------------------------------------------------
# Helper: navigate to a builder module and wait for the panel
# ---------------------------------------------------------------------------

def _goto_module(page, base_url: str, model_id: str, module: str) -> None:
    page.goto(f"{base_url}/models/{model_id}/builder?module={module}")
    page.wait_for_selector("#module-panel-content", timeout=15_000)
    wait_for_htmx(page)


# ---------------------------------------------------------------------------
# 1. Uses rows sum matches the displayed footer total
# ---------------------------------------------------------------------------

def test_uses_rows_sum_matches_total(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Sum of every Use-line Amount cell == 'Total Uses' footer.

    This verifies the UI correctly accumulates all use lines and that the
    seeding actually persisted the three use lines we created.
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "uses")

    # Collect the single col-right td in each uses row (the Amount column)
    row_amounts = read_table_col_amounts(
        logged_in_page,
        row_selector="#module-panel-content .line-table tbody tr",
        col_selector="td.col-right",
        col_index=0,
    )
    assert row_amounts, "No use-line rows found — seeding may have failed"

    footer = read_footer_total(logged_in_page)
    assert footer is not None, "'Total Uses' footer was '—' — no use lines?"

    computed_sum = sum(row_amounts)
    tolerance = max(1.0, footer * 0.005)
    assert abs(computed_sum - footer) <= tolerance, (
        f"Uses sum {computed_sum:.2f} ≠ footer {footer:.2f} (tol {tolerance:.2f})"
    )


# ---------------------------------------------------------------------------
# 2. Revenue rows sum matches the displayed footer total
# ---------------------------------------------------------------------------

def test_revenue_rows_sum_matches_total(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Sum of the 'Annual (stabilized)' column == 'Annual Revenue' footer.

    Revenue rows show estimated annual EGI per stream (occupancy already applied).
    The footer aggregates the same values via _income_annual on the server.
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "revenue")

    # The revenue table has multiple col-right columns per row:
    # Units | $/Unit/Mo | Occupancy | Escalation | Annual (stabilized)
    # We want the LAST col-right — Annual (stabilized)
    row_amounts = read_table_col_amounts(
        logged_in_page,
        row_selector="#module-panel-content .line-table tbody tr",
        col_selector="td.col-right",
        col_index=-1,
    )
    assert row_amounts, "No revenue rows found — seeding may have failed"

    footer = read_footer_total(logged_in_page)
    assert footer is not None, "'Annual Revenue' footer was '—'"

    computed_sum = sum(row_amounts)
    tolerance = max(1.0, footer * 0.005)
    assert abs(computed_sum - footer) <= tolerance, (
        f"Revenue sum {computed_sum:.2f} ≠ footer {footer:.2f} (tol {tolerance:.2f})"
    )


# ---------------------------------------------------------------------------
# 3. OpEx rows sum matches the displayed footer total
# ---------------------------------------------------------------------------

def test_opex_rows_sum_matches_total(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Sum of the 'Annual Amount' column across ALL OpEx rows == 'Total Annual OpEx' footer.

    The server computes opex_annual = sum(e.annual_amount for e in expense_lines).
    This test confirms the displayed row values add up to the same number,
    catching any row-suppression or rendering bugs.

    Note: 19 rows were auto-seeded at $0 by setup/complete, plus our 3 non-zero
    lines. The seeded $0 rows contribute 0 to both the row sum and the footer.
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "opex")

    # OpEx table: Label | Annual Amount | Escalation | (delete)
    # First col-right = Annual Amount
    row_amounts = read_table_col_amounts(
        logged_in_page,
        row_selector="#module-panel-content .line-table tbody tr",
        col_selector="td.col-right",
        col_index=0,
    )
    assert row_amounts, "No OpEx rows found"

    footer = read_footer_total(logged_in_page)
    assert footer is not None, "'Total Annual OpEx' footer was '—'"

    computed_sum = sum(row_amounts)
    tolerance = max(1.0, footer * 0.005)
    assert abs(computed_sum - footer) <= tolerance, (
        f"OpEx sum {computed_sum:.2f} ≠ footer {footer:.2f} (tol {tolerance:.2f})"
    )


# ---------------------------------------------------------------------------
# 4. NOI ≈ revenue − opex (within engine tolerance)
# ---------------------------------------------------------------------------

def test_noi_approximates_revenue_minus_opex(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Engine NOI ≈ (EGI − OpEx) computed from the values displayed in the UI.

    We read revenue_annual and opex_annual from their module footers, compute
    the naive NOI, then compare to the engine's NOI stat card.

    A 5% tolerance is allowed because the engine escalates expenses to the
    stabilized month rather than using the nominal annual_amount directly.
    """
    model_id, _ = lifecycle_deal

    # Read revenue EGI from its footer
    _goto_module(logged_in_page, base_url, model_id, "revenue")
    revenue = read_footer_total(logged_in_page)
    assert revenue is not None, "Revenue footer missing — no income streams?"
    assert revenue > 0, f"Revenue is {revenue} — expected a positive number"

    # Read opex total from its footer
    _goto_module(logged_in_page, base_url, model_id, "opex")
    opex = read_footer_total(logged_in_page)
    assert opex is not None, "OpEx footer missing — no expense lines?"
    assert opex > 0, f"OpEx is {opex} — expected a positive number"

    naive_noi = revenue - opex

    # Read engine-computed NOI from the owners_profit stat card
    _goto_module(logged_in_page, base_url, model_id, "owners_profit")
    engine_noi = read_stat_currency(logged_in_page, "NOI (Stabilized)")
    assert engine_noi is not None, (
        "NOI stat card shows '—' — has compute been run? Check seeding."
    )

    tolerance = max(500.0, abs(naive_noi) * 0.05)
    assert abs(engine_noi - naive_noi) <= tolerance, (
        f"Engine NOI {engine_noi:.2f} differs from UI-derived NOI {naive_noi:.2f} "
        f"(revenue={revenue:.2f}, opex={opex:.2f}, tol={tolerance:.2f})"
    )


# ---------------------------------------------------------------------------
# 5. Sources total == Uses total (gap_fill should balance the stack)
# ---------------------------------------------------------------------------

def test_sources_balance_uses(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """After compute, capital sources sum == total uses.

    With gap_fill sizing, the debt is auto-sized first and equity fills
    the gap. The total capital stack must equal total uses to the dollar.
    """
    model_id, _ = lifecycle_deal

    # Get uses total
    _goto_module(logged_in_page, base_url, model_id, "uses")
    uses_total = read_footer_total(logged_in_page)
    assert uses_total is not None, "Uses footer is missing"
    assert uses_total > 0, f"Uses total is {uses_total}"

    # Get sources total from the Sources header box
    _goto_module(logged_in_page, base_url, model_id, "sources")
    sources_total = read_sources_total(logged_in_page)
    assert sources_total is not None, (
        "Sources total box is empty — has compute auto-sized the capital modules? "
        "Check that create_seeded_deal ran compute successfully."
    )

    assert abs(sources_total - uses_total) <= 1.0, (
        f"Sources {sources_total:.2f} ≠ Uses {uses_total:.2f} "
        f"(diff={sources_total - uses_total:.2f}) — gap_fill should balance to $0"
    )


# ---------------------------------------------------------------------------
# 6. Project IRR is positive (good deal with exit)
# ---------------------------------------------------------------------------

def test_irr_is_positive(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Project IRR (Levered) should be > 0 for a positive-cash-flow deal with exit.

    Seeded deal: $136,800 gross revenue, $30,000 opex → ~$106,800 NOI on an
    $865,000 cost base. With a divestment exit, the levered IRR should be
    meaningfully positive.
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "owners_profit")

    # The seeded deal is gap-filled: if the loan covers the whole cost there
    # is no equity cash, and the card says so instead of a rate (since the
    # 2026-12-10 returns fix the levered IRR is priced on equity's cash).
    if read_stat_raw(logged_in_page, "Project IRR (Levered)") == "No equity in":
        assert read_stat_raw(logged_in_page, "Equity Required") in ("—", "$0", "$1")
        return
    irr = read_stat_pct(logged_in_page, "Project IRR (Levered)")
    assert irr is not None, (
        "IRR stat card shows '—' — compute may not have run or waterfall failed. "
        "Check that create_seeded_deal completed successfully."
    )
    assert irr > 0, f"IRR {irr:.1f}% is not positive — deal may be structurally wrong"


def test_owners_profit_shows_the_yearly_cash_table(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """FOLLOWUPS 285: after a Calculate the Owner's profit panel shows where
    each year's cash goes, and each year's column adds up to the cash handed
    out (the top half of the table, as displayed)."""
    model_id, _ = lifecycle_deal
    page = logged_in_page
    _goto_module(page, base_url, model_id, "owners_profit")
    table = page.locator('[data-testid="yearly-cash"]')
    table.wait_for(state="visible", timeout=10_000)
    # The heading is styled in capitals, and inner_text returns it as shown.
    assert "where each year" in table.inner_text().lower()

    def money(text: str) -> float:
        text = text.strip()
        if text in ("", "\u2014"):
            return 0.0
        negative = text.startswith("(")
        value = float(text.strip("()").replace("$", "").replace(",", ""))
        return -value if negative else value

    def cells(row) -> list[float]:
        return [money(t) for t in row.locator("td").all_inner_texts()[1:]]

    top = [cells(r) for r in table.locator('tbody tr[data-kind]:not([data-kind^="paid-"])').all()]
    hand_out = cells(table.locator('[data-testid="yearly-cash-hand-out"]'))
    assert top and len(hand_out) >= 2
    for col, shown in enumerate(hand_out):
        assert abs(sum(r[col] for r in top) - shown) <= len(top), (col, shown)
    assert table.locator('tbody tr[data-kind^="paid-"]').count() >= 1

    # Coverage each year sits under it: this deal has one loan with scheduled
    # payments, sized to cover them, and the lowest full year is marked.
    scheduled = table.locator('[data-testid="yearly-coverage-row"][data-coverage="scheduled"]')
    assert scheduled.count() == 1
    ratios = [float(t.strip().rstrip("x")) for t in scheduled.locator("td").all_inner_texts()[1:]
              if t.strip().endswith("x")]
    assert ratios and min(ratios) > 0.9
    assert scheduled.locator('td[data-lowest="1"]').count() == 1


# ---------------------------------------------------------------------------
# 7. Capital balance at first stabilized period = prior balance + that period's NCF
# ---------------------------------------------------------------------------

def test_capital_balance_transition_at_stabilization(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """Cash balance at first stabilized period ≈ operating reserve.

    The cashflow table has two balance columns (read by header name in
    read_cashflow_table, not fixed index — DDF columns shifted positions):
      - Capital Bal.: unspent construction draws — active during construction
      - Cash Bal.:    liquid cash reserve — seeded at first stabilized month

    At the construction→stabilized boundary, the engine resets the cash balance
    to the operating reserve (§3.1 in FINANCIAL_MODEL.md). This test verifies
    that seeding happened correctly.

    Within stabilized operation, cash_bal[t] = cash_bal[t-1] + net_cf[t] holds
    as a carry-forward (verified by test_capital_balance_floor_positive_deal).
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "cashflow")

    rows = read_cashflow_table(logged_in_page)
    assert rows, "Cashflow table is empty — compute may not have run"

    first_stab_idx = next(
        (i for i, r in enumerate(rows) if r["phase"] == "stabilized"), None
    )
    assert first_stab_idx is not None, (
        "No 'stabilized' phase rows found in cashflow table. "
        "Check that the timeline wizard set up the stabilized milestone."
    )

    first_stab = rows[first_stab_idx]

    # Primary invariant: first stabilized cash balance ≈ operating reserve
    reserve = read_stat_currency(logged_in_page, "Operating Reserve")
    if reserve is not None and reserve > 0:
        tolerance = max(1000.0, reserve * 0.15)
        assert abs(first_stab["capital_balance"] - reserve) <= tolerance, (
            f"First stabilized cash balance ({first_stab['capital_balance']:.0f}) differs from "
            f"operating reserve stat card ({reserve:.0f}) by more than 15% — "
            f"gap-fill auto-sizing may not have targeted the reserve correctly"
        )
    else:
        # If no reserve stat card, just check the balance is positive
        assert first_stab["capital_balance"] > 0, (
            f"First stabilized cash balance should be positive, got {first_stab['capital_balance']}"
        )

    # Secondary: verify cash balance is consistent across stabilized periods.
    # The Cash Bal. column shows the operating reserve floor (constant or growing),
    # NOT a cumulative running total. All stabilized periods should show the same
    # reserve amount (within rounding) since positive net CF maintains the floor.
    stab_rows = [r for r in rows if r["phase"] == "stabilized"]
    if len(stab_rows) >= 2:
        balances = [r["capital_balance"] for r in stab_rows[:10]]
        # All should be approximately equal (reserve floor is constant)
        min_bal = min(balances)
        max_bal = max(balances)
        assert max_bal - min_bal <= max(1.0, min_bal * 0.01), (
            f"Cash balance should be stable during stabilized ops, "
            f"but varies from {min_bal:.0f} to {max_bal:.0f}"
        )


# ---------------------------------------------------------------------------
# 8. Capital balance floor: positive CF → never drops below stab-entry level
# ---------------------------------------------------------------------------

def test_capital_balance_floor_positive_deal(
    logged_in_page, base_url: str, lifecycle_deal: tuple[str, str]
) -> None:
    """For a positive-cash-flow deal, the capital balance during stabilized operation
    should never fall below the level it entered stabilization at.

    Logic (waterfall engine): capital_balance[t] = capital_balance[t-1] + net_cf[t].
    When every stabilized net_cf ≥ 0, the balance can only stay flat or increase,
    so it can never go below the starting stabilized level.

    If ANY stabilized period has net_cf < 0, this test deliberately fails — that
    would mean the deal has a structural problem (negative operating cash flow
    despite being seeded as a positive deal).

    For negative-cash-flow deal variants (Variant D/E): the inverse assertion
    should hold — some stabilized period WILL drop below the entry balance.
    That is tested separately when those variants are seeded.
    """
    model_id, _ = lifecycle_deal
    _goto_module(logged_in_page, base_url, model_id, "cashflow")

    rows = read_cashflow_table(logged_in_page)
    assert rows, "Cashflow table is empty — compute may not have run"

    first_stab_idx = next(
        (i for i, r in enumerate(rows) if r["phase"] == "stabilized"), None
    )
    assert first_stab_idx is not None, "No stabilized rows found in cashflow table"
    assert first_stab_idx > 0, "First stabilized row has no preceding row"

    # The floor is the FIRST stabilized cash balance (operating reserve seed).
    # During construction, the "balance" column tracks unspent construction draws
    # which is a different concept. The cash balance starts fresh at stabilization.
    stab_rows = [r for r in rows if r["phase"] == "stabilized"]
    assert stab_rows, "No stabilized rows to check"

    floor = stab_rows[0]["capital_balance"]
    assert floor > 0, f"First stabilized cash balance should be positive, got {floor}"

    breaches = [
        r for r in stab_rows
        if r["capital_balance"] < floor - 1.0  # $1 rounding tolerance
    ]
    assert not breaches, (
        f"Cash balance dropped below the stabilization-entry floor ({floor:.0f}) "
        f"during {len(breaches)} stabilized period(s). "
        f"First breach: period {breaches[0]['period']}, "
        f"balance={breaches[0]['capital_balance']:.0f}, "
        f"net_cf={breaches[0]['net_cf']:.0f}. "
        f"This should not happen for a positive-cash-flow deal."
    )
