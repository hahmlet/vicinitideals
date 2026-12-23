# 250. Bond financing mechanics the engine does not model (DBC Finance CDCO sizing, 11-23-26)

[Claude] -- finance; Steph named finance 2026-12-08. Steph GO 2026-12-08 (all slices, worktrees OK; coordinate releases with the FLATS Primary Development Agent).

**Source.** Investor pricing quote: "CDCO Sizing (reduced project seller's note) 11-23-26.pdf"
(DBC Finance, PFA Affordable Housing Revenue Bonds, Series 2027A tax-exempt
$14.73M + 2027B taxable $430K, dated 01/15/2027, final 2062). Steph: mechanics
only, not the numbers. Nothing built yet.

**Steph 2026-12-08 direction:** build it generically -- any deal can use the
same structure, nothing deal-specific; enhance existing pieces rather than
build from scratch. Seller's note can be senior or junior (usually junior), so
no "seller note" type: it is an ordinary loan using the settings in D.
Every new setting defaults to today's behaviour, so existing deals do not move.

**Status:** A LIVE 2026-12-09 (0a9b5a68b). B LIVE 2026-12-09 (584ebfc7a, alembic 0155). C LIVE 2026-12-09 (aaa453bf3: every-loan-year coverage test with from/to window, binding year + coverage-by-year table in the loan drawer, par rounding down, counts_in_coverage flag; no migration; E2E test_loan_payments_flow green on prod). "Lowest year" needed no separate mode: every-year already binds on the lowest year. Returns fix LIVE 2026-12-10 (Steph: "fix returns first"; 6818b6b3e, ff1284766, c72c168f9, 6e1b0f318): levered/unlevered IRR on proper series (app/engines/equity_flows.py), waterfall debt tiers no longer re-charge interest and repay the payoff balance at sale, equity funds first up to Equity Required and last after loans; every deal recomputed via scripts/recompute_all_returns.py. D LIVE 2026-12-11 (3b3e8fdc9, merged eaa3b09e1; no migration; E2E test_loan_payments_flow green on prod; no existing deal uses it, so no recompute). E, F and G LIVE 2026-12-11 (E b3c95465e, F 03050d274, G 775dc0b19; merged 6e6c710c7; no migration; all 92 deals recomputed, returns unchanged; E2E test_loan_payments_flow + test_phase_b_debt green on prod). The plan is done. Validation rebuild LIVE 12-12 b2cebfdb3 (all 94 deals recomputed: only Liberty Square Base Case moved -- its 36-month bond interest reserve had booked 1 month; now $470,647, LP equity $202K -> $660K, levered IRR 183% -> 26%; prod E2E green) (tests/engines/test_dbc_rebuild.py: the whole quote as one deal; found + fixed: linked-issue reserve/sizing used the unrounded level payment, not MADS; reserve and pre-funded interest ignored fixed-amount loans beside the engine-sized one; IR months past construction with no lease-up were funded but not booked). Left: the not-built items listed per slice.

**D design notes (from the returns fix):** a "pay from leftover cash" loan belongs in the waterfall: exclude it from the cash flow's debt service (so DSCR/NCF stay senior-only), let the waterfall accrue its interest (simple; compounding optional) and pay min(owed, % x available) each period in tier order, balance + unpaid interest due at sale. Debt tiers for scheduled loans now pay only at sale, so the tier order = lien order.

**Revised plan (slices, in order):**
A. [LIVE] Loan payment settings (extend the carry schedule): payment frequency for
   interest and for principal separately (monthly/quarterly/semi-annual/annual;
   carry.payment_frequency exists but only the waterfall reads it); amortization
   shape: mortgage-style level P&I (today) / level total annual payment / typed
   principal schedule; principal rounding increment ($5,000 bonds); issue price
   below/above face folded into the existing %-of-principal finance-cost divisor;
   par vs cash received shown on S&U.
B. [LIVE] Configurable reserves (extend Operating Reserve + Interest Reserve, no new
   reserve types): sizing rule (months of payment = today / largest year's
   payment / federal lesser-of 10% proceeds, MADS, 125% avg / fixed $); funded
   by; earns interest y/n, rate, earnings go to (reduce payments / operations /
   stay in fund) -- reuse app/engines/float_earnings.py math; release (at sale =
   today / applied to final payment / at a milestone). Interest reserve: fixed
   number of payments (schedule duration "months" already exists) + earnings.
   Rename the PIK "capitalized_interest" display label to avoid the clash with a
   bond capitalized interest fund.
C. [LIVE] Coverage sizing over the projection (extend DSCR sizer + newton_solve):
   test = stabilized year (today) / every year in a window / lowest year; named
   shortfall years may be carried by a reserve. Per-loan "counts in coverage"
   flag (combined-DSCR math for fixed debt already exists, cashflow.py ~3150).
