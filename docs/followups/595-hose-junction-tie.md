# 595. Fire hose route at a junction depends on which road the file lists first

**Tags:** [Claude] [scan: YES -- possible wrong GREENs, not counted]

Found 2026-12-28 (Lane-Fire, building 587). Where a lot's street line is as near one road as another at their junction, flats/fit/fire.py (hose_offsets, `nearest`) takes whichever comes first in the road file. 1S2E12BD  -06801 (Portland) is GREEN at 154.8 ft that way; from the other road, a paved street against a gravel one, it reads 162.9 ft (limit 155). Held YELLOW in rel39.

**Do:** count GREEN lots whose nearest road is a tie (or within a foot or so) and where the two answers differ in colour; make the choice fixed and cautious, or measure from both and keep the one a truck can really use. Tests, then a re-screen of the ties only.
