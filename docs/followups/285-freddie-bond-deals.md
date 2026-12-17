# 285. Model Freddie Mac credit-enhanced 501(c)(3) bond deals

[Claude] [Steph] -- finance; Steph named it 2026-12-17 by handing over the
outline, kept verbatim beside this file:
[285-freddie-bond-deals-outline.md](285-freddie-bond-deals-outline.md)
(twelve areas, ten suggested slices, ground rules carried over from item 250:
generic, extend before adding, every new setting defaults to today's
behaviour, Freddie's numbers are editable settings with a "placeholder" mark).

**Status:** NOT STARTED. Three questions asked of Steph 12-17 (below).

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

## Blocker

The Freddie bible the outline cites (`freddie-ce-bible/`, repo
hahmlet/fundingoregon) is not on this PC, and that GitHub repo holds only an
initial commit (checked 12-17). Every rule is to be checked against it and
its official statements are the answer key for the precedent rebuild.

## Asked Steph 12-17

1. Where the Freddie bible is / how to get it here.
2. What is needed first (senior size on a real deal / full stack and sponsor
   earnings / precedent rebuild first).
3. Whether this goes ahead of the OM broker-email slice (268).
