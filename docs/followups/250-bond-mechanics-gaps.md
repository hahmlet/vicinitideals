# 250. Bond financing mechanics the engine does not model (DBC Finance CDCO sizing, 11-23-26)

[Claude] [Steph: pick which pieces to build first] -- finance; Steph named finance 2026-12-08.

**Source.** Investor pricing quote: "CDCO Sizing (reduced project seller's note) 11-23-26.pdf"
(DBC Finance, Public Finance Authority Affordable Housing Revenue Bonds, Series
2027A tax-exempt $14.73M + 2027B taxable $430K, dated 01/15/2027, final 2062).
Steph: mechanics only, not the numbers. Gap review done 2026-12-08 against
docs/FINANCIAL_MODEL.md, app/schemas/capital.py, app/engines/cashflow.py,
waterfall.py, interest.py. Nothing built yet.

**Missing (most effect on sizing first):**
1. Debt Service Reserve Fund -- sized to max annual debt service (federal
   lesser-of: 10% of proceeds / MADS / 125% of average annual DS), funded from
   bond proceeds, locked, earnings (here 2%) credited against DS every year,
   released to pay the final maturity. Engine has only Operating Reserve
   (N months of DS, released at exit, no earnings, no final-payment release).
2. Year-by-year coverage sizing -- par sized so every bond year clears coverage
   against a multi-year NOI projection (quote: 5 IO years, then level DS; year-1
   shortfall at 64% coverage carried by the cap-I fund). Engine sizes DSCR
   against one stabilized NOI. IO-then-amortize itself is supported.
3. Bond payment calendar -- semi-annual interest, annual principal on a bond
   year (Jan 15), principal in $5,000 denominations (leftover "additional
   proceeds"), level total annual DS via term-bond sinking-fund installments.
   Engine pays monthly mortgage-style P&I (payment_frequency on carry is read
   by the waterfall only, not cashflow). See memory broker-bond-workbook:
   broker sizing uses the ANNUAL payment factor.
4. Capitalized interest fund as a set number of coupons (quote: first 6-month
   coupon) with earnings on the unspent balance. Engine's Interest Reserve runs
   loan start -> Stabilization; engine's "capitalized_interest" carry means PIK
   (added to balance) -- a naming clash to resolve before building.
5. Original issue discount -- priced at 94: DS owed on par, cash = par x price;
   coupon 7.5% vs yield 8.014%. Can be faked today as a %-of-principal finance
   cost (sources/uses tie); no native par-vs-proceeds display.
6. Two series in one issue -- different rates and final maturities, one combined
   level DS schedule, taxable retired first. Engine: two independent loans.
7. Tax-exempt 2% cost-of-issuance cap -- COI paid from tax-exempt proceeds
   capped at 2%; excess from taxable series or equity (quote: $17,676 equity).
   Engine's eligibility routing is yes/no, not a percent cap.
8. Bond statistics -- TIC, NIC, all-in TIC, arbitrage yield, average life,
   duration, bid price. Reporting only, except arbitrage yield caps reserve and
   cap-I fund earnings that can be kept (rebate rule) -- ties to 1 and 4.

**Partly covered:** Seller's note ($4.8M) -- subordinate debt with accruing
interest paid from leftover cash is close to the waterfall's accruing debt
tier; needs the note's terms (rate, current pay vs surplus cash, maturity,
forgiveness) and bond DSCR must exclude it.
**Covered:** Energy Trust (grant), equity plug, underwriter's discount
(%-of-principal fee), 30/360 day count, IO-then-amortize schedule.

**Decision pending (Steph):** which pieces to build, in what order. Recommended
order: 1 + 3 together (reserve + bond calendar), then 2, then 5/4, then 6/7, 8 last.
Each piece is engine work -> its own branch/worktree (ask first), tests in
tests/engines/, FINANCIAL_MODEL.md updated.
