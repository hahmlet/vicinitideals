# 324. Real-OM round 2 (12-21): engine findings to verify and fix

**Status:** BUILT 12-22 (lane conventions-324, branch `finance/conventions-324`, not pushed): all
eight answers below are in the engine; see "Built" at the end. Earlier: VERIFIED 12-21 (lane
memo-fixes-321, branch `finance/bond-leftovers-250`), five fixes committed. Five real OMs (027 Driftwood Terrace
Milwaukie, 094 Rivercrest Sheridan, 020 Churchill Village Eugene, 001 Roseland Portland, 086
Pembrook Salem) built through both agency bond templates with the scratch memo runner (specs and
reports in the session scratchpad `memos/round2/`, not committed; OMs in data/om_corpus, never
committed). In-place income and NOI matched every OM.

## Verdicts

- **P1 (Eugene untaxed without rent cuts): RULED.** Steph: "Rent caps on no-tax bond deals: leave
  as is." Only the soft flag was added: the residential-rental check still passes, but its notes
  say it rests on rent cuts the cash flow does not make (Churchill: 109 of 126 homes). `d3f6bac30`,
  wording `03059c417`.
- **P2 (Portland program-end warning vs. cash flow): CONFIRMED, fixed in words.** The no-tax loan
  takes the tax out of every month (the gate is "a known program covers the city": in Portland
  that is only NPLTE, which ends June 2033), so the tax never returns; the warning said it did.
  The warning now says what the cash flow does. No number changes. `74f2ad012`, `03059c417`.
  Whether the tax *should* return after 2033 is question 7.
- **S1 (payment in the closing month): CONFIRMED, convention.** Month 0 (closing, no income)
  carries a full payment; the reserve held is short by exactly it (Driftwood $116,336 - $99,669.50 =
  $16,666.50; Churchill $428,062.50 - $340,182.43 = $87,880.07) and year 1 pairs 11 months of NOI
  with 12 payments. The Crenshaw / OS rebuild tests line bond years up from month 0. Question 1.
- **S2 (121 operating months; second cap at month 120): CONFIRMED.** The cap bought for one month
  at the whole price was a bug: a cap bought for less than a full term now costs its share
  (Churchill handback $94,412.50 -> $265,807.50; Driftwood $17,848 -> about $50,250). `02c06abd1`.
  The sale month carrying a full month of rent and a payment is the timeline's design (acquisition
  1 month + 120 stabilized + 1 exit month that operates; FINANCIAL_MODEL B.4 and Hold Period):
  convention, question 2.
- **S3 (what total project cost includes): CONFIRMED, convention.** The engine sums every outflow
  capital event, so it counts the sale-month selling costs (Driftwood $167,733.53) and leaves out
  the operating reserve (a "balance-only" line, by design). The written definition (FINANCIAL_MODEL
  section 1) says exit-phase costs are not project cost, so the engine and its doc disagree on the
  selling costs. Question 3.
- **S4 (month 1 grown by a month): CONFIRMED, convention.** Growth is by calendar month from
  closing (period 0 = OM prices), so month 1 is one month of 3% above the OM (~0.25%). Question 4.
- **S5 (operating reserve basis): CONFIRMED, convention.** Under the "months" rule the basis is the
  engine-sized loans' current payment only: no yearly fees, no fixed taxable loan (Churchill
  $71,344/mo counted vs $87,880 paid). Question 5.
- **S7 (cryptic "Not shown for: <name>."): CONFIRMED, fixed.** Plain words: why it fails and where
  to state a set-aside; the property note adds when no program is known in its city.
  `99f394200`. The six-month tax escrow raised and handed back at month 12 where no exemption is
  expected: question 6 (changes numbers; not ruled).
- **S8 ("Debt Service (Stage 1A placeholder)"): CONFIRMED, renamed "Debt Service".** Only three
  tests read the name (no exporter, template or query). `258c0963a`.
- **S6 (default exit cap 5% below going-in caps): NOT A BUG** (template default, expected).

## Questions for Steph (recommended first)

1. **The first loan payment.** The model charges a full loan payment in the month the deal closes,
   before any rent comes in. Real loans usually make their first payment a month later.
   (A) First payment one month after closing: the first year's coverage and the reserve read true;
   every deal's numbers move a little and the precedent rebuilds are re-lined up.
   (B) Keep it: nothing moves, but year 1 keeps pairing 11 months of rent with 12 payments.
2. **The sale month.** A ten-year deal collects 121 months of rent: the sale month gets a full
   month of rent and a loan payment on top of 120 months.
   (A) The sale happens at the end of month 120, with no extra month: a ten-year hold is exactly
   ten years; every deal loses one month of rent and payment and its sale is priced a month earlier.
   (B) Keep it: nothing moves; every deal keeps one bonus month.
