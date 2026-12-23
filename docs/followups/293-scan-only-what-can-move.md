# 293. Stop scanning lots that cannot move: big lots on hold, dormant reds

Steph 12-18 asked three questions about scan time. Measured on rel20's per-lot times
(443,786 scanned lots, 715 CPU-h; scripts /root/bigl*.py on 137):

1. **Big lots.**
   - 3 acres or more: 2,365 lots, 10% of scan time; 37 green, 800 yellow, 1,528 red.
   - 1 acre or more: 8,798 lots, 19% of time; 293 green.
   - Minimum density is the dominant reason on 10,132 lots, 13.7% of time, median 0.46 acre (one fourplex under the zone's minimum density).
   - Steph's idea: put big lots in a grey "needs 2+ pods, on hold" class until multi-pod solving exists. A thought, not a decision.
2. **Always red.**
   - 464,800 of 587,815 lots were red in all 5 assigns since rel16 (/root/assign_rel16, rel18full, rel18fix, rel19alley2, rel20full).
   - Of the scanned lots, 403,489 were always red, taking 77.6% of scan time.
   - Fit misses by margin: over 40 ft, 191,178 lots, 16.1% of time; 20-40 ft, 73,062 lots, 17.5%; 10-20 ft, 7,971 lots, 8.8%; under 10 ft, about 3,600 lots, about 5%.
   - The building is fixed (Steph 12-13), so a 20 ft+ miss can move only if a parking or access rule changes.
3. **Ineligible land.**
   - 144,029 lots (24%) are never scanned: outside the UGB 62,891, rule unverified 26,174, jurisdiction off or not encoded 19,404, county roll red 13,811, institutional 9,923, pod cannot fit 9,166, other about 700.
   - Industrial-looking zones scanned: 26 LI lots, 0.01% of time. Use-barred zones are dropped before the fit.

Also measured:
- The slowest 1% of lots take 38% of the time, with a median size of 0.27 acre.
- Beaverton is 4.9% of lots and 19.4% of the time.
- One lot (2N1E33D-00101) took 16 h.

Proposal (offered 12-18):
- (a) A "dormant red" state. A lot red on a reason far from passing (fit miss over 20 ft, steep ground, open space, landscaping, FAR, roof pitch; minimum density where the lot is big) skips scans unless a change reaches that reason or its place (reach scope).
  - The two-weekly full scan skips dormant reds too.
  - A quarterly full sweep is the safety net for wrong reds.
  - It can never create a false GREEN; it can only freeze a wrong red until the sweep.
- (b) Steph's grey class for big lots, until multi-pod solving (FU31-like) exists.
- (c) An early stop inside the screen for placement-free reds (item 289).

Status: OFFERED; Steph deciding the thresholds.

**STEPH 2026-12-18 DECIDED (question tool, after the data above):**
1. **Sleeping reds from a fit miss over 10 ft.** A lot that is RED with fit as the deciding reason and fit_slack_ft below -10 sleeps.
   - It is skipped by full scans and by main-path change scans.
   - A change that reaches its place or zone (reach scope) wakes it.
   - A full sweep of every lot runs every 3 months.
   - Basis: about 42% of scan time; recovery over rel16->rel20 was 0.5-0.8% past 20 ft and about 3.5% at 10-20 ft.
2. **Current use counts for big lots.** Lots of 1 acre or more whose occupancy label is `larger` (apartments, commercial, church, school...) go GREY: on hold for a future multi-building plan, not scanned, keeping their current colour on the map, marked on hold.
   - Vacant, teardown, house and unclear big lots keep being scanned.
   - Measured: 5,365 lots, 12.1% of time, 243 greens.
3. **Churches are excepted and tagged first.** Big church lots are of interest because churches divest land (Steph 2026-10-06 kept churches screened).
   - Tag church land from public map data (OSM amenity=place_of_worship, the same >=50% share rule as the institutional layer).
   - Add a "church land" tag Steph can filter on.
   - Tagged church lots are never grey. Order: build the tag, then turn on grey.
Status: LIVE as run 150 (743776f87, 12-23); 1,402 church lots tagged.

**Steph 2026-12-18: a check sweep in one month, about 2027-01-18.**
- Run a true full scan of every original lot, sleeping and grey lots included (`--sweep`).
- Then measure how many sleeping and grey lots changed colour since they went to sleep, by miss band and by group, and how many became GREEN.
- If the rate is as low as measured (under 1% past 20 ft, about 3.5% at 10-20 ft), keep the 3-month sweep. If it is higher, bring the threshold or the cadence back to Steph.
- This also lands after the 2027-01-01 state cut-over (item 249), so the sweep covers that switch too.
