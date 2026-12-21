# 316. Bond documents vs the engine: decisions for Steph

**Status:** OPEN 12-20, from the EMMA ground-truth validation (Steph reviewing in session).

Gaps found reading the official statements' appendices (indenture, financing agreement,
regulatory agreement, tax escrow wording). No clear engine bug; these wait on Steph:

1. **Partial tax exemption.** Crenshaw OS p.32, Evergreen OS p.31: the exemption covers only
   the share of tenants at or below 80% AMI (Crenshaw 71.2% at closing, OS p.30). Engine:
   `no_tax` = no tax at all (ruling 12-18).
2. **Senior payments monthly, not every six months.** The borrower pays the servicer monthly
   (Crenshaw OS p.92 s.4.07, p.98; Evergreen p.89-91). The agency bond template pays every six
   months; in those months leftover cash goes negative and the junior pool (which does not
   net a negative month) overpays the juniors on a stressed deal. Fix = template to monthly.
3. **Leftover tax escrow** goes to the Project Account (Crenshaw p.87, Elliot p.94, Paddock
   p.88; Evergreen conflicting, p.26 vs p.84-85). Engine hands it back as cash.
4. **Flat dollar loan fees** (trustee $4,500/yr; issuer greater of 5 bp or $5,000 on all
   series): enterable only through the floor/cap workaround.
5. **First-year ramp for acquisitions** below stabilized occupancy: Palmera NOI 60% of its
   year-1 projection, Forest View 21-26% vacancy vs ~9.5% projected.
