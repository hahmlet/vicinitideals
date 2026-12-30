# 604. Gresham's permit portal: parking studies and permit data

**Tags:** [Claude] [Steph: go-ahead] [scan: NO]

Steph 2026-12-30: mass download attachments from permits like https://greshamor-energovweb.tylerhost.net/apps/SelfService#/permit/5679694c-91a3-4dd9-b1ee-83a39bbbdaad?tab=attachments to find parking studies (file names say nothing); also wants the permit data itself.

**Known:** the city says no account is needed. Our only overnight Gresham counts came from this portal: DR-21-00423 (Arts Plaza), DR-22-00328 (165th and Burnside), DR-21-00639 (West Powell). No robots file; terms not found; no bulk export found. A headless browser was refused with an invalid-credentials error on 12-30, a plain request was answered; Steph's Chrome was not connected. Pre-2005 permits: pits.greshamoregon.gov. Portland offers permit downloads (Portland Maps reports).

**Proposed:** (1) test Steph's one permit; stop if the site refuses scripts, no way round; (2) design-review cases for apartments and mixed use since about 2005, slowly, at night; (3) read the first pages of each file, keep parking and traffic studies, drop the rest; (4) the permit list (type, address, date, status, units) by a public records request that Steph sends. Files hold names and floor plans: keep them off GitHub.

**Test done 2026-12-30.** An ordinary browser opens the portal with no sign-in. Permit BLDMF-21-04936 (24 apartments, 17528 E Burnside): all 119 files, 212 MB, read; no parking or traffic study. The portal starts in 2021 and holds 144 design reviews, about 29 with homes (about 1,100 files, 3 GB, 6 hours). Older studies would sit in planning files the portal does not hold.
**Steph 2026-12-30:** "Download all files for Gresham. After download, purge receipts and docs that have zero chance of being useful in the future. Keeps plans, drawings, written decisions/instructions, applications, reports, etc." Running: all 29 cases (lane Gresham-Permits), a purge list written before any deletion, then every kept file read for parking studies. The other 115 design reviews and the building permits are not included; to be sized and offered.
**Still with Steph:** send the records request for the permit list since 2005: draft in `../vicinitideals-worktrees/gresham-permits/records-request-draft.md`; offered: a line asking for parking studies from apartment cases before 2021.
