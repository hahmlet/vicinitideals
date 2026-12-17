# 285. Model Freddie Mac credit-enhanced 501(c)(3) bond deals

[Claude] [Steph] -- finance; Steph named it 2026-12-17 by handing over the
outline, kept verbatim beside this file:
[285-freddie-bond-deals-outline.md](285-freddie-bond-deals-outline.md)
(twelve areas, ten suggested slices, ground rules carried over from item 250:
generic, extend before adding, every new setting defaults to today's
behaviour, Freddie's numbers are editable settings with a "placeholder" mark).

**Status:** GO 12-17 (Steph's three answers below). Starts when item 268's one-click build is live. Not started.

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
