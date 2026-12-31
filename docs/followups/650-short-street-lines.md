# 650. Walls with under 5 ft of street line facing them are let off windows

Found 2026-12-30 while reading item 649. The window check skips a wall when less than 5 ft of street line faces it (`facing_min_ft`). No code or guide read so far sets a least length: Portland counts "a segment of a lot line" at any length. So some live GREENs may owe windows on a wall we let off.

Being done: where the 5 ft came from; re-judge every GREEN with the floor near 0; read the ones that would turn YELLOW (real street line or map noise); then set the right test. File: ../vicinitideals-worktrees/short-street-lines-650.csv.
