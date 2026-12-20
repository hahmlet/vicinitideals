# 306. Bond templates on a second real OM (Powell Heights & Powell Place, 12-20)

**Status:** Steph 12-20 picked "Another real memo". Tested locally (scratch test,
not committed) on Powell Heights & Powell Place (Portland 97266, 29 units,
$5,795,000; OM in data/om_corpus/2026-12-14-duet/pdfs/). Fix (a) built in the
freddie-fees worktree, uncommitted; (b) and (c) wait on Steph.

**Findings.**
(a) *Bug: the exemption check is blind on bond deals.* The bond templates'
"pays no property tax" setting removes the tax lines before the Portland
exemption analysis reads them, so it sees $0 tax saved and calls every home
"stays taxable"; the bond rule check then fails ("Not shown for: Default
Project"). Fix: the analysis reads the tax lines before they are taken out
(cashflow `_expense_lines_with_tax`). With it, all 29 homes qualify (tax saved
$54,530/yr, rent given up $5,472/yr) and the check passes.
(b) *Decision: rent caps on no-tax bond deals.* The deal assumes the exemption
(no tax) but does not cap rents unless the plan is applied by hand, so NOI is
overstated by the rent given up. Options: cap automatically (and tax homes
that don't qualify), cap automatically with no tax on any home, or leave.
(c) *Decision: operating reserve basis.* Six months of loan payment: the
fixed-rate template counts the later full (amortizing) payment ($145,043),
the variable one today's interest-only payment ($67,425).
(d) *Wording:* the bond check names the property "Default Project" (every new
deal's property is called that); use the deal's property name.

Results otherwise sound: senior $4,750,000 fixed / $4,350,000 variable
(coverage binds), tax escrow $25,637 (6 months of the OM's $51,273), no tax
charged, 122 months, owner puts in nothing, levered return shows "No equity in".
