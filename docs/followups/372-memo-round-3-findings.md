# 372. Real-OM round 3 (12-23): findings

**Status:** DONE as a round 12-23 (lane memo-round3, branch `finance/memo-round3`, not pushed).
One fix committed (below); Steph's answer to the one question is built (below). Still open:
the deals-list E2E against production once the branch is released. Stopped after 4 memos: the
last two (Rio Vista, Chandelle) showed no new problem.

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

## Answered: when the rent roll and the income statement disagree (Steph 12-23)

Ford Street's rent roll comes to $531,900 a year at today's rents; its income statement uses
$574,020 less a $34,059 "loss to lease", which is $539,961. Steph: **"Keep rents the same, add
the difference in income as an 'other' income line."**

Built (commit `01f83f57d`, `app/services/om_rent.py` `rent_gap`):

- The reader now reads a statement's loss to lease / concessions as its own field
  (`loss_to_lease`); the EGI, NOI and rent roll checks take it off the rent.
- After the existing rent rules, each unit type keeps its rent and the statement's rent (less
  loss to lease) minus the units' rent a year becomes one other-income line, ticked on the
  review page with where it came from: "Rent difference (statement above the rent roll)", or
  "Loss to lease (statement below the rent roll)" with a negative amount. No line within the
  rent roll check's tolerance (0.5% of gross rent), when rents are printed as ranges (their own
  rule, unchanged), when a unit has no rent at all, or for another set of numbers (fitted to its
  own rent as before). A vacant unit the statement leaves out keeps its market rent (12-14 rule).
- The rent roll check then says the difference was added as that line instead of flagging it.
- The line is not counted as the statement's other income. Steph 12-26 ("Yes, take vacancy
  off it"): it is rent, so the deal's vacancy comes off it as off the unit rents (the build and
  the OM merge give it the rent's Stabilized Occupancy, 95% by default; printed other income
  stays at 100%). Applies to new OM reads and builds; no production deal carried the line on
  12-26, so nothing existing needed changing.

Ford Street through the bond templates: before, deal NOI (month 1 x 12) $357,880 against the
OM's $372,085; after, $365,941 (both templates; the
bond sizes up a little with it). The OM's $372,085 is before its $8,250 reserve, so $363,835 the
deal's way: the deal now reads $2,106 above it, because the statement takes its 5% vacancy on the
full $574,020 before the loss to lease, while the deal takes 5% on the rent roll's rent and none
on the difference line (other income is not reduced by vacancy).

**12-23 live:** released (6ce2507d6); deals-list/portfolio returns checked on production by `tests/e2e/test_deals_list_irr.py` (passed). Steph 12-26 answered the vacancy question: yes, vacancy comes off the rent-difference line (built on finance/rent-gap-vacancy; Ford Street then reads ~$1,700 above the OM instead of ~$2,100).
