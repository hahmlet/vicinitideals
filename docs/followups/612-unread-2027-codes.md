# 612. 2027 city codes adopted since October that we have not read

**What.** The state's notice list (DLCD) has 53 notices since 2026-10-10 that are not in `flats/config/dlcd_read.yaml`. A stricter rule in an adopted one could make a GREEN wrong. Found by State-Switch, 2026-12-30.

**Adopted, read first.** Washington County Ord. 920 (in force 2027-01-14); Clackamas County ZDO-294 (Table 315, 845 window and entry rules); Happy Valley Ord. 607 (the city's site refused the fetch: do not work round it); Sandy 26-042 DCA; Estacada Ord. 2026-012; Oregon City LEG 26-01, -02, -04; Milwaukie ZA-2026-001, -004; Hillsboro CDCA 26-0005; Portland Central City amendment; Lake Oswego LU 26-0019.
**Proposed only, log with hearing dates.** Milwaukie ZA-2026-003, Troutdale LU-0017-2026, Beaverton TA42026-00706, Tualatin PTA26-0003.

**Done when.** Every one of the 53 is entered in `dlcd_read.yaml`; every adopted text that touches a fourplex is read against our rules; stricter rules are encoded with their effective dates; the GREENs they hit are listed.

**Started 2026-12-30.** Codes-West (Washington County side, Portland, the 53-notice log) on `flats/codes-2027-west`; Codes-South (Clackamas side) on `flats/codes-2027-south`. Both ride rel42.
