# 250. Bond financing mechanics the engine does not model (DBC Finance CDCO sizing, 11-23-26)

[Claude] [Steph: GO + worktree OK] -- finance; Steph named finance 2026-12-08.

**Source.** Investor pricing quote: "CDCO Sizing (reduced project seller's note) 11-23-26.pdf"
(DBC Finance, PFA Affordable Housing Revenue Bonds, Series 2027A tax-exempt
$14.73M + 2027B taxable $430K, dated 01/15/2027, final 2062). Steph: mechanics
only, not the numbers. Nothing built yet.

**Steph 2026-12-08 direction:** build it generically -- any deal can use the
same structure, nothing deal-specific; enhance existing pieces rather than
build from scratch. Seller's note can be senior or junior (usually junior), so
no "seller note" type: it is an ordinary loan using the settings in D.
Every new setting defaults to today's behaviour, so existing deals do not move.

**Revised plan (slices, in order):**
A. Loan payment settings (extend the carry schedule): payment frequency for
   interest and for principal separately (monthly/quarterly/semi-annual/annual;
   carry.payment_frequency exists but only the waterfall reads it); amortization
   shape: mortgage-style level P&I (today) / level total annual payment / typed
   principal schedule; principal rounding increment ($5,000 bonds); issue price
   below/above face folded into the existing %-of-principal finance-cost divisor;
   par vs cash received shown on S&U.
B. Configurable reserves (extend Operating Reserve + Interest Reserve, no new
   reserve types): sizing rule (months of payment = today / largest year's
   payment / federal lesser-of 10% proceeds, MADS, 125% avg / fixed $); funded
   by; earns interest y/n, rate, earnings go to (reduce payments / operations /
   stay in fund) -- reuse app/engines/float_earnings.py math; release (at sale =
   today / applied to final payment / at a milestone). Interest reserve: fixed
   number of payments (schedule duration "months" already exists) + earnings.
   Rename the PIK "capitalized_interest" display label to avoid the clash with a
   bond capitalized interest fund.
C. Coverage sizing over the projection (extend DSCR sizer + newton_solve):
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

**Pending:** Steph GO + worktree OK (engine work -> ../vicinitideals-worktrees/bond-mechanics/,
one slice per branch). Nice-to-have: a second, different quote (bank loan,
quarterly pay) to prove the settings are general.
