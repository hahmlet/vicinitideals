# 635. Greens where new homes are already built, going up or applied for

**Tags:** [Claude] [scan: NO -- a note and a filter, no colour]

Found 2026-12-30 by Cheap-C. 4381 NE Prescott St (1N2E19BC  -16401) shows as an empty lot at $70,125 a home; a 31-home complex was finished there in September 2026. The county roll and our 2024 photos are older than that.

Portland's new-building permits since 2019 against 11,038 live GREEN Portland lots: 204 lots. New main building: 45 built, 29 under way, 57 applied for. Backyard home only: 51, 9, 13. List: /root/cheapC/permits_green.csv on 137. A permit can carry the parent lot's number, so each needs a read. 23 are at $100k a home or less.

**Colour:** none. Steph ruled that existing buildings do not take a lot off GREEN (2026-10-14), and homes built or going up are not "vacant" (2026-12-27).
**Build:** a dated copy of the permit map; a note on the lot page (built, going up, applied for, with date and homes); such a lot is not "vacant"; a filter to leave them out; the price note says it is older than the building.

**LIVE 2026-12-30** (d933e2ebf, migration 0176; production browser tests pass). 312 greens carry a note: 193 built, 44 going up, 75 applied for; 33 at $100k a home or less. Covers Portland and Oregon City only: Hillsboro refuses automated downloads, no open permit map found for Beaverton, Gresham or Clackamas County. Refresh monthly and after each county copy; steps in ../vicinitideals-worktrees/new-homes-635.handoff.md. The new filter with a price sort takes up to 4.9 s against a 5 s limit (626).