D. Lien position + payment type (extend waterfall debt tiers): senior/junior;
   scheduled (today) / interest-only / pay from leftover cash (unpaid interest
   builds up; optional % of leftover cash) / all at maturity; forgiveness via
   existing forgivable_loan. Waterfall already pays min(available, due) and
   carries the rest -- build on that.
E. Linked loans (thin, on top of A): group loans into one issue so payments are
   planned together -- combined level payment, payoff order between members
   (taxable first). Also covers A/B notes.
F. Percent caps on what a source may fund (extend eligibility routing, which is
   yes/no today; borrow the dev-fee per-source cap pattern): cap = X% of the
   source's size for a cost group, excess flows to the next eligible source
   (2% tax-exempt COI rule; works for any similar limit).
G. Loan cost summary for any loan: all-in rate (TIC / all-in TIC / NIC),
   average life, duration; optional earnings-yield cap feeding B (arbitrage).

**Validation:** rebuild the DBC quote in the app after each slice; it must
reproduce DBC's schedule (DSRF $1,275,625, cap-I $549,508.91, annual DS rows,
par to the $5,000) -- page 4 of the PDF is the answer key. Existing engine
regression tests must stay green (defaults = today).

**Slice A as built:** carry.payments {interest_every_months, principal_every_months,
amortization level|equal_principal|custom, principal_schedule_pct, principal_round_to}
+ source.issue_price_pct (<100 only; premium deferred). Engine app/engines/loan_schedule.py;
cashflow routes ONLY loans with non-default payments through it. Sizer/DSCR/OR-basis/
fixed-debt/prepay read _custom_ds_factor (largest 12-month PI DS / 12). Waterfall DSCR
uses rolling 12-month sums when DS is lumpy; stabilization validator compares a payment
to the NOI it covers. OID = "{label} — Original Issue Discount" Use via the Total Finance
Costs %-of-principal path. Debt drawer has a Payments block. Docs FINANCIAL_MODEL §2.12.
Not done in A: par rounded to $5,000 denominations ("additional proceeds") -- fold into B
or C; the legacy simple-form per-phase payment_frequency selects (construction/operation)
are still ignored by cashflow -- unify with the new block later (check prod for non-monthly
values first). Note for B: OR on DS basis x 12 months already equals MADS for a level
custom-pay bond.

**Slice B as built (differs from plan, on purpose):** OperationalInputs
operation_reserve_sizing (months | max_annual_ds | tax_exempt_lesser_of | fixed),
operation_reserve_fixed_amount, operation_reserve_earnings_rate_pct; Model Settings
drawer (visible after deal setup). Earnings = "Reserve Interest Earnings" cash inflow
from the month after the reserve seeds to exit (not NOI, not DS). NOT built, and why:
a release setting (the reserve is pooled cash in this engine -- it already pays a final
maturity inside the horizon and returns at exit); "earnings stay in the fund" (would
break NCF = change in cash); earnings on the cap-I fund (float earnings already models
yield on unspent fully-drawn proceeds); renaming the PIK label (its Use line is already
"Capitalized Construction Interest", distinct). Cap-I fund = IR phase of N months on a
fully drawn loan (already supported; DBC $571,725 reproduced in
tests/engines/test_reserve_sizing_rules.py). ALSO CHANGED: custom-payment loans now
book monthly set-asides in the cash flow (bond-fund deposits) instead of lumpy
payments on due dates -- a coupon month was draining the reserve after seeding.
Carry to C: par rounded to $5,000 ("additional proceeds" -- DBC rounds up, excess is a
Use); tax-exempt reserve with several auto loans can leave a small S&U residue.

**Slice D as built:** lien position = Stack Position (already "1 = most senior";
orders debt tiers, capital calls, levered series) -- no new field. Payment types:
scheduled / interest-only / all-at-maturity already exist as carry types (pi,
io_only, accruing); forgiveness = exit type forgiven. NEW: "From leftover cash"
(source.leftover_cash {share_pct, compounds, rate_pct default interest_rate_pct}):
engine reads its carry as none for the run (in-memory, restored after), accrues
interest monthly, pays share% of positive cash interest-first in stack order,
repays the rest at sale. Same math in equity_flows (levered IRR, rollup) and the
waterfall debt tier; custom waterfalls get a tier auto-added. FINANCIAL_MODEL 2.13;
tests/engines/test_leftover_cash_loans.py; E2E test_debt_drawer_leftover_cash_roundtrip.
Known gap: the waterfall takes the asset-management fee before tiers, the levered
series does not (pre-existing).

