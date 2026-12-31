# 650. Walls with under 5 ft of street line facing them are let off windows

Found 2026-12-30 while reading item 649. The window check skips a wall when less than 5 ft of street line faces it (`facing_min_ft`). No code or guide read so far sets a least length: Portland counts "a segment of a lot line" at any length. So some live GREENs may owe windows on a wall we let off.

Being done: where the 5 ft came from; re-judge every GREEN with the floor near 0; read the ones that would turn YELLOW (real street line or map noise); then set the right test. File: ../vicinitideals-worktrees/short-street-lines-650.csv.

**Sized 12-31 UTC (Read-42P):** 15,870 greens re-judged, 4 turn YELLOW with no floor. Real: 1818 SE 114th Pl, 8120 SW 56th, 901-951 NE 55th (held in rel43). Noise: 758 SE 18th, Hillsboro. None at $100k a home or less. **Fix, on flats/lane-streets-644:** floor about 1 ft, and test the ground beside the piece (street or open ground = street; another lot along it = not). May free 12916 NE Oregon St (1N2E35BD  -07700) once its plat is checked. Table: worktrees folder `short-street-lines-650.csv`.
