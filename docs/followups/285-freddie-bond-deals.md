# 285. Model Freddie Mac credit-enhanced 501(c)(3) bond deals

[Claude] [Steph] -- finance; Steph named it 2026-12-17 by handing over the
outline, kept verbatim beside this file:
[285-freddie-bond-deals-outline.md](285-freddie-bond-deals-outline.md)
(twelve areas, ten suggested slices, ground rules carried over from item 250:
generic, extend before adding, every new setting defaults to today's
behaviour, Freddie's numbers are editable settings with a "placeholder" mark).

**Status:** GO 12-17 (Steph's three answers below). Slices 1 (annual fees on a loan's balance) and 2 (the lender's own NOI + lender presets) LIVE 12-17. Slice 3 (the lender's own sizing tests) and the refinance check LIVE 12-17 (58e585893). Slice 5 (juniors) + slice 8 (4252 Crenshaw rebuilt and matched) LIVE 12-17 (65b741e18); slice 6 (limits across all the loans) + saved templates dropping property-only loan figures LIVE 12-17 (a86a533b2); prod E2E test_loan_payments_flow 8/8. Match shown to Steph 12-17. The bond deal template (percent-of-price loans, gap-filling sponsor piece, placeholder marks) LIVE 12-17 (1f991d8fd) and installed in rockwood-cdc as "Agency bond deal (placeholder numbers)". The sponsor earnings table LIVE 12-17 (447f1d367, migration 0165; prod E2E test_loan_payments_flow 9/9); template re-installed with its two sponsor marks. "Where each year's cash goes" table LIVE 12-17 (6bfe70ee8, migration 0166; prod E2E test_loan_payments_flow 9/9, test_deal_lifecycle 9/9). RELEASED 12-18 (9dc11beaf, migration 0167; prod E2E test_loan_payments_flow 10/10, test_deal_lifecycle 9/9, test_reserve_account_flow 1/1, OM review 3/3): several properties under one issue, the reserve handed back at payoff or refinance, a reserve fund per loan, the replacement reserve account, the OM reserve reading (item 290, now closed), coverage for all the debt, the bond tables in the workbook, and the loan replaced when the lender's commitment ends. Template re-installed in rockwood-cdc 12-18. Found by the live tests and fixed, LIVE 12-18 (f2e89ae38; prod E2E 11/11): a source with no exit terms was copied onto a new property as an empty set, which stopped that deal's sources listing and lost each Calculate's snapshot (test deals only; no real deal held one). STEPH 12-18: next = new-construction bond deals (forward commitment, outline area 10); the template stays with the replacement NOT ticked. Area 10 (a loan that converts part-way) LIVE 12-18 (ef899d3fa; prod E2E test_loan_payments_flow 11/11, test_deal_lifecycle 9/9, test_reserve_account_flow 1/1); see AFTER THAT item 3. STEPH 12-18 (second question): next = a ready-made new-construction template. LIVE 12-18 (22526b26b; installed in rockwood-cdc; prod E2E test_bond_construction_template_flow 1/1, test_loan_payments_flow 11/11, test_deal_lifecycle 9/9, test_unified_wizard_flow passed). See Build log at the end.

## Outline checked against the app (12-17)

Where the outline's picture of the app is off:

- Area 1, lender program: the app already has saved lender presets a loan
  picks -- Source Vehicles (`app/models/source_vehicle.py`, org or user scope:
  rate, IO months, amortization, carry type, fee terms; `debt_terms[...]
  .vehicle_id`). A Freddie program is new fields on that, not a new settings
  family and not the NPLTE rule sets.
- Area 8, replacement reserve: `capex_reserve_per_unit_annual` is already a
  per-unit deduction below NOI in operating phases (FINANCIAL_MODEL "CapEx
  Reserve"). Missing: an opening deposit, and its place in the lender's NOI.
- Area 4, annual fees on the balance: genuinely new. `fee_terms` on a loan is
  the developer-fee-per-source rule, not a balance fee.
- Area 2, lender NOI: genuinely new and the largest piece -- today one NOI
  feeds both sizing and cash flow.
- Area 3: no appraised-value input exists (value is cap-rate only). Sizing
  rate (coupon + fees) and "amortizing payment during IO" are new switches on
  the existing dual-constraint + every-year coverage sizer (2.8, 2.8.1).
- Areas 5, 8 (tax escrow), 10: new, on top of balloon tracking / refinance
  events (2.9, 2.10) and the reserve settings from 250 B.
- Areas 6, 7, 9, 11: mostly settings on what 250 D/E/F and the multi-project
  engine built; the surplus-cash definition and the 25% / combined-LTV checks
  are the new parts.
- Ties to item 268: a Freddie structure saved as a Scenario Template is then
  one pick on the OM review page's "Build the deal".

Tension to carry as a switch, not to settle in code: Steph's standing ruling
carries property tax at $0 in deal models; Freddie sizes on full assessed tax
unless the exemption qualifies (Guide 8.19). The lender NOI needs its own
"tax if not exempt" figure.

## The Freddie bible

Found 12-17 (see "Answer key found" in the build log): the repo
hahmlet/fundingoregon now holds `freddie-ce-bible/`, cloned beside this
repo. Every rule is checked against it; its official statements are the
answer key.

## Steph's answers 12-17

1. The Freddie bible: **start without it.** Build the pieces that need no
   Freddie rule from the outline, mark every Freddie number a placeholder,
   check the rules when the folder (or the public Guide text) arrives.
2. First result: **prove it on a precedent** -- build until one of the four
   real Freddie deals (e.g. 4252 Crenshaw) is rebuilt and matched, then show
   the match. So the order is the outline's slices 1-8; no early stop.
3. Order: **Freddie first**, ahead of the OM broker-email slice (268).

Answer key without the bible: the four official statements are public.
Errands F1-F4 queued for the Duet Support Agent 12-17 (statements, Guide ch.
28/28A + 19.2, 8.19, 10.18, 28.2(e), term sheets, public fee figure); logged
in `../vicinitideals-worktrees/duet-tracker.md`. Duet was offline at send.
If it stays silent, fetch them in-session (public sites only).

Build like item 250: one slice per branch/worktree off main, defaults =
today, DBC rebuild test and every engine test green, coordinate releases with
the FLATS Primary Development Agent.

## Build log

Worktree `../vicinitideals-worktrees/freddie-fees`, branch `finance/freddie-fees`
(off main 06c46874a, 12-17). One-click build (268) went live first, as ordered.

### Slice 1 (outline area 4): annual fees on a loan's balance -- LIVE 12-17 (1a17d3286; gate, smoke, prod E2E test_loan_payments_flow 5/5)

Setting: `source.annual_fees` = list of `{label, rate_pct, basis:
"outstanding" | "original", counts_in_coverage: bool}`. Empty / absent =
today, bit for bit.

Engine touchpoints found 12-17 (`app/engines/cashflow.py` unless said):
- one helper, monthly fee per $1 that counts in coverage (sum rate / 1200);
- sizer `_auto_size_debt_modules`: gap-fill `pmt_factor` (~4433), the
  dscr_capped block (~4526) and dual_constraint block (~4620) -- when the
  factor is non-zero use the closed form `P = NOI / DSCR / 12 / (ds factor +
  fee factor)` (DS is linear in P), else the existing path untouched;
- every-year coverage test `_loan_year_ds_per_dollar` (~3429): add each
  year's fee on that year's balance; `_write_coverage_by_year` follows;
- `_sum_fixed_debt_ds_annual` (~5340), `_reserve_ds_monthly` (~3614),
  `_scheduled_operation_ds` (~3113): plus the fee;
- paying it: fee by absolute month from the loan's own balance path (any loan
  can be laid on `build_loan_schedule`, as `_loan_payoff_fractions` does);
  counted fees ride with debt service, uncounted ones are a separate
  below-the-line cost; a "Loan fees" line item either way;
- `_write_loan_costs` (2.16): all-in rate including fees.
Then: loan drawer inputs, export / template round trip, FINANCIAL_MODEL 2.17,
tests (defaults unchanged, DBC rebuild green, a fee'd loan sized so realised
coverage = the minimum).

The same sizer blocks are where slice 2 (lender NOI replaces `noi_annual`
for sizing only) and slice 3 (value = lesser of appraised and cost; sizing on
the amortizing payment during IO; sizing-rate add-on) plug in.

Slice 1 as built (12-17): engine `app/engines/loan_fees.py` + hooks in
`cashflow.py` (`_loan_fees`, `_fee_factor`, `_loan_fee_charges`,
`_loan_fee_items_by_month`, `_counted_fees_operation_monthly`); loan cost
summary gains `all_in_with_fees_pct`; debt drawer rows + parser
(`parse_annual_fees_form`); FINANCIAL_MODEL 2.17. Tests:
`tests/engines/test_loan_fees.py` (10), `tests/api/test_payment_terms_form.py`,
E2E `test_debt_drawer_annual_fees_roundtrip`. All 468 engine tests + DBC
rebuild unchanged. Left out on purpose (see 2.17 "Not included"): fees in
reserve sizing / lease-up carry / interest reserve; per-fee start and end
(slice 9). Reserve question for Steph only if a precedent rebuild shows the
gap matters.

NEXT: slice 2 = lender-underwritten NOI (outline areas 1 + 2). Plug-in point:
`noi_annual` and `noi_by_period` inside `_auto_size_debt_modules` (the
dscr_capped / dual_constraint blocks ~4640-4800) -- a per-loan underwriting
NOI for sizing only. Then slice 3: value = lesser of appraised and cost for
the LTV test, sizing-rate add-on, amortizing payment during IO.

### Slice 2 (outline areas 1 + 2): lender NOI + lender presets -- LIVE 12-17 (d49f47504; drawer fix b566367be)

Branch `finance/freddie-noi` (same worktree). Engine
`app/engines/underwriting_noi.py` (`source.underwriting` -> bridge written to
`source.underwriting_noi`); sizer blocks read `noi_sizing` / `_noi_years`
instead of the deal's NOI when settings exist. Design choice: formula
adjustments in today's dollars against the deal's own stabilized figures (not
a second engine run), so it also works in NOI income mode; the every-year
test shifts each month by the adjustment grown like expenses. Lender program
(area 1) = Source Vehicle presets: `app/services/lender_program.py`, drawer
"Save preset" -> `POST /ui/models/{id}/capital-modules/{cm}/save-as-preset`;
Settings edits keep the extras (`keep_program_keys`). No seed programs were
created: Freddie's numbers are not public, so a preset is saved from a loan
once real or placeholder terms are typed. FINANCIAL_MODEL 2.18. Tests:
`tests/engines/test_underwriting_noi.py` (10), `tests/api/test_lender_program.py`
(5), drawer render + parser tests, E2E `test_debt_drawer_lender_noi_and_preset`.

Known gap carried forward: the one-click OM build picks a Scenario Template;
the loan in a template is rebuilt at Deal Setup from the template's debt
terms + its Source Vehicle, so a Freddie structure reaches a one-click deal
only when the template's debt type points at the saved preset (it does when
the template was saved from a deal set up with that preset).

