# 304. Bond templates on a real OM: four gaps (Churchill Village test, 12-20)

**Status:** Steph 12-20 picked "All four". LIVE 12-20 (5c93b5fd5, pushed 97a28e4f4): gate
PASSED, deployed, both acquisition templates re-seeded (no_tax, hold 10),
live E2E 16/16. Steph 12-20 steer, mid-build: the engine models the term of the
initial financing, not exits or what follows; so the "sale price still counts
the tax" piece was taken out. Churchill after the fixes: senior $19,025,000,
sponsor piece $1,204,422, escrow $102,062, no tax charged, 122 months, tax
check now warns (no set-aside shown in Eugene). Not done: the new-construction
template's hold (bonds 12 years) left as is; Eugene/Lane County exemption
program not in the app.

**What was done.** Steph 12-20 picked "Test bond deal on a real memo". Churchill
Village Apartments (Eugene, 127 units, $24.5M asking; OM in
`data/om_corpus/2026-12-14-duet/pdfs/Churchill Village Apts.pdf`, never
committed) was read by hand and pushed through the real "Build the deal" in
the local test database (scratch test, deleted; nothing on the live site),
on both acquisition bond templates. Statement used as the truth: units
9 / 70 / 48 at averages adding to the statement's $182,440 a month, pet /
laundry / other income, the eight expense lines (tax $204,124).

**Result (fixed-rate template).** Senior bonds $16,555,000 (set by
coverage, NOI $1.44M), taxable $735,000, mezzanine A $4,040,000, B
$1,470,000, sponsor piece $3,508,287, owner $0. Costs $26.47M (price +
$745K bond costs + $435K mezzanine reserve funds + $122.5K tax escrow +
$506K operating reserve). Cash to hand out year 1 $496K; coverage through
every junior 0.82 in year 1, 1.02 by year 5. Variable-rate template:
senior $15,165,000 (tested at the 6.05% maximum), sponsor piece $4.80M.
Tax checks pass; levered IRR correctly shows "No equity in".

**The gaps.**
1. *Property tax stays in.* The seller's $204,124 a year stays a cost every
   year, against the rule that these deals carry property tax at $0. The
   app already has the nonprofit exemption tool (`npl_enabled`, affordable
   analysis): switched on it would save ~$217K a year (senior ~+$2.5M,
   sponsor piece ~-$2.5M), but a template cannot switch it on (the build
   does not copy `npl_enabled` from `operational_inputs`).
2. *Portland's program applied in Eugene.* The affordable analysis used the
   Portland NPLTE rule and Portland's rent limits (2-bed $1,837 at 60%) for
   a Lane County property, and the bond tax check's "set aside for
   low-income residents" passes on those numbers. Outside Portland it
   should say it does not know (cautious), not pass on Portland limits.
3. *Five-year hold.* The built deal sells at month 62 (the org's usual
   acquisition timeline) though the bonds run 10 years and the refinance
   check looks at year 10. The bond templates should carry a 10-year hold.
4. *Escrow ignores the OM's tax.* The tax escrow is sized at 1% of price
   ($122,500) though the OM prints the tax ($204,124, six months =
   $102,062). It should use the deal's own tax line when there is one.

Also seen (OM reading, not bond): the unit mix (70 two-bed / 48 three-bed)
and the rent roll (68 / 50) disagree, and the statement's rent ($182,440)
matches neither rent-roll total ($169,815 in place, $196,625 market).
