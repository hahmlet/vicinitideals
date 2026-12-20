# 305. Eugene's property tax exemption for nonprofit-owned low-income rentals

**Status:** BUILT 12-20 (589a0401e city pick + 719e015ab Eugene rule set),
LIVE 12-20 (deployed with 32c6be146; live E2E green; the settings-page
E2E skips because the test user is not an org admin, the API test checks it).
Steph 12-20: "Like Portland" (capped homes pay no tax,
deal keeps the saving less rent given up; the city's "rent reflects the full
value of the exemption" rule is not modelled) and utilities: use the Homes for
Good schedule (found: 2026 Eugene multi-family + water/sewer/trash, effective
2026-01-01). Steph supplied the Eugene FAQ (2026-06-12) and Resolution 5459;
Duet G1-G3 cancelled. Sources in docs/reference/. Bond templates still carry
$0 tax (no_tax) in Eugene as in Portland.

**Why.** Churchill Village (Eugene) now gets "not judged by Portland's limits"
and the bond tax check warns that no homes are shown set aside. A Eugene rule
set would give it a real check (and, if wanted, a real exemption calculation).

**What is known (statute, oregonlegislature.gov ORS 307):**
- ORS 307.540-.548 (nonprofit corporation low-income housing): applies only
  where the city/county adopts it; 501(c)(3)/(4) owner; 60% AMI at first
  occupancy (80% after, per summaries); application by March 1 each year;
  tax years before July 1, 2033 (summary, verify). No rent test in statute:
  Portland's rent caps are city policy, so Eugene's rules may not fit the
  rent-cap model (income-only would need a different shape).
- ORS 307.515-.523 (low income rental housing, Eugene's "LIRHPTE"): 20 years,
  application by December 1, new construction after adoption only, filed
  before July 1, 2030; rent must reflect the exemption. Not for acquisitions.

**Blocked:** eugene-or.gov and eugene.municipal.codes refuse our fetch tool
(403; not evaded). OHCS 2026 Lane limits are in a dashboard (no PDF found).
Homes for Good publishes no utility allowance schedule online that we found.

**Needed (Duet G1-G3, or Steph drops files in docs/Files for Agent/):**
Eugene Code 2.912 and 2.937-2.942, the LIRHPTE FAQ, Resolution 5459 (image
PDF); OHCS 2026 Lane 60% gross rent limits by bedroom count; Homes for Good
utility allowance schedule.

**Then:** add a `eugene_*` rule set in app/data/affordable_rules.py
(places ["Eugene"]), with whatever shape Eugene's rules take; test; release.
Decision for Steph only if Eugene's program has no rent cap (income-only):
how the model should treat it.