**Slice E as built:** carry.payments.linked_issue (name, case ignored) +
payoff_order (1 first). Smallest level payment per principal interval that
retires the issue and each member by its own final maturity; interest on
every member, rest to principal in payoff order; issue principal rounded per
interval (lead member's round_to) -> within half a step of level. DBC MADS
$1,275,625 reproduced exactly (tests/engines/test_linked_loans.py), 2027B
130,000 in 2032. Engine: _linked_loans_overlay (in-memory custom schedule,
before and after sizing) + linked_factor for the sizer. Custom principal
schedules now keep 0 entries (prod had none). FINANCIAL_MODEL 2.14. Lead member
sets principal frequency; members keep rate, interest calendar, phases.

**Slice F as built:** source.fund_caps [{buckets (dev-fee basis buckets), max_pct}]
-- an auto-sized gap-fill loan funds at most max_pct% of its principal of those
Uses (Total Finance Costs includes its own %-of-principal FC, not OID); the
excess falls to equity (residual) and is written to source.fund_cap_excess,
shown in the drawer ("May fund at most X% of this loan toward <group>").
Engine _fund_cap_principal (iterated closed form). Not on the sizer fallback
branches or fixed-amount loans. FINANCIAL_MODEL 2.15; tests/engines/test_fund_caps.py.

**Slice G as built:** app/engines/loan_cost.py: arbitrage yield, TIC, all-in TIC, NIC,
average coupon, average life, duration (Macaulay at TIC), semi-annual bond
conventions; DBC page 2 reproduced to the last digit. Compute writes
source.loan_cost per loan / per linked issue over the full term (pre-funded
interest counted); drawer shows it. App has one finance-cost figure, so TIC =
arbitrage yield in the app and all finance costs go to all-in TIC. NOT built:
earnings-yield (arbitrage) cap on reserve earnings. Validation note for E: DBC
page 4 principal matches in 24 of 31 years (rest one $5,000 piece apart), MADS
exact. FINANCIAL_MODEL 2.16.

**Leftovers (Steph 2026-12-21: build all five; branch finance/bond-leftovers-250, one commit each, not yet released):**
1. Issue-price premium -- BUILT: a price above 100 (up to 150) writes a negative "{label} — Original Issue Premium" Use (the OID row with the sign flipped); the loan is sized smaller, stays at par, Sources = Uses. FINANCIAL_MODEL 2.12; tests/engines/test_bond_payments_compute.py, E2E test_debt_drawer_issue_price_premium_roundtrip.
2. Per-phase payment-frequency selects -- UI TIDIED, storage kept: the Payments block is the one control; the simple-carry phases' unread selects are hidden inputs carrying the stored value, with a note on a loan saved non-monthly. Folding old values into the Payments block would move those loans' numbers, so not done (prod not checked for non-monthly values; read-only query if wanted). FINANCIAL_MODEL 2.12; tests/api/test_phase_payment_timing.py, E2E test_debt_drawer_has_one_payment_frequency_control.
3. Earnings-yield cap on reserve earnings -- BUILT (alembic 0168, operational_inputs.operation_reserve_earnings_yield_capped, default off): ticked, the Operating Reserve earns at most the par-weighted arbitrage yield of the tax-exempt loans (none marked: all loans with a yield). Tax-check earnings warning reads the capped rate. FINANCIAL_MODEL §3 Operating Reserve + 2.16; tests/engines/test_reserve_sizing_rules.py, tests/api/test_reserve_settings_form.py, E2E test_reserve_settings_flow (extended).
4. Asset-management fee vs the levered series -- BUILT: equity_series takes asset_mgmt_fee_pct off each positive month's NCF before Found Money and leftover-cash loans, as the waterfall does; levered series by period = waterfall LP + GP on a fee deal, no-fee deals unchanged. Investor export gets an "Asset Management Fee" row in the Levered formula. Deals with a fee will show a lower levered IRR after recompute (a recompute of all deals is needed at release). Flagged: multi-property deals (waterfall uses the first property's %), and Appendix F.1.3 describes the fee as a % of EGI (conflict). FINANCIAL_MODEL 7.6; tests/engines/test_asset_mgmt_fee_levered.py.
5. S&U residue, tax-exempt reserve + several loans -- FIXED for the bond-style rules (max_annual_ds, tax_exempt_lesser_of). Reproduced first: not small -- $108K/$66K gaps with an LTV-capped senior + sized junior, $70K with a fixed series beside a sized one, on a $4M deal. Cause: the order the loans are sized in (a later gap-fill loan did not pick up an earlier capped loan's reserve share and finance costs) plus the sizer taking each loan's own least term while the write-back takes the issue's. Fix: _issue_reserve_terms (issue-wide least, per-term solves). FINANCIAL_MODEL 3 (Operating Reserve sizing rule); tests/engines/test_reserve_several_loans.py. Open (Steph): the same sizing-order gap under the default "months" rule (finance costs + reserve share of a capped first loan fall to equity) -- left as is, moves existing deals if fixed.

**Pending:** one slice per branch, worktree ../vicinitideals-worktrees/<slug>/. Nice-to-have: a second, different quote (bank loan,
quarterly pay) to prove the settings are general.
