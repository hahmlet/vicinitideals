# 314. Freddie validation: junior bond papers for the four rebuilt deals (waiting on Steph)

**Status:** OPEN 12-20. Steph's first EMMA download (12-20 evening) held OTHER deals (Clipper Cove,
Forest View, Palmera, two NYC HDC 2026 issues), not the four deals' junior papers; those are still
needed. Clipper Cove rebuilt 879c57ca5; validation log in the session scratchpad
(`emma/FINDINGS_LOG.md`; decisions in 316).

**What.** Steph 12-20 picked "You download from EMMA" and "Junior bond papers" first,
from the cloud session's list (`freddie-ce-bible/13-document-pull-list.md` on branch
`claude/project-thread-lm643c` of hahmlet/fundingoregon, deals 1-4). For 4252 Crenshaw,
Evergreen Heights, Elliot Baymeadows and Paddock Club, Steph saves into
`C:\Users\Steph\Downloads\Credit Enhanced\` the junior bond offering papers and any
continuing-disclosure (yearly) reports.

**Then.** Replace the ASSUMED inputs in `tests/engines/test_crenshaw_rebuild.py` and
`tests/engines/test_os_rebuilds.py` with the printed ones (junior coupons, whether unpaid
interest accrues, actual income and coverage), and check the rebuilds still match. Answer
keys go beside the existing ones (scratchpad `os_<deal>/answer_key.md` pattern).

**Done so far.** NYC HDC 2025 C/D (list deal 13, the only reachable public link; the
Stifel links for deals 12, 19-21 are 404) rebuilt in `tests/engines/test_os_rebuild_nyc_pact.py`.