3. **Total project cost.** It counts the selling costs paid at the sale ten years later and leaves
   out the operating reserve; the written definition says sale costs are not a project cost. The
   return on cost reads low because of it.
   (A) Leave the selling costs out, as written: cost reflects only buying and setting up; only the
   cost figure and return on cost move. (B) Leave them out and count the reserve in: more cautious
   return on cost, though the reserve comes back at the sale. (C) Keep as is.
4. **The first month's growth.** Month 1's rent and costs are already grown by a month of yearly
   growth (about 0.25% above the OM). (A) Month 1 equals the OM, growth starts after: matches the OM
   and is slightly more cautious; every deal moves down about 0.25%. (B) Keep: the OM is taken as
   of closing day and the first month is a month later.
5. **What the operating reserve covers.** "Six months of the payment the loan makes now" counts only
   the senior bonds' interest today, not their yearly fees or the small taxable loan.
   (A) Six months of everything the property pays its lenders each month: covers what really goes
   out; more to raise (Churchill about $428k -> $527k). (B) The senior bonds' payment and their
   yearly fees only (Churchill about $500k). (C) Keep as is.
6. **The tax escrow where no exemption is expected.** In Milwaukie, Sheridan and Salem the deal now
   pays its tax, as ruled, but still raises six months of tax at closing and gets it back after a
   year, as if an exemption were coming. (A) Drop that escrow there: less to raise, no made-up refund.
   (B) Keep it but hold it until the sale, like a lender's tax deposit: more cautious on cash, more
   to raise. (C) Keep as is.
7. **Portland's program ends June 2033.** A no-tax bond deal in Portland is charged no tax for the
   whole ten years (the warning now says so). (A) Keep it untaxed for the whole hold, as ruled for
   Portland: assumes the program is renewed or another exemption applies. (B) Charge full tax from
   July 2033: more cautious; Roseland loses about $57k a year in its last years and in its sale price.

## Steph's answers (12-21/12-22) -- build next, every deal moves at its next Calculate

1. First loan payment: one month after closing (not in the closing month).
2. Sale month: the sale happens at the end of month 120 (a ten-year hold is exactly ten years).
3. Total project cost: leave the sale's selling costs out (as FINANCIAL_MODEL defines it).
4. Month 1 equals the OM (growth starts after month 1).
5. Operating reserve "six months of today's payment" covers everything paid to lenders each month
   (all loans' payments and their yearly fees).
6. Tax escrow on a deal charged tax ("Charge the tax" cities): drop it.
7. Portland after June 2033: ruled already (Portland stays untaxed for the hold).
8. (from 250 leftover 5) Two auto-sized loans where a lender limit holds the first back: fix for every
   reserve rule, not only the bond-style ones.

## Built (12-22, conventions-324) -- every deal moves at its next Calculate

Commits: 3 `920f877b2`, 6 `f51dc9b9a`, 5 + 7 `09e1840d6`, 1 + 2 + 4 `cf856fc08`.

1. **First payment a month after closing.** The closing month pays no loan, no yearly fee, and
   nothing builds up on a leftover-cash loan; loan month 0 is month 1; pre-funded construction
   interest is sized from month 1 too (the closing month is no month of interest); projection
   year 1 is months 1-12. The operating reserve is held in full (Driftwood $116,336, was $99,670).
2. **The sale ends month 120.** The exit month is the hold's last month (the stabilized phase is
   one month shorter): 121 periods, 10 projection years; the sale month operates, pays and sells;
   hold length is still the user's setting. Driftwood sale $8,386,677 -> $8,345,466.
3. **Project cost leaves out the sale's costs** (exit-phase outflows). Driftwood $5,285,434 ->
   $5,097,650 (selling costs $167,734 and the dropped tax escrow $19,600 out).
4. **Month 1 equals the OM.** Growth counts from month 2 (rents, costs, lender NOI, refi added
   tax, lease-up, affordable test, catch-up years). Driftwood month 1 gross $49,116 -> $48,995.
5. **"Months" reserve = everything paid to lenders each month** (every scheduled loan's current
   payment and its yearly fees). Churchill reserve $428,063 -> $526,099 (6 x $87,683).
6. **No tax escrow where the deal is charged its tax.** Driftwood (Milwaukie) $19,600 less to
   raise. Portland's escrow is unchanged (a known program runs there).
7. **Held-back first loan, every reserve rule.** Under "months" the next loan now funds the held-
   back loan's finance costs and its reserve share; Sources = Uses within a dollar.
8. Portland after 2033: no change (ruled).

Found, not changed: the CDC of Oregon contractor variant repays the contractor's junior bonds
$72,000 short of par plus interest at P4's sale (before and after this change alike); the legacy
flat tax/insurance amounts are still charged in the closing month.
