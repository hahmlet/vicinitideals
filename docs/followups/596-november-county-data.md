# 596. Take the November county data before the January full scan

**Tags:** [Claude] [scan: the January full scan carries it]

The county source check ran on 2026-12-29 09:00 UTC, the first since 2026-09-20 (581 repaired it). Changed since our copy:
- RLIS archive (lots, streets, zoning) 2026_08 to a release of 2026-11-05;
- FEMA flood map: 9,920 areas when copied, 10,853 now;
- Wilsonville zoning: 426 to 496 areas; Hillsboro zoning edited 2026-12-28;
- transit stops, routes and stations edited 2026-11-05; Milwaukie sewer edited 2026-11-24;
- Tualatin's map server could not be reached (zoning and five overlays): a passing fault or a moved address?
The many `registry_changed` lines are our own edits, not new data.

**Order:**
1. Now, without a refresh: which live GREENs do the new flood areas, the Wilsonville and the Hillsboro changes touch? Hold any that would fail.
2. Take the new copy on 137 beside the old one; steps in ../vicinitideals-worktrees/rlis-nov-prep.handoff.md; tax code field first (13, flats/rlis-taxcode). List lots split, merged, new or gone.
3. The true full scan of about 2027-01-18 runs on it. Everything keyed by lot number (holds, hand readings, lists) must be checked against the new lots first.
