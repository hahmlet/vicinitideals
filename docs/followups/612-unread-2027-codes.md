# 612. 2027 city codes adopted since October that we have not read

**What.** The state's notice list (DLCD) has 53 notices since 2026-10-10 that are not in `flats/config/dlcd_read.yaml`. A stricter rule in an adopted one could make a GREEN wrong. Found by State-Switch, 2026-12-30.

**Adopted, read first.** Washington County Ord. 920 (in force 2027-01-14); Clackamas County ZDO-294 (Table 315, 845 window and entry rules); Happy Valley Ord. 607 (the city's site refused the fetch: do not work round it); Sandy 26-042 DCA; Estacada Ord. 2026-012; Oregon City LEG 26-01, -02, -04; Milwaukie ZA-2026-001, -004; Hillsboro CDCA 26-0005; Portland Central City amendment; Lake Oswego LU 26-0019.
**Proposed only, log with hearing dates.** Milwaukie ZA-2026-003, Troutdale LU-0017-2026, Beaverton TA42026-00706, Tualatin PTA26-0003.

**Done when.** Every one of the 53 is entered in `dlcd_read.yaml`; every adopted text that touches a fourplex is read against our rules; stricter rules are encoded with their effective dates; the GREENs they hit are listed.

**Started 2026-12-30.** Codes-West (Washington County side, Portland, the 53-notice log) on `flats/codes-2027-west`; Codes-South (Clackamas side) on `flats/codes-2027-south`. Both ride rel42.

**Built 2026-12-30.** Hand-offs `../vicinitideals-worktrees/codes-2027-west.handoff.md` and `codes-2027-south.handoff.md`.
- Clackamas County ZDO-294 (01-01): on a corner or through lot the doors face the street nearest the building. Up to 55 of 1,094 GREENs go YELLOW, one at $100k a home or less.
- Estacada Ord. 2026-012 (01-13): no fourplex in C-1 and R-2. 8 of 10 GREENs lost, 2 affordable; YELLOW by name in rel42, RED after a screen at the 01-13 law.
- Milwaukie: up to 52 YELLOW to RED, no GREEN lost. Happy Valley, Sandy: none.
**Left.** (1) Oregon City LEG 26-01, -02, -04 (04 = geologic hazards, matters most): the council packet site refuses automated readers, a person must open it. (2) Happy Valley Ord. 607, signed copy, for the looser 5,000 sq ft fourplex lot. (3) Re-check: Milwaukie ZA-2026-003 after 2027-01-12; Tualatin after 01-25; Beaverton after 02-03 and 03-16; West Linn CDC-26-01 after 03-09. (4) Screen Estacada's 33 lots after 01-13.
