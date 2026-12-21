# 316. Bond documents vs the engine: what is left

**Status:** OPEN 12-20. From the EMMA ground-truth validation. Steph ruled 12-20:
partial exemption share BUILT (`tax_escrow.exempt_share_pct`); bond templates pay the senior
bonds monthly BUILT (no live deal besides E2E test deals had the twice-yearly cadence); leftover
tax escrow stays handed back as cash (no change).

Left:
1. **Flat dollar loan fees** (trustee $4,500/yr, Evergreen OS p.63 and Clipper Cove; issuer the
   greater of 5 bp or $5,000 on all series, Crenshaw OS p.179/p.210): only through the
   floor = cap workaround today. Small enhancement; not offered yet.
2. **First-year occupancy ramp for acquisitions** bought below stabilized occupancy (Palmera NOI
   60% of year-1 projection; Forest View 21-26% vacancy vs ~9.5% projected). Steph 12-20: "We have
   occupancy ramp up for properties of new construction. We could adjust it for this as well. In our
   real case, we'll be buying properties full or 95%+ before acquisition." Low priority: reuse the
   new-construction lease-up ramp for an acquisition when wanted.
