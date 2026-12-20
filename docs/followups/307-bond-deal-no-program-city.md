# 307. Bond deal in a city with no known tax exemption (Willamette Pointe, Woodburn, 12-20)

**Status:** Steph 12-20 picked "A third real memo". Tested locally (scratch,
not committed) on Willamette Pointe Apartments (Woodburn 97071, 24 units,
$4,850,000; OM in data/om_corpus/2026-12-14-duet/pdfs/). Waits on Steph.

**Finding.** The bond templates assume the nonprofit property tax exemption
reaches back to closing (`tax_escrow.no_tax`), so the deal charges no property
tax ($28,125 a year in the OM). The app knows only Portland's and Eugene's
programs; Woodburn has neither, so the exemption check says "outside the
program" and the bond rule check fails ("Not shown for: Willamette Pointe"),
yet the deal still charges no tax. Oregon's exemptions for nonprofit
low-income rentals (ORS 307.540-.548, 307.515-.523) run only where the city
or county adopts them. Options: warn only (keep no tax, flag it), charge the
tax where no program is known, or leave.

**Other notes.** The OM's statement rent ($443,508 = $1,540 a home a month)
is well under its rent roll ($1,737 average on 23 occupied homes); the
statement was used (standing rule). Senior bonds $3,945,000 fixed /
$3,615,000 variable (coverage binds), escrow $14,063, reserve six months of
today's interest payment ($88,763 / $56,033), 122 months, owner puts in
nothing. Otherwise as Powell Heights (306, done 8df4b11cf).
