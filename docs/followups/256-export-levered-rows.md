# 256. Investor export: per-year levered rows still read NCF

[Claude] -- finance. Opened 2026-12-10 with the returns fix (Steph: "fix returns first").

**Context.** The returns fix (app/engines/equity_flows.py, FINANCIAL_MODEL §7.6) moved
Levered / Unlevered IRR, `rollup_irr` and `rollup_em` onto proper series: unlevered =
NCF + debt service − refinance/prepay cash; levered = NCF + loan/grant funding of
shortfalls (stack order) − loan payoff balances at sale ("Loan Payoff Balance — X"
informational exit items).

**Still on NCF** (app/exporters/investor_export.py):
- Underwriting matrix "Levered Cash Flow" row (`levered_per_year` = annual NCF) and
  "Levered IRR (if exit at Y)" (`_per_year_irr_series` on `period_ncf`, simulated sale
  with no loan payoff) -- overstated for any leveraged deal.
- `_combined_unlevered_irr` = NCF + DS, ignores refinance cash (only matters on refi deals).
- Excel formula cells that rebuild Combined Levered IRR from the annual levered row
  (formula-parity tests in tests/exporters/test_formula_parity_*).

**Change.** Feed those rows the equity series (`rollup_equity_series`, per year) and the
payoff at a simulated year-Y sale (loan balance at Y from `_exit_payoff_fraction`-style
schedule), keep formula parity green. No Steph decision needed.
