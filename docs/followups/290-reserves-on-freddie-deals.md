# 290. Reserves on Freddie Mac deals: what OMs say, and how the deal models them

[Claude] [Steph] -- finance; Steph asked 2026-12-17 for a design, not a build
yet. Part of the Freddie work (item 285). Waits on Steph's three decisions at
the end.

## Steph's model (their words, 12-17)

- Freddie's required reserves (replacement reserve, any upfront repair escrow)
  are not borrowed money. They are the borrower's cash, held by the servicer;
  whatever is left is returned at payoff or maturity. They do not lock in the
  loan (early payoff depends only on prepayment terms).
- The deposit at closing is a use in sources and uses, payable from loan
  proceeds (if the loan sizes up), tax credit equity, grants or sponsor cash.
- Monthly deposits come out of operating cash flow and sit beside debt
  service; underwritten as a per-unit-per-year amount below NOI.
- Draws for approved capital items carry no penalty; needs lender approval,
  has a reimbursement lag, and cannot cover operating shortfalls. Restricted
  cash, not liquidity.
- A debt service reserve fund on the bonds is different: often funded from
  bond proceeds (borrowed), usually released when the bonds are redeemed.

Asked for: how OM ingestion should capture reserves, how the engine should
model them, and where the code already does or does not handle it.

## What the code does today (inventory 12-17; verify lines before relying)

OM reading
- Captures nothing about reserves: `app/services/om_reader.py` has 30 fields,
  none a reserve; the prompt never mentions reserves or above/below NOI. The
  only trace is the expense category name "CapEx Reserve" (`OPEX_CATEGORIES`).
- FAULT, double count: an OM line "Replacement Reserves" becomes an ordinary
  operating expense labelled "CapEx Reserve" (`email_ingest._om_line_result`
  -> `om_build.om_rows` -> `proforma_lines.write_proforma_lines`), and the
  new deal ALSO gets the per-unit reserve from settings
  (`capex_reserve_per_unit_annual`, system default $250). Taken twice: once
  above NOI, once below. No guard. The lender's reserve floor only sees the
  per-unit input, not such a line.
- The OM's stated NOI is checked against the OM's own figures
  (`om_checks.run_checks`) and stored on the opportunity; nothing compares it
  with the NOI the built deal computes, so a reserve sitting on the other
  side of the line never shows.

Engine
- Replacement reserve = `capex_reserve_per_unit_annual`: units x rate / 12,
  growing with expenses, in lease-up / stabilized / exit months. The engine's
  NOI is AFTER it (`noi = EGI - opex - capex_reserve`). The money is not
  tracked: no opening deposit, no balance, no draws, nothing returned.
- Lender's NOI: `underwriting.replacement_reserve_per_unit` is a floor on top
  of the deal's own per-unit reserve (FINANCIAL_MODEL 2.18).
- "Operating Reserve": one engine-written cost line, sized by months of
  carrying cost or by a bond rule from 250 B (`max_annual_ds`,
  `tax_exempt_lesser_of`, `fixed`, `months`), can earn interest. It covers
  operating shortfalls. Until 12-17 never handed back; now a tick on a loan
  (`reserve_returned_at_payoff`, FINANCIAL_MODEL 2.27) borrows it in full and
  returns it at the sale. It is the nearest thing to a bond reserve fund, but
  there is one per deal, it is not tied to a loan's own payments, and it is
  still called "Operating Reserve".
- No repair / capital-improvement, tax or insurance escrow as a thing of its
  own: each is a plain cost line (spent, never returned).
- A cost can be tied to a source only for capped grants and the draw tool
  (`source_routing.py`); otherwise every cost is funded by the whole stack.
- DOC FAULT: FINANCIAL_MODEL section 3 says the Operating Reserve is
  "released as part of the exit cash flow"; the code never did (2.27 says so).

## Proposal (given to Steph 12-17)

OM reading
1. Three new captured facts: the stated replacement reserve (yearly dollars
   and per unit), where it sits (inside expenses above NOI / below NOI / not
   shown), and whether the OM's NOI is before or after reserves.
2. A reserve line never becomes an operating expense. It sets the deal's
   per-unit reserve instead (ends the double count).
3. Review page: the OM's NOI and the deal's NOI on the same basis, with a
   flag when they differ by more than a set margin.

Engine
4. Replacement reserve gets a balance: opening deposit at closing (a cost,
   funded like any other), monthly deposits (exists), planned capital items
   drawn from it, what is left returned when the loan is paid off. Never
   covers an operating shortfall.
5. Repair escrow: a cost at closing, spent on the repairs (today's
   behaviour); no new mechanism unless a deal needs the cushion returned.
6. Bond reserve fund per loan: sized on that loan's own payments (months or
   a year's interest), funded from that loan's proceeds, earns interest,
   released when that loan is paid off. Replaces stretching the one
   "Operating Reserve" to do both jobs (Crenshaw had two debt service
   reserves AND an operating reserve fund).
7. Fix the doc contradiction.

## Decisions waiting on Steph

a. Replacement reserve money at the sale: assume it is all spent on the
   building unless capital items are entered (recommended; today's result),
   or always return the unspent balance.
b. When an OM states a reserve: use the larger of the OM's figure and the
   organization's standard (recommended), the OM's figure, or always the
   standard.
c. Build order: OM double-count fix first (small), then the per-loan bond
   reserve fund, then the replacement reserve balance (recommended).