Found by the first live browser run (fixed b566367be): the loan form closes
the drawer after ANY successful request inside it, so "Save preset" saved the
preset and shut the drawer before its confirmation could be read. The button
now stops its after-request event; the browser test removes its presets even
when a check fails (two leftover "E2E preset ..." rows from the failed runs
are swept by its next run).

### Slice 3 (outline area 3): the lender's own sizing tests -- LIVE 12-17 (58e585893; gate app 3,155 / flats 12,935, smoke, prod E2E test_loan_payments_flow 7/7)

Branch `finance/freddie-sizing` (same worktree). Engine
`app/engines/sizing_tests.py` (`source.sizing_tests` -> `source.sizing_summary`).
- Coverage on a level paying-down payment (`payment: "amortizing"`), at the
  test rate = loan rate + counted yearly fees + `rate_addon_pct`, over
  `amort_years`. Fees go INSIDE the rate here (the outline's "sizing rate"),
  not on top of the payment as in the as-paid test. With the every-year test,
  each paying year is tested on twelve test payments.
- Value for loan-to-value: `appraised_value` replaces NOI / cap rate;
  `value_cap` = `purchase_price` (Acquisition-category use lines) or
  `all_costs` (the sizer's total uses) makes it a lesser-of.
- Summary of what each test allowed and which one set the loan, shown in the
  drawer ("How the lender tests the loan's size").
FINANCIAL_MODEL 2.19. Tests: `tests/engines/test_sizing_tests.py` (12),
form / preset / drawer render tests, E2E `test_debt_drawer_sizing_tests_roundtrip`.
A preset keeps the tests but not the appraised value.

To check when the Guide text arrives (placeholders until then, all settings):
(a) Guide 10.18 "total acquisition cost" -- purchase price only, or price plus
closing costs? Both readings are a pick today. (b) Whether the Freddie sizing
rate really folds every fee into the rate, or adds some on top. (c) No
combined senior + junior loan-to-value test yet (slice 5, with the juniors).

### Refinance check (outline area 5, the "new output") -- LIVE 12-17 with slice 3 (58e585893)

Same branch. Engine `app/engines/refi_test.py` (`source.refi_test` ->
`source.refi_test_result`): balance owed at the end of the lender's
commitment against the loan a new lender would make on that year's NOI, at a
typed (stressed) rate, with property tax added. Output only; nothing moves.
FINANCIAL_MODEL 2.20. Tests: `tests/engines/test_refi_test.py` (6), form /
preset / drawer render tests, and the slice 3 E2E covers its round trip.
Not built: the tender as a real cash event (the loan replaced mid-hold).

### Order changed 12-17 (my call, reversible)

Slice 4 as outlined (replacement reserve opening deposit, tax escrow) needs
almost no engine work for a rebuild: a deposit at closing is a plain Use
line today, and the yearly replacement reserve is
`capex_reserve_per_unit_annual` (already inside NOI, so ahead of surplus
cash). The one new mechanism is an escrow that comes BACK (released when the
exemption arrives, or applied to prepay the bonds). That means a new use-line
setting copied through every deal-copy path, and official statements show it
only as a closing deposit. Parked until a precedent shows it matters.

### Answer key found 12-17

- Freddie bible: `C:\Users\Steph\Repos\fundingoregon\freddie-ce-bible\`
  (private repo hahmlet/fundingoregon, cloned with `gh`). Start with
  `10-official-statements.md`, then `02-bce-rules.md`.
- The four official statements: `C:\Users\Steph\Downloads\Credit Enhanced\`
  (130483KH2 = 4252 Crenshaw, 13079PC68 = Evergreen Heights, 74441XJG5 =
  Elliot Baymeadows, 837031H63 = Paddock Club & Fairways).
- Official statements do NOT disclose NOI, Freddie's fee rates, the junior
  coupons or the appraised value. A rebuild can match the closing table, the
  senior bond's payments and the order juniors are paid in; anything about
  coverage or value rests on assumptions.
- Guide points confirmed against the bible: 28.2(a) fees inside the test
  rate (slice 3 does this); 28.2(c) 30-year paydown test, 1.25x; 10.18 loan
  on the lesser of value or cost, closing costs counted up to 3% of price +
  1% acquisition fees (now `value_cap_addon_pct`); 28.1(e) taxable piece at
  most 25% of the financing; 28.2(e) hard junior debt combined coverage at
  least 1.10x and combined loan-to-value at most 100% (90% when the junior
  lender is not governmental or nonprofit), soft junior payments at most 75%
  of surplus cash.

### Slice 5 (juniors) + slice 8 (precedent rebuild) -- LIVE 12-17 (65b741e18; gate, smoke, prod E2E)

Juniors (FINANCIAL_MODEL 2.21): on a leftover-cash loan, a share of the
month's WHOLE leftover cash shared between the juniors (`share_of: pool`),
interest only from cash, interest that lapses instead of building up, and a
yearly fee paid right behind the loan (growing each year). Drawer: "Junior
bond terms". Plus the Guide 10.18 closing-cost add-on on the lesser-of-cost
value. `tests/engines/test_junior_bonds.py` rebuilds the bible's ten-year
table to the dollar.

Precedent: `tests/engines/test_crenshaw_rebuild.py` = 4252 Crenshaw (CMFA,
12/2025), entered with generic settings only. Matches the official
statement: sources and uses to the cent ($37,023,558.75; par $37,125,000;
the B-1 discount $101,441.25 written by the app), Series C left to the
engine and sized at $6,475,000, the senior bonds' payments by year
(interest-only $813,750; sinking fund years $1,061,500 / $1,061,937.50 /
$927,093.75; $21,055,000 paid off at sale), and the junior order (B-1
interest, administrator fee $55,000 + 3%, B-2, C, never more than 75% of
leftover cash). Assumptions, labelled in the test: rents and costs,
Freddie's 0.67% fee, junior coupons (7.5% / 9% inferred from the reserves),
Series C at 8%, the taxable loan's terms.

Found while rebuilding, fixed: an engine-sized loan paid from leftover cash
was charged a month of capitalized interest as an unfunded Use (no live
deal had one).

Known differences, not built: the first coupon's short period (the app pays
a full six months); the app's closing month earns no rent; a bond's final
maturity is the payoff at sale (set the paying-down term longer than the
listed installments so the last one is not spread over the last six months
as debt service).

### Slice 6 (outline areas 6 + 7): limits across all the loans -- LIVE 12-17 (818bf5007; gate, smoke, prod E2E 8/8)

FINANCIAL_MODEL 2.22. On the senior loan, `source.stack_tests` =
`{taxable_share_max_pct, combined_dscr_min, combined_ltv_max_pct}`; two
marks on any loan, `tax_status` and `financing_group` (loans sharing the
name are one lender's financing). Output `source.stack_test_result`: the
table of loans (amount, share of all debt, payment counted) and each
check's verdict. An output only. Engine `app/engines/stack_tests.py` +
`_write_stack_tests`; drawer "Limits across all the loans together";
presets keep limits and marks. Tests: `tests/engines/test_stack_tests.py`;
the Crenshaw rebuild carries Freddie's limits (taxable loan 4.82% of
Freddie's financing against 25%).

Placeholders until a lender confirms: 25% (Guide 28.1(e)), 1.10x and 100% /
90% (28.2(e)). They are typed settings, not code.

Also LIVE 12-17 (a86a533b2): a saved Scenario Template no longer carries the
source deal's loan results or one property's own figures (typed appraisal,
lender tax figure, added tax) to the next deal; lender settings still travel
(`app/exporters/template_export.py`, `tests/exporters/test_template_loan_settings.py`).
Templates still blank a loan's rate and amount: a Freddie template needs its
rates from lender presets (Source Vehicles) or re-typed.

### The template Steph can pick ("Freddie template", Steph's choice 12-17) -- LIVE 12-17 (1f991d8fd; gate app 3,184 / flats 12,935, smoke)

FINANCIAL_MODEL 2.23. Steph, asked what to build next after the Crenshaw
match: "Freddie template (Recommended)".

- `scripts/templates/agency_bond_deal.json`: the definition (data, not
  code). `scripts/seed_scenario_template.py --org <slug> --file <json>
  [--replace]` installs it (one-shot, idempotent by name).
- Engine: a loan's amount as a percent of the purchase price
  (`amount_pct_of_price`); an engine-sized loan paid from leftover cash
  fills the gap ahead of equity (`_size_gap_juniors`). Production had no
  engine-sized leftover-cash loan, so no live deal moved.
- Drawer: "Amount" (sized by the app / a set amount / a percent of the
  purchase price; untouched = nothing changes) and the placeholder note
  with its "a lender has confirmed" tick; Sources list tag.
- Deal Setup skips its automatic loan for a debt type a template loan
  `stands_in_for`; `exit_terms.vehicle` survives templates.
- Tests: `tests/api/test_bond_template_build.py` (seed, real Build, real
  Calculate: senior held by coverage, pieces off the price, sponsor piece
  fills the gap, owner 0, juniors paid, re-save keeps the shape),
  `tests/engines/test_gap_junior.py`, drawer tests, E2E
  `test_debt_drawer_amount_mode_roundtrip`.

The template's placeholder figures (all editable on the built deal):
senior 4.5%, interest only 7 years then a 30-year paydown, payments every
6 months, yearly fees 0.67% + 0.08% (inside the test rate, so 5.25%),
coverage 1.25x on a 30-year paying-down test payment, 90% of the lesser of
value or price + 4%, closing costs 4.5% of the senior, par in $5,000s;
lender NOI floors: vacancy 5%, management 3%, reserve $300 a unit;
refinance check at year 10 at 6.5%; limits 25% taxable / 1.10x / 100%;
taxable loan 3% of price at 6.5%; mezzanine A 16.5% of price at 7.5%;
mezzanine B 6% of price at 9%; sponsor piece 8%, fills the gap; 75% of
leftover cash to the three juniors; administrator fee $55,000 + 3% a year.
Sources: Crenshaw official statement (shares of price, 75%, fee, B-1/B-2
inferred rates), the bible's working assumptions (5.25% all-in, refinance
6.5%), Guide 28.2 / 10.18 / 28.1(e) / 28.2(e).

Installed 12-17 in rockwood-cdc with the one-shot script (template
567191aa); `--replace` rewrites it after the JSON changes.

Found by the live E2E and fixed (2005ff761): the builder page rounded any
number box named like money when you clicked away, so a percent of the
price, an issue price (98.225 -> 98) or a finance cost percent was rounded
before it was sent. Now whole-dollar boxes only.

Known limits: a template re-saved from a built deal blanks the rates (as
every saved template does); the hold is the timeline's (5 years by
default), so the year-10 refinance check uses the last year it has; the
lender tax figure is not in the template (property tax is carried at $0).

### Sponsor earnings (outline area 9 + the "Sponsor earnings" output) -- LIVE 12-17 (447f1d367; gate app 3,191 / flats 12,935, smoke, prod E2E 9/9)

FINANCIAL_MODEL 2.24. Table on the Owner's profit panel, "What the
sponsor's side receives": closing + each year, by source (developer fee at
closing, deferred developer fee, asset management fee, a fee behind a
junior loan marked the sponsor's, payments on a loan the sponsor holds, the
owner's share), then what the sponsor's side put in and the difference.
Written by the waterfall to `operational_outputs.sponsor_earnings`
(migration 0165). Two ticks on a loan's edit form feed it; the template
marks its sponsor piece and administrator fee. An output only.
Tests: `tests/engines/test_sponsor_earnings.py`, the Build test, drawer
tests, the junior-terms E2E.

Seen on the test build ($6.0M price, thin coverage): the administrator
fee is only partly paid in the early years (the 75% pool pays mezzanine A
first) and the sponsor piece gets nothing until the sale. That is the
structure working, not a fault.

Not counted, by design for now: property management (an operating
expense), scheduled payments on a sponsor-held loan (noted in the table),
other closing fees to the sponsor. Known and left alone: the waterfall
takes the asset management fee (also on the sale period's cash) and the
levered return series does not.

### Where each year's cash goes (the outline's "surplus cash waterfall" + "10-year illustration") -- LIVE 12-17 (6bfe70ee8; gate app 3,195 / flats 12,935, smoke, prod E2E)

FINANCIAL_MODEL 2.25. Second table on the Owner's profit panel: per year,
NOI, reserve, scheduled loan payments and fees, one-time items, money put
in, then who was paid in the waterfall's order. Written by the waterfall to
`operational_outputs.yearly_cash` (migration 0166). Every column adds up
(tested through the real Build). `tests/engines/test_yearly_cash.py`.

**Found while reading that table -- a question for Steph, not changed:**
the built deal raises a $121,378 Operating Reserve as a cost, but the cash
flow only ever spends $18,528 of it (the closing month's loan payment).
The other $102,850 is raised and never spent or handed back. The waterfall
copes by treating the last loan (here the sponsor piece) as drawn for
$102,850 less than its amount, so it earns no interest on that part and is
not repaid it. This is how every deal with an operating reserve has always
worked, not something the bond work introduced; the sponsor table now says
so in a note. Real bonds are issued in full and an unused reserve comes
back at the end. Fixing it = the parked "escrow that is released back"
item (a reserve that is drawn in full and returned at sale). Options when
Steph is asked: (a) leave as is, (b) build the released reserve next.

### Several properties in one issue (outline area 11) -- IN PROGRESS (Steph's pick 12-17)

Steph, asked what comes next: "Several properties, one issue (Recommended)".
The reserve question is still open: Steph answered with a question ("Do any
of the freddie mac deals you have describe what happens to the reserves?
Are they released at X time period?"). Answered 12-17 from the Crenshaw
statement: reserves are funded from bond proceeds at closing; senior
indenture 4.11 pays whatever is left in any fund to the borrower after the
bonds are paid in full (no set date); the tax escrow is released when the
exemption is granted; the junior reserves sit under the subordinate
indenture, which is not public. Ask again: (a) return it at sale, as a
switch, on in the bond template (recommended), (b) leave as is.

How a deal with 2+ properties computes today (mapped 12-17, file:line in
the session; verify before relying on it):
- Cash flow: one call per scenario, loop per project; each project loads
  the shared loans through its junction row (amount + auto_size overlaid),
  sizes them on its own NOI and costs, and writes its amount back; after
  the loop the loan's `source.amount` = the sum of the junction amounts.
  So "senior = sum of each property's own test", percent-of-price pieces
  and the gap junior per property already fall out of the design. UNTESTED:
  no test runs a 2+ project deal with a shared loan through the engines.
- Result keys on a loan (`sizing_summary`, `coverage_by_year`,
  `underwriting_noi`, `refi_test_result`, `stack_test_result`, `loan_cost`)
  are last-project-wins. Needs per-property storage and a whole-issue view.
- Engine-written Use lines (finance costs, reserve, discount) are per
  project, pro rata to that project's amount.
- Waterfall: once per scenario, but it walks every CashFlow ROW (N rows a
  period for N properties). Interest and fees on leftover-cash loans, and
  preferred return on equity, are accrued once per ROW, so N times a
  period (read at waterfall.py `_accrue_current_period_obligations`; not
  yet proven by a run). Each row also gets its own leftover pool. Fix =
  accrue and lapse once per period. Leftover-cash loans: no live deal has
  one. Preferred return: check production for a multi-property deal with
  pref-bearing equity before changing it; if any, tell Steph first.
- Possibly unsaved: the summed amount may be thrown away when the
  waterfall reloads the loans (flush before reload?). Prove with a test.
- Adding a property (`create_deal_project`) shares a loan by adding a
  junction row with amount 0; check its `auto_size` default (true) does not
  turn a percent-of-price piece into an engine-sized one.

DONE 12-17 (step 1 + the waterfall fixes; FINANCIAL_MODEL 2.26;
`tests/engines/test_pooled_issue.py`): sizing was already right (pooled =
the two properties apart, added up; the summed amount does survive). The
waterfall was wrong for any deal with 2+ properties and is fixed: interest
/ fees / preferred return built up once per ROW (N times a month), the
payoff share at sale was re-applied to what an earlier sale row left
unpaid, and found money was read from one arbitrary property and added
once per row. Live effect: no live deal has a leftover-cash loan or
pref-bearing equity; the one live deal with a shared loan ("Combined
Pool", 8 properties, Raymond James Bond) repays it in full at sale so its
payoff is unchanged; but its found money (two properties: $92,891 in month
13, $271,509 in month 19) will be counted once each from the next
Calculate, where before it was one property's amount once per row. Told
Steph.

RESERVE RULING, Steph 12-17 (question tool, second ask): "Return it at
the end of the Term of the bond. This may be sale, may be a refinance, we
don't care." Built as a tick on a loan (`reserve_returned_at_payoff`), off
by default, on for the template's senior bonds; FINANCIAL_MODEL 2.27;
tests in `test_pooled_issue.py` and the Build test. The gap (a refinance
that retires the marked loan before a sale still returned the reserve at
the sale) is closed 12-17: it returns in the refinancing loan's first
month (`_payoff_row`, test in `tests/engines/test_reserve_fund.py`).

Build order: (1) DONE, above;
(2) fix what it shows, smallest change first; (3) DONE 12-17, not yet
released: each property's results kept on a shared loan
(`results_by_project`), a whole-issue summary (`issue_summary`), the
loan's own result tables turned into the issue's, and a "By property"
table in the loan drawer (`app/engines/issue_summary.py`, FINANCIAL_MODEL
2.26; tests `tests/engines/test_issue_summary.py`, `test_pooled_issue.py`,
drawer test in `tests/api/test_ui_eligibility_editors.py`);
(4) LIVE 12-18 (9dc11beaf): an OM can be built as another property
of an existing deal ("Build it as" on the review page;
`om_build.add_to_deal`, `app/services/deal_property.py` shared with the
"Add project" drawer; test in `tests/api/test_om_build.py` with a real
Calculate over both properties).
FOUND AND FIXED on the way (all in FINANCIAL_MODEL 2.26):
- In a real Calculate a shared loan's amount was the LAST property's share,
  not the sum (the summing write was never saved before the waterfall
  reloaded the loans). All 4 live several-property deals show it: Combined
  Pool's bond is stored as $5,367,385 against $52,714,516 of shares; the
  other three $12.0M / $13.6M / $13.6M against $41.7M / $47.1M / $47.1M.
  Their financing totals, payoff and returns will change at their next
  Calculate. TELL STEPH (done in the 12-17 report).
- A saved template's sources were not attached to the property when an
  automatic loan sat beside them, so the template's equity was ignored and
  a stand-in owner used. New builds attach them. Deals already built are
  unchanged.
(5) NEXT: release (gate, deploy, live browser tests
`test_loan_payments_flow`, `test_deal_lifecycle`, `test_email_om_review`),
re-seed the bond template on production (`--replace`, to carry the reserve
tick). Known limits stay as listed in FINANCIAL_MODEL 2.26.

AFTER THAT, in order:
1. LIVE 12-18 (9dc11beaf): the remaining outputs from the outline.
   Coverage each year for all the debt sits under "Where each year's cash
   goes" (scheduled loans alone, then through each junior in turn, the
   lowest full year in bold; `yearly_cash.coverage`, FINANCIAL_MODEL 2.25).
   The workbook has a "Financing Tables" sheet with every stored bond
   table as plain numbers (`app/exporters/financing_tables.py`), only on a
   deal that has one. Tests: `tests/engines/test_yearly_cash.py`,
   `tests/api/test_bond_template_build.py` (coverage and the workbook),
   the Owner's profit E2E in `tests/e2e/test_deal_lifecycle.py`.
   On the template deal the all-debt row runs under 1.00x in every year
   (the sponsor piece's interest is not covered by the cash): that is the
   structure, the sponsor piece is paid at the sale.
2. The tender as a real cash event: LIVE 12-18 (9dc11beaf). A tick
   on the refinance check, "Also replace this loan with that new loan in
   the cash flow on that date", plus the new loan's cost as a percent
   (`refi_test.replace`, `refi_test.cost_pct`; default off, nothing moves).
   When the date falls before the sale the loan is laid out month by month
   and replaced: level monthly payments at the check's rate and years, the
   shortfall paid down in cash when the check fails, the cost out that
   month, the old loan's yearly fees ended, the reserves held with it handed
   back that month, the sale repaying the new loan. FINANCIAL_MODEL 2.30.
   Tests: `tests/engines/test_loan_replaced.py`, the pooled case in
   `test_pooled_issue.py`, the template deal in
   `tests/api/test_bond_template_build.py`, form / drawer tests, and the
   slice 3 E2E ticks it. The template is NOT ticked (its hold is ten years,
   the same as the commitment, and a build's sale date comes from the
   timeline): Steph's call whether it should be. Limits: no cash-out; not
   on a linked issue; the workbook's Loan Summary sheet still lists the
   loan as issued.
3. Forward commitment / the enhancer changing at a milestone (outline area
   10; Steph's pick 12-18): LIVE 12-18 (ef899d3fa). One loan that
   converts part-way, a block on the loan (`source.conversion`, engine
   `app/engines/conversion.py`, FINANCIAL_MODEL 2.31): when it converts
   (construction finished, leased up, or a set number of months), a
   coverage floor, an optional loan-to-value limit, and a pay-down tick.
   Each yearly fee gets "Charged when": the whole loan, until it
   converts (letter of credit, standby), or once it has converted (the
   permanent lender's fee). A converting loan owes its fees from day one:
   the ones in months whose interest is pre-funded become a cost line
   "<loan> — Fees During Construction" the sources raise. On the
   conversion month the balance is tested against what the permanent
   lender allows on the next twelve months of NOI; ticked, a shortfall is
   paid in cash that month and the loan runs on smaller. The loan is
   sized on the fees it keeps after converting. Default off: no block,
   nothing moves. Tests: `tests/engines/test_loan_conversion.py` (14), `tests/exporters/test_financing_tables_conversion.py`,
   the pooled case and the shared-loan sale repayment in
   `test_pooled_issue.py`, `test_issue_summary.py`, form / drawer /
   preset / template tests, E2E `test_debt_drawer_conversion_roundtrip`.
   FOUND WHILE BUILDING (in the replacement that went live 12-18): on a
   loan several properties share, the waterfall repaid the whole loan at
   one property's fraction; harmless while every share owed the same
   fraction, wrong once one share is paid down and another is not. Fixed
   with this slice (`waterfall._load_payoff_fractions`).
   Limits: no occupancy condition (the milestone stands in); an unfunded
   forward's standby fee on a loan not yet funded is a hand-entered cost
   line; a letter of credit larger than the bonds = raise the fee rate;
   pre-funded fees are paid at closing, not month by month; not on a
   linked issue (pay-down); the bond template has no conversion (it is
   an acquisition template).
   THE NEW-CONSTRUCTION TEMPLATE (Steph's pick 12-18, second question):
   LIVE 12-18 (22526b26b), installed in rockwood-cdc.
   `scripts/templates/agency_bond_new_construction.json`, "Agency bond
   deal, new construction (placeholder numbers)": senior bonds standing
   in for the automatic construction-to-permanent loan (4.5%, 1.25x, 80%
   of the lesser of value and all costs, par in $5,000s), interest from
   the budget until lease-up starts, interest only through lease-up, then
   paying down over 30 years; yearly fees = letter of credit 1.5% until
   conversion, credit enhancement and servicing 0.67%, issuer and trustee
   0.08%; converts at the end of lease-up, tested at 1.25x and 80%, with
   the pay-down ticked; a junior bond piece (7.5%, 75% of leftover cash)
   fills the gap; owner equity last. All placeholders, none quoted by a
   lender. Picked on the New Deal form (deal type New Construction), not
   on an OM (OMs are existing buildings). Installed with:
   `docker compose exec -T api python scripts/seed_scenario_template.py
   --org rockwood-cdc --file
   scripts/templates/agency_bond_new_construction.json`.
   Found and fixed with it: (a) the New Deal form added the default GP/LP
   equity before the template and never attached the template's loans to
   the property, so a template picked there produced a deal the engine
   could not see the loans of (the OM build was right); (b) the engine's
   lease-up reserve line is stored with a phase the read-back did not
   accept, so a deal with one lost its snapshot on every Calculate and
   could not be exported (no live deal holds such a line today; one holds
   an old `operation_lease_up` line). Tests:
   `tests/api/test_bond_construction_template.py` (4).
   Limits: the first Calculate on a new deal lands within about 0.2% of
   the settled loan amount and a second press settles it (the loan's size
   and its own financing costs chase each other; Calculate stops at five
   passes); no construction-fund interest earned (Found Money) in the
   template; the junior piece has no reserve fund of its own.
4. Tax flags and variable rate (slice 10, outline area 12): STEPH 12-18
   (seventh question) picked it. In two releases: the tax warnings first,
   then variable-rate bonds with a rate cap.
   - Tax warnings: LIVE 12-18 (4773d989a; gate 3,333 app + 13,371 flats, prod E2E 12/12) (FINANCIAL_MODEL §2.30).
     `app/engines/tax_checks.py` + `cashflow._write_tax_checks`: costs of
     issuance against 2%, private use against 5%, each property against
     the residential rental rule (new / substantially rehabilitated / set
     aside 20-at-50 or 40-at-60), earnings on bond money against the
     bonds' yield. Warnings only: stored on the first tax-exempt loan,
     shown in its drawer (the "Limits across all the loans" section, an
     extension of slice 6), as a red pill on the Sources table and in the
     workbook. Two typed facts (private-use dollars, the set-aside).
     Found on the CDC of Oregon rebuild (four buildings): every bond is
     tax exempt and financing costs are over 2% of them with $322,000 of
     other money, so the costs-of-issuance check warns; both Alcoves are
     bought as they stand with no homes shown set aside. Not tested: Rev.
     Proc. 96-32's safe harbor; no rebate is computed.
   - Variable-rate bonds with a rate cap: LIVE 12-18 (2a234afce, merged
     c54607d47; gate 3,349 app + 13,371 flats; prod E2E 14/14 after the fix
     below) (FINANCIAL_MODEL §2.31). `app/engines/variable_rate.py`: a loan's
     `source.variable_rate` (index, what is added to it, cap strike, cap
     term, cap cost as a percent of the loan, share of the next cap's cost
     to set aside). Each part rides an existing piece: the paying rate is
     written over the loan's own rate fields at each compute and on save;
     the lender's test rate is the existing sizing-test add-on; the cap's
     cost is an automatic cost line (the pre-funded fee line writer,
     generalised); the escrow is a yearly fee the fee reader adds, outside
     coverage. Output: the capped rate, a year's extra interest at it, and
     whether the lender's test rate covers it. Drawer section, workbook
     section, presets and templates carry it. Off unless an index is
     typed. Not in a ready-made template (the precedents are fixed rate).
     Limits: one flat index; the whole loan floats; the escrow is treated
     as spent, nothing handed back at payoff.
   - Found by the live Calculate check and fixed, LIVE 12-18 (1725d854e):
     Calculate returned an error when the investors' return was too large a
     number to round (a loan covering all but a few dollars of the costs).
     Not caused by variable rate; any such deal could hit it. The return is
     now left blank there.
   - Sharpened (Steph's eighth pick 12-18): LIVE 12-19 (3d223a50a, merged
     17cde9d27; gate 3,358 app + 13,371 flats; prod E2E 14/14).
     (1) What the rate cap escrow still holds comes back the month the loan
     is paid off: paid in, less one cap each time a cap ran out before then
     (`cashflow._release_cap_escrows`, beside the reserve fund's release).
     (2) An index typed by loan year (`index_later_years`): interest follows
     it from year 2, never above the cap; the loan's size, the lender's
     tests and money set aside at closing stay on the first year's rate; the
     principal payments do not move. The loan is laid out month by month,
     on the layout a replaced loan already used. Found while testing: a
     deal held longer than its loan takes to pay down kept charging the
     level payment after the balance was zero (plain loans).
   - That long-hold fault (Steph's ninth pick 12-19): LIVE 12-19
     (949e9ebdb; gate 3,363 app + 13,371 flats; prod E2E 14/14). One live
     deal is touched, 4853 Verda Lane (Base Case): its bond pays down over
     30 years in a 35-year hold, so its last five years lose the bond
     payment at its next Calculate (not pressed; Steph told 12-19). A loan repaid before the deal ends is laid out month by month
     (`_paid_off_before_the_end`), so payments and fees stop when it is
     repaid; a loan still owed at the sale is untouched.
   - STEPH 12-18 (eighth question) picked (d). Offered after slice 10: (a) a
     ready-made variable-rate bond template with Freddie's placeholder
     numbers; (b) the contractor variant of the four-building deal; (c) the
     OM broker email (item 268); (d) variable-rate refinements (the escrow
     handed back at payoff, an index that moves year to year).
5. The tax escrow (parked 12-17; STEPH 12-19, thirteenth question, picked
   "Tax escrow"): LIVE 12-19 (d0d4e979e, pushed 3e775a546): gate PASSED,
   deployed, both acquisition templates re-seeded with it, live E2E 16/16.
   `source.tax_escrow` on a loan: months of the yearly tax the property
   would pay without its exemption (the lender's own tax figure, else a
   percent of the purchase price), or a set amount, and the month the
   exemption is expected (blank = at payoff). Cost line "<loan> — Tax
   Escrow" at the loan's start; handed back whole that month, never later
   than payoff. Rides the reserve fund's pattern (reserve_fund.py,
   `_write_tax_escrow_lines`, `_release_tax_escrows`). Drawer section,
   presets (amount stays with the deal), workbook column, FINANCIAL_MODEL
   2.33. Both acquisition templates carry it as a placeholder (6 months at
   1% of price, back after 12; $30,000 on a $6M OM); re-seeded 12-19. Limits: the escrow pays no tax (deal tax
   stays $0); an exemption that never comes (Freddie's partial
   prepayment, Guide 8.19) is not modelled.
6. The outline's second proof, the CDC of Oregon working structure
   (Steph's pick 12-18, third question): LIVE 12-18 (96ba12c12, merged 989e6a7f0).
   `tests/engines/test_cdco_rebuild.py` enters
   `freddie-ce-bible/11-cdco-v6-financing-sketch.md` (v6 operating numbers
   from `Downloads/CDC of Oregon Bond 1 - Investor Pro Forma v6.xlsx`,
   each property's page) as one deal of three properties and reads the
   engine back against the sketch. On the sketch's own assumptions (lender
   NOI = 93% of v6 Year 2, the Tower lent against v6's project cost) it
   matches: Alcoves senior $9,484,836 with coverage binding (sketch
   $9.48M), Tower senior $4,348,062 (sketch $4.35M), junior $4,003,848
   (sketch $4.0M), all sources $17,908,746 (sketch $17.9M), closing costs
   $622,481, senior cost $726,227 a year, year-2 coverage on all debt
   1.38x, leftover cash to the owner $424K / $511K / $752K in years 3, 5
   and 10 (sketch $421K / $507K / $748K). The test file's opening note
   lists the differences (year 1 and 2 cash, the Tower's budgeted
   interest, property tax at $0, the asset management fee's base).
   FOUND AND FIXED WITH IT: interest paid from the budget was raised by
   the sources but never left the cash flow, so the last loan stayed
   under-drawn and a junior paid from leftover cash earned interest on
   less than its amount (about 15% of the junior piece on the
   new-construction template that went live the same day). A loan marked
   as issued in full at closing (the tick that already holds the
   operating reserve) now also sets that interest aside in cash at
   closing; no marked loan, nothing changes (FINANCIAL_MODEL 2.27).
   STEPH 12-18 (fourth question): "Close the two gaps". LIVE 12-18
   (4f1837237): (a) with a loan marked as issued in full at closing,
   lease-up rent is no longer swept "to principal" while interest is paid
   from the budget (it took $98,253 of the Tower's rent with a full year
   pre-funded; bonds take no paydown from rent); (b) a reserve fund can
   now pay its loan's interest (`reserve_fund.pays_interest`, a tick in
   the drawer, off by default): spent month by month from the start,
   nothing handed back; and, found on the way, (b2) a junior marked as
   issued in full at closing is charged interest on its whole amount from
   the first month, not as it is drawn (bondholders are owed it on every
   dollar; about $27,000 short in year 1 here). With all three the
   rebuild's year 2 leftover cash is $378,894 against the sketch's $379K
   (was $327K), and year 1 is $302K against $233K (property tax at $0
   adds about $150,000; the Tower's interest comes from rent once
   lease-up starts). FINANCIAL_MODEL 2.27, 2.28. STEPH 12-18 (fifth
   question): "Yes, new-construction only" - the new-construction
   template's junior bonds are now issued at closing and raise 24 months
   of their own interest (a placeholder); the existing-building template
   is left as it is (it matches the Crenshaw closing). LIVE 12-18
   (6e1ad6da9; template re-seeded on the server with --replace). And "Add the fourth building": LIVE
   12-18 (5493b7a9f) - `12-cdco-v6-plus-p4.md` as the fourth test
   of `tests/engines/test_cdco_rebuild.py` (P4 from the rev24 workbook's
   own page, on a second forward). It matches the sketch: P4 senior
   $9,874,821 with 80% of value binding (sketch $9.9M; coverage would
   allow $10,047,769 against $10.05M), junior $8,102,525 ($8.05M), all
   sources $32,132,244 ($32.1M), closing costs $1,066,848 ($1,070,000),
   a year of junior interest $567,177 ($565,000), year 3 leftover cash
   $509,556 ($506K), year 3 coverage on all debt 1.28x (1.28x), ten
   years $6.71M ($6.5M). No engine change was needed.
   FOUND (f), then FIXED (below): year 2 leftover cash is $263,504 against the
   sketch's $133K. In the months a property in lease-up cannot cover its
   senior payment (P4 $161,317 in year 2; the Tower $101,596 in
   year 1) the engine met the shortfall from bond money not yet drawn:
   `_set_aside_prefunded_interest` holds back that much of the interest
   raised (its `room`), so sources still equal uses, but no cost line is
   sized for those months (the Operating Deficit Reserve is operating
   costs less rent, not the loan payment), and the deal is quietly short
   by the shortfall. A lender would want it reserved. The fix on offer:
   with a loan marked as issued at closing, size the lease-up reserve to
   include the loan payments rent cannot cover, and set the whole
   pre-funded interest aside. It applies to the live new-construction
   template too (one property: the shortfall has no other cash to come
   from). Offered to Steph 12-18. STEPH 12-18 (sixth question, typed):
   "We should already have lease up reserve math. I want to make sure,
   you're looking for what pre-exists and you're enhancing it rather than
   starting over, right?" - yes: LIVE 12-18 (cdb2b820d, merged
   3b52d368e), as an
   extension of the existing Operating Deficit Reserve (`_odr_pool` gets
   the month's loan payments; same cost line, same curve math), only
   with a loan marked as issued at closing. Unused part held and handed
   back. (The older `_lease_up_carry` heuristic, a third of stabilized
   NOI against the gap-fill loan's payments, is untouched: it is skipped
   for a loan whose interest is pre-funded and was slated for removal by
   the reserves spec.) Rebuild after it: junior $4,078,500 / $8,337,032
   (sketch $4.0M / $8.05M), all sources $17,983,398 / $32,366,751, the
   Tower's first-year carry $260,055 (sketch $250,000), three-building
   years 2 / 3 / 5 / 10 leftover cash $374K / $419K / $506K / $747K
   (sketch $379K / $421K / $507K / $748K). FINANCIAL_MODEL 2.27 and
   "Operating Deficit Reserve".
   STILL OPEN: (c) The
   site sizes on income at closing; the sketch sized the Alcoves on next
   year's (about 4% more senior): which year the lender uses is a lender
   question. (d) "All costs" for a value limit counts the lease-up
   reserve and construction-period fees but not the interest reserve or
   closing costs. (e) The asset management fee is a percent of cash
   handed out, not of collected income.
   NEXT, if wanted: `12-cdco-v6-plus-p4.md` (the 68-unit new building
   added); the template question above.

7. The contractor variant of the four-building rebuild (Steph's tenth
   pick 12-19): LIVE 12-19 (7d0e90985, merged 0ece04264; gate 3,365 app
   + 13,372 flats; smoke; prod E2E 14/14).
   `test_the_contractor_variant` in `tests/engines/test_cdco_rebuild.py`
   enters `12-cdco-v6-plus-p4.md`, "Variant Stephen described
   (2026-12-16)", from settings the site already had: a second junior of
   a typed $3.4M on P4 (the seller's price taken as junior bonds, same
   terms as the other junior) and a deferred fee source on each property
   ($1,124,200 in all, each property's fee's share), leaving $1.0M of
   fees in cash. Against the sketch: senior $23,707,719 unchanged
   ($23.7M); junior $7,128,214 ($6.85M), $3,728,214 of it still to be
   found ($3.45M); a year of junior interest $498,975 ($479,000), the
   contractor's $238,000 ($238,000); year 3 leftover cash $577,758
   ($591K); ten years $7.32M ($7.2M); year 3 coverage on all debt 1.33x
   (1.34x). The gaps are the four-building ones carried over (the
   lease-up reserve the sketch does not budget). Against the same deal
   with every fee paid: junior $1,208,818 smaller and $84,617 a year
   less interest (the sketch's $1.2M and $85,000). The deferred fee is
   back inside three years ($301,659, $331,706, $490,835), ahead of the
   owner.
   FOUND AND FIXED WITH IT (both generic): (a) with a deferred fee on
   more than one property the waterfall repaid only the first it found
   (`_read_deferred_dev_fee_at_close` now adds them up); live check
   12-19: two scenarios of "Unified Underwriting -- 8 Projects" hold two
   deferred fee sources ($275,000 and a stray $0.29), both read $275,000
   today, so they move by 29 cents; (b) the tax warnings counted a
   deferred fee as other money that could pay closing costs over the 2%
   limit (it is a cost left unpaid, not cash); with it left out the
   variant is $128,000 short of other money, not covered.
   FOUND, NOT CHANGED (a choice for Steph): when one property has more
   typed money than it needs (the whole $1,124,200 deferred on P4 with
   the contractor's $3.4M), the site trims that property's own senior
   bonds (P4 to $9.50M) and leaves the other buildings' junior alone.
   The sketch passes the excess to the rest of the deal and cuts the
   junior still to be found. Each property stands on its own on the
   site; passing money between properties would be a new capability.
   Offered 12-19 after it: (a) the OM broker email (item 268); (b) a
   ready-made variable-rate bond template; (c) letting one building's
   extra money pass to the others in a pooled deal.
   STEPH 12-19 (eleventh question) picked (c), "Pass extra money between
   buildings": LIVE 12-19 (ff580b0bf, pushed c914a1d76; gate 3,374 app +
   13,372 flats; smoke; prod E2E 15/15 after a test-only fix: the seeded
   E2E deal's loans fill their own gaps with no lender test, so nothing
   needs to move there; movement is proven by the engine tests).
   STEPH 12-19 (twelfth question) picked "Variable-rate bond template":
   LIVE 12-19 (82a178322, pushed 90138e224; installed in rockwood-cdc; prod E2E 15/15). Data only:
   `scripts/templates/agency_bond_deal_variable.json` = the fixed agency
   bond template with the senior floating (SIFMA 3.00% + 0.10%, 5-year cap
   at 5.00% costing 1%, 125% escrow, 0.20% liquidity fee, tested at rate +
   fees + 2% = 6.05%, monthly interest). On a $6M OM the floating senior is
   $3.56M, smaller than the fixed one, and the sponsor piece fills the
   difference. Seeded on the server with the seed script once live.
   FINANCIAL_MODEL 2.32. A set-amount loan marked
   `source.pass_extra = {"from": <property>}` keeps on its home property
   only what that property still needs (its app-sized loans counted at
   what their lenders allow) and passes the rest to the other properties
   in order, up to what each needs; the rest stays home. Off by default.
   Drawer: "If one property does not need all of this loan" under a set
   amount, on deals of two or more properties. Four-building check: with
   the whole deferred fee on P4, P4's senior is back at $9,874,821, P4
   keeps $3,049,715 of the contractor's bonds, $350,285 goes to Alcove
   Hollywood, junior still to be found $3,728,215 (was $4,078,500): the
   same as spreading the fee. Limits: where the senior's sizing against
   the gap is approximate (construction-period costs) a property given
   exactly what it needs can leave a small remainder to the gap-filling
   loan (about $30,000 of $7.1M in the $8M test); settles over
   Calculate's passes; only loans move money (grants, deferred fees,
   typed equity stay put).
