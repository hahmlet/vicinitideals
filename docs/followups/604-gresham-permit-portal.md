# 604. Gresham's permit portal: parking studies and permit data

**Tags:** [Claude] [Steph: go-ahead] [scan: NO]

Steph 2026-12-30: mass download attachments from permits like https://greshamor-energovweb.tylerhost.net/apps/SelfService#/permit/5679694c-91a3-4dd9-b1ee-83a39bbbdaad?tab=attachments to find parking studies (file names say nothing); also wants the permit data itself.

**Known:** the city says no account is needed. Our only overnight Gresham counts came from this portal: DR-21-00423 (Arts Plaza), DR-22-00328 (165th and Burnside), DR-21-00639 (West Powell). No robots file; terms not found; no bulk export found. A headless browser was refused with an invalid-credentials error on 12-30, a plain request was answered; Steph's Chrome was not connected. Pre-2005 permits: pits.greshamoregon.gov. Portland offers permit downloads (Portland Maps reports).

**Proposed:** (1) test Steph's one permit; stop if the site refuses scripts, no way round; (2) design-review cases for apartments and mixed use since about 2005, slowly, at night; (3) read the first pages of each file, keep parking and traffic studies, drop the rest; (4) the permit list (type, address, date, status, units) by a public records request that Steph sends. Files hold names and floor plans: keep them off GitHub.

**Test done 2026-12-30.** An ordinary browser opens the portal with no sign-in. Permit BLDMF-21-04936 (24 apartments, 17528 E Burnside): all 119 files, 212 MB, read; no parking or traffic study. The portal starts in 2021 and holds 144 design reviews, about 29 with homes (about 1,100 files, 3 GB, 6 hours). Older studies would sit in planning files the portal does not hold.
**Steph 2026-12-30:** "Download all files for Gresham. After download, purge receipts and docs that have zero chance of being useful in the future. Keeps plans, drawings, written decisions/instructions, applications, reports, etc." Running: all 29 cases (lane Gresham-Permits), a purge list written before any deletion, then every kept file read for parking studies. The other 115 design reviews and the building permits are not included; to be sized and offered.
**Still with Steph:** send the records request for the permit list since 2005: draft in `../vicinitideals-worktrees/gresham-permits/records-request-draft.md`; offered: a line asking for parking studies from apartment cases before 2021.

**12-30, later:** 424 of 1,110 files down (12 cases whole), then the site refused one file (401, a neighbourhood meeting note in DR-25-00223). Taken as restricted and skipped; resumed slower by lane Gresham-Files, which stops for good at a second refusal. The full set is nearer 4 to 5 GB. **The other 115 design reviews:** 1,741 files, very roughly 7 GB and 7 to 8 hours, 38 of the cases void, mostly shops, warehouses and schools; ten files named as parking or traffic studies, two already held. Offer once this set is done.

**Done 12-30 for the 29 housing design reviews.** 1,228 files (5.2 GB) downloaded, 51 purged under Steph's rule (fee slips, receipts, mailing lists, copies), 1,177 kept and indexed, on this PC only and out of git: ../vicinitideals-worktrees/gresham-permits/ (index.csv, purge-list.csv, parking-studies.md). One file is not public and one arrived broken. DR-22-00771 has no files.

Counted parked cars, three projects: Arts Plaza (six apartment buildings at night, 393 cars for 402 homes, 0.98 a home, five of the six in Portland; July 2021, Covid objection), 165th & Burnside (104 cars in 318 street spaces at 2 AM, 2022-02-03), West Powell (2 cars in 120 street spaces on a weekday night). 3rd Street Apartments only uses a national average. Useful to 549.

**Offered to Steph 12-30:** the other 115 design reviews (1,741 files, about 7 GB, 7 to 8 hours, 38 of them void). Pick: no, since the housing ones held only three counts.

**12-31, the other 115:** 1,736 of 1,741 files arrived; 98 purged, 1,638 kept and indexed. One new parked-car count: La Plaza Esperanza, 312 SE 165th (SE 165th, Ankeny to Stark, 33 spaces: 85 percent full at 7 AM and 8 PM on 2021-09-16; no overnight count, during Covid). A weak check for 549 at best.
