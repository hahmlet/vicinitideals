# 290. Reserves on Freddie Mac deals: what OMs say, and how the deal models them

[Claude] -- finance; Steph asked 2026-12-17 for a design, then ruled the same
day (see "Steph's rulings"). Part of the Freddie work (item 285). All
four steps of the build order are built; what is left is the release and
the limits listed under each step.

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

## Steph's rulings (12-17)

- "For OMs, the reserves are going to depend on the financing structure.
  I've yet to see an OM offer a reserve, so I think it's safe to say we're
  acquiring the building at 0 reserves and it must be built out of debt
  proceeds. If OM does offer reserves acquired as part of purchase price, we
  can use those." So: every reserve balance starts at $0 at closing and is
  funded from the loans; a reserve account that an OM says transfers with
  the purchase would be the opening balance (none seen yet; not read today).
- a. Replacement reserve money at the sale: assume it is all spent on the
  building unless capital items are entered. Agreed.
- b. When an OM states a yearly reserve: the larger of the OM's figure and
  the organization's standard. Agreed.
- c. Build order: Steph does not mind. Claude's order below.

## Build order and status

1. BUILT 12-17 (not yet released): a reserve line is never an operating
   expense; it raises the deal's per-unit reserve to the larger figure.
   `app/services/replacement_reserve.py`, used by the import step, the OM
   build and the OM merge (a deal built earlier gets its old reserve expense
   line taken out by the next merge). Review page carries a one-line note.
   Tests in `tests/api/test_om_build.py` and `tests/api/test_om_merge.py`.
   FINANCIAL_MODEL "CapEx Reserve" and section 3 corrected.
   FOUND WHILE BUILDING, and it corrects the inventory above: on a deal
   made by the import step or the OM one-click build the unit count
   (`unit_count_new`) was never filled in, so units x the per-unit reserve
   was $0. Such a deal took the reserve once (the OM's line, as an expense)
   or not at all (no line in the OM), not twice. Fixed going forward: the
   unit count follows the rent roll on import, build and merge. LIVE DEALS:
   15 properties in rockwood-cdc have a rent roll and a unit count of 0 (4
   built 12-17/12-18, 11 from June to October), so they carry no
   replacement reserve. `app/scripts/backfill_unit_counts.py` fills the
   count from the rent roll; each deal's numbers move at its next
   Calculate. STEPH 12-17: "I'm not worried about the historic
   properties". Left as they are; do not run the script, do not re-ask.
   Limits: no unit count -> the line stays an expense; cloning a deal resets
   the per-unit figure to the standard; deals already built keep their
   double count until a merge or a hand edit (no data migration: Steph said
   earlier they do not care about historic deals).
2. BUILT 12-17 (not yet released): a reserve fund held for one loan
   (proposal 6). On the loan: months of its own payments, or a set amount.
   A cost line "<loan> — Reserve Fund" at closing, so the financing is
   sized to raise it; released when the loan is paid off (refinance or
   sale). `app/engines/reserve_fund.py` + `cashflow.py`
   (`_write_reserve_fund_lines`, `_release_reserve_funds`); drawer section
   "A reserve fund held for this loan"; presets keep the months and drop
   the dollars. FINANCIAL_MODEL 2.28. Tests: `tests/engines/
   test_reserve_fund.py`, `test_pooled_issue.py` (three), the drawer test in
   `tests/api/test_ui_eligibility_editors.py`, `test_lender_program.py`,
   `test_bond_template_build.py`, and the junior-bond E2E round trip.
   The precedent's two mezzanine reserves are each exactly a year of
   interest, so the bond template now gives its two mezzanine series
   `{"months": 12}` as a placeholder (production copy needs a re-seed with
   `--replace`). The deal-wide Operating Reserve tick of 2.27 stays as it
   is (the precedent had both kinds).
   Limits: the fund earns nothing (the proposal said it would; not built,
   say if wanted); it never covers a shortfall; not reduced as the loan
   pays down; "funded from that loan's proceeds" is by sizing, not by
   routing (the whole stack pays every cost, as everywhere in the engine).
3. BUILT 12-17 (not yet released): the replacement reserve as an account
   (proposal 4). Per property: an opening deposit at closing (a cost the
   financing raises; $0 by default) and planned capital items by year.
   With no items nothing changes (treated as spent). With items: each is
   paid from the balance, the part the balance cannot cover comes out of
   that month's cash, and what is left returns with the sale.
   `app/engines/reserve_account.py` + `cashflow.py`
   (`_write_reserve_opening_line`, `_run_replacement_reserve`); migration
   0167 (`operational_inputs.replacement_reserve_plan`,
   `operational_outputs.replacement_reserve_account`); Operating Expenses
   tab, "Replacement reserve account". FINANCIAL_MODEL 2.29. Tests:
   `tests/engines/test_reserve_account.py`,
   `test_reserve_account_engine.py`, `tests/api/test_reserve_plan_panel.py`,
   `tests/e2e/test_reserve_account_flow.py`.
   Limits: earns nothing; returned at the sale even if a refinance comes
   first; no approval lag; items are not escalated; a reserve account an OM
   says transfers with the purchase is typed in as the opening deposit by
   hand until step 4 reads it.
4. BUILT 12-17 (not yet released): the OM reader has three more fields
   (replacement reserve per year, per unit, and a reserve balance sold with
   the property). Where the reserve sits and whether the OM's NOI is before
   or after it are worked out in code from the printed figures, not asked
   of the reader (`replacement_reserve.om_basis`). The review page shows a
   "Replacement reserve" note under the numbers: where the OM puts it, what
   the deal sets aside, and the OM's NOI counted the deal's way, flagged
   amber when the two NOIs are more than 2% apart. At Build a reserve
   stated outside the expense lines sets the per-unit reserve (larger-of
   rule) and a balance sold with the property becomes the reserve
   account's starting balance at no cost (`transferred`, editable on the
   Operating Expenses tab). Tests: `tests/services/test_om_reserve_basis.py`,
   `tests/api/test_om_build.py`, `tests/api/test_email_om_review.py`.
   Limits: the note is worked out when the page opens and does not follow
   edits typed on the page; the OM merge does not carry the stated reserve
   or the balance into a deal built earlier (hand edit); OMs read before
   this have no value in the three new fields until read again.
