# 316. Bond documents vs the engine: what is left

**Status:** OPEN 12-20. From the EMMA ground-truth validation. Steph ruled 12-20:
partial exemption share BUILT (`tax_escrow.exempt_share_pct`); bond templates pay the senior
bonds monthly BUILT (no live deal besides E2E test deals had the twice-yearly cadence); leftover
tax escrow stays handed back as cash (no change).

Left:
1. Flat dollar loan fees BUILT 12-21: a blank rate with an "at least" amount is a flat yearly fee.
   Left: an issuer fee charged on ALL series (Crenshaw OS p.179/p.210) is entered per loan today.
2. First-year occupancy ramp for acquisitions: ALREADY POSSIBLE (checked 12-21): add a Lease-Up
   milestone to the acquisition timeline ("+ Add Milestone" or the timeline wizard, where it is optional
   for acquisitions), then reopen Deal Setup step 1 and set starting occupancy (0-90%). The engine ramps
   income and costs and sizes the Operating Deficit Reserve with no project-type gate. Nothing to build.
