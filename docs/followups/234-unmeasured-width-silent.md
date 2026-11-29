# 234. A required lot width that was not measured is skipped silently (GREEN possible) outside Wilsonville

[Claude] [scan: YES -- possible false GREEN]

Found 2026-11-29 by rel14-b: where a zone states a minimum lot width (at the building line, or average) and the data
did not measure that width for a lot, the screen skips the check instead of holding the lot -- against the standing
invariant "unmeasured = conservative". rel14-b added a Wilsonville-only hold (flag MEASURE-LOT-WIDTH-LINE). Lane rel14-e
makes it general (every city that states a width), counts the GREENs it holds (bound), and reads why the width went
unmeasured (fix the measurement where it can be measured rather than holding).
