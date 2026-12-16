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
