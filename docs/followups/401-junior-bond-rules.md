# 401. Junior bond rules the model can't represent yet (from five closings' junior papers)

**Tags:** [Claude] [finance]

**Status:** BUILT 12-26 on branch `finance/junior-rules-401` (worktree
`../vicinitideals-worktrees/junior-rules-401`, from finance/junior-papers-314 + main), not yet
merged or deployed. Steph 12-26: "Build all of them". Engine math: FINANCIAL_MODEL §2.34.

Found by 314: the junior offering memoranda of 4252 Crenshaw, Evergreen Heights, Elliot
Baymeadows, Paddock Club & Fairways and Clipper Cove (answer keys in the session scratchpad
`os_<deal>/answer_key_junior.md`).

Built, each an opt-in key on a junior loan's `leftover_cash`, off by default:

1. Interest earned on the reserve funds, counted in the cash the junior share is taken of
   (`reserves.earnings_rate_pct`), at the rate entered on the loan.
2. A junior paid down on a printed target schedule from cash, interest then on the lower
   balance (`target_balances`): Clipper and Evergreen Class A, Crenshaw B-2.
3. A current-pay rate below the accruing rate (`current_rate_pct`), the excess going to pay
   down loans marked `redeemed_from_surplus` (the Surplus Fund: Class A, then Class B).
4. Overdue interest at the coupon plus a spread (`overdue_spread_pct`).
5. Reserves released at the end of the term (`reserves.released_at_payoff`).
6. Several fees behind a loan (`fee_after` as a list) and a deposit ahead of it
   (`deposit_before`): Paddock's three fees and its $50-a-unit capital deposit.

Not a gap, not built: the projections pay juniors and fees partly from the owner's share
(Elliot, Paddock, Crenshaw 25%; Evergreen 15% years 1-2). The legal documents pay them from the
junior share, which is how the rebuild tests are entered.

Matches now (rebuild tests): Clipper Class A interest $1,141,500 (year 2) to $1,007,438
(year 9), balance $13,250,000 after year 9, coverage 2.16x; Evergreen 2.10x and its Class B
from year 4; Elliot 2.10x (was 0.055x low); Paddock 1.54x and its Class B from Available Cash
Flow to the dollar. Still different: Elliot's and Paddock's printed Class B and fees use the
owner's share; Crenshaw's indenture puts the administrator fee ahead of B-2, so B-2 lags its
printed paydown (a second test with the fee where the projection has it follows the print
within $35,000, the rest from the engine's full first year).

Next: merge and deploy with the 314 branch.
