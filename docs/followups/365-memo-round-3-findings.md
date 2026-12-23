# 365. Real-OM round 3 (12-23): findings

**Status:** DONE as a round 12-23 (lane memo-round3, branch `finance/memo-round3`, not pushed).
One fix committed (below); one question waits on Steph. Stopped after 4 memos: the last two
(Rio Vista, Chandelle) showed no new problem.

Four real OMs, each built through the OM review page's Build path with both agency bond
templates (fixed and variable rate), with the scratch memo runner (specs and reports in the
session scratchpad `memos/round3/`, not committed; OMs in data/om_corpus, never committed):

| Memo | City | Units | Price | OM NOI | Deal NOI (month 1 x 12) | Verdict |
|---|---|---|---|---|---|---|
| 004 Powell Heights & Powell Place | Portland | 29 | $5,795,000 | $360,356 | $410,179 | fix 1 |
| 092 Ford Street | McMinnville | 33 | $5,990,000 | $372,085 | $357,880 | question 1 |
| 039 Rio Vista Townhomes | Prineville | 22 | $4,450,000 | $284,783 (after reserves) | $284,780 | clean |
| 087 Chandelle | Salem | 33 | $4,500,000 | $273,830 | $273,831 | clean |

The Powell gap is as ruled: Portland is charged no property tax for the hold (+$51,273) and the
deal's replacement reserve is the larger of the OM's $200 and the organization's $250 a home
(-$1,450). Everywhere else in-place rent, other income, vacancy and expenses match the OM's
statement to the dollar.

Checked on every memo, both templates, and found right (the round 2 conventions hold):
closing month carries no loan payment; month 1 = OM prices, growth from month 2; 121 periods
(closing + 120), sale at the end of month 120 on month 120's NOI at the exit cap; total project
cost leaves out selling costs and the balance-only operating reserve; Sources = Uses to the cent
(no equity); senior bonds sized by coverage at the test rate (5.25% fixed, 6.05% variable = cap
plus fees) after the taxable loan's payment, LTV not binding; the "months" operating reserve
counts every loan payment and yearly fee (variable: the larger of that and operating costs, as
ruled); no tax escrow in McMinnville, Prineville, Salem; Portland's escrow held and handed back at
month 12; the rate cap repriced for its share of a term and the unspent escrow handed back;
refinance check passes; issuance costs over 2% are covered by the taxable loan.

Expected warnings seen (not findings): outside Portland/Eugene the "existing rental housing set
aside" bond check fails (no program, no set-aside), and the subordinate bonds' coverage runs under
1.0 in the early years (paid from leftover cash, so they accrue).

## Fixed (app pages, not the engine)

1. **"0.00%" levered return on a fully loan-funded deal.** Every bond deal has no equity in, so
   the engine stores a levered IRR of 0. The model builder says "No equity in"; the deals list,
   the deal page and the portfolio pages showed 0.00% and counted the 0 in their averages. They
   now say "No equity in" and leave it out of averages. Same commit: those pages formatted
   returns with a filter that multiplies anything at or under 1 by 100 (listing cap rates come
   either way), so a 0.8% return showed 80% and a 5% loss -500%; returns now show as stored.
   Commit `0a9fd8a58`, test `tests/api/test_no_equity_irr_display.py`. Not checked against
   production (look-only round): run the deals-list E2E after release.

## Noted, not changed

- Powell (Portland): 10 of 29 homes (the 600 sq ft one-bedrooms and the townhomes) rent above
  the Portland limit; the tax check still reads "29 of 29 homes are restricted" because the
  set-aside passes on the other 19 alone, so the round 2 soft flag (rents not cut) does not
  show. As ruled (P1: leave rents as is); wording only, if Steph wants it said every time.
- Powell's OM itself disagrees with its footnotes (utilities $39,380 in the table vs $36,823 in
  the note; advertising and admin labels swapped). The table was used: it adds up to the NOI.

## Question for Steph

1. **When the rent roll and the income statement disagree.** Ford Street's rent roll comes to
   $531,900 a year at today's rents; its income statement uses $574,020 less a $34,059 "loss to
   lease", which is $539,961. The deal follows the rent roll, so its income is about $8,000 a
   year under the statement and its NOI about $6,000 (1.6%) under the OM's. The review page
   flags the gap ("Rent roll x 12 matches gross rent"). Your "the statement is the truth" rule is
   applied today only when an OM prints rent ranges.
   (A) Scale each unit type's rent so they add up to the statement's rent, as for ranges: the
   deal matches the OM's NOI; the rents per home no longer match the rent roll.
   (B) Keep the rent roll: more cautious (what tenants pay today); the deal reads a little under
   the OM, and the review page keeps showing the gap.
