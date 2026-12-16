# 280. Property management charged twice

Found 2026-12-16 answering Steph's question about Fran-Mar. Finance engine work.

- Every new project gets `OperationalInputs.mgmt_fee_pct` = 5 (default
  `management_fee_pct`, "Property Mgmt Fee (%)" on Settings). `cashflow.py`
  charges it on EGI as "Management Fee" inside operating expenses, so NOI and
  DSCR carry it. No builder page shows or edits it.
- A deal with its own "Property Management" expense line (from an OM, the wizard
  or typed) pays both. Checked on production (first stabilized month x 12):
  Halsey $34,033 + $52,264; Edgemont $51,810 + $75,958; Fessenden $30,976 +
  $29,609; Koz $108,434 + $55,875; also Dekum, E Burnside, Rochelle Villa, SE
  18th, Brittany Place, Foxstar, Kings Meadow, SE Hogan, Alcove Hollywood (Base).
- Four waiting OM readings also carry a management line (5cb6995b, 56234ad8,
  c2aae889, 906f3e7b) and would be charged both once made into deals.

**Steph to decide**
1. Rule: the deal's own Property Management line wins; the 5% applies only when
   there is none (recommended), and shows as its own expense line.
2. Existing deals: correct them all (NOI and returns rise), or new deals only.

**Change (once decided):** `mgmt_fee_pct` charged only when the project has no
Property Management expense line above $0; test in `tests/engines/`; show the
percentage with the expenses in the builder; FINANCIAL_MODEL.md OpEx section.
A line at $0 (several noi-mode and wizard deals) must not switch the 5% off.

## The Excel export disagrees with itself (Steph asked 12-16; same as item 19 (d))

Edgemont Base Case (dbf59d85), internal profile, built on production without
saving, formulas evaluated. Year 1:

| | Expenses | NOI | DSCR |
|---|---|---|---|
| App; Underwriting Cash Flow sheet | 476,240 | 1,062,659 | Cover 1.18 (pasted) |
| Underwriting Pro Forma rows 21-36 (live formulas) | 524,439 | 990,093 | Summary 1.11 |

- The 5% ($76,945) is in no Pro Forma line and is not on Assumptions. The OpEx
  Breakout lower on the same sheet folds it into Property Management (129,464 =
  52,519 + 76,945) through `OPEX_SYNONYMS`; the line above says 51,683.
- The bullets' `filter_fn` keeps only `annual_amount > 0`, so a negative line
  (Edgemont's Gap Adjustment -- OpEx, -131,500) is dropped from the total too.
- Cover NOI, Summary NOI and Summary DSCR read the Pro Forma; Cover DSCR and the
  Cash Flow sheet read the engine.
- On production: 25 scenarios carry the fee, 14 a negative expense line.
- Missed because `test_formula_parity_proforma.py` sets `mgmt_fee_pct` to 0 (noted
  there and in item 19 (d) on 09-29, never fixed), and no test has a negative line.
  Recalc tests also skip where LibreOffice is missing (this PC, ci-runner);
  only the daily GitHub run executes them.

**Fix with the rule above:** fee as its own labelled Pro Forma row and Assumptions
input; keep negative lines; Cover and Summary DSCR from one source; a check row in
the workbook comparing Pro Forma NOI with the engine's; parity tests at the
default 5% and with a negative line.

## Decided and built 12-16 (migration 0164)

Steph: new deals only, existing ones stay as they are. A real property management
fee is used when the deal has one; otherwise the standard percent is created as a
real expense line. Rockwood CDC's standard is now 4% (migration 0164).

- Rule: `app/services/management_fee.py`. Line type `pct_egi` (percent of income).
- A deal made before this whose expenses are written afresh (import, or a first OM
  merged into an empty deal, like Fran-Mar) moves to the new rule then.
- Excel: the fee, the old hidden percent and negative lines are all in the Pro
  Forma; Cover DSCR follows the Summary; a check row compares NOI with the app.
- `tests/exporters/_parity_helpers.py::evaluate_cell` works the sheet's formulas
  out in Python, so these checks run without LibreOffice (ci-runner has none).

Left: construction-year deals still show stabilized revenue (item 19 (c)).
