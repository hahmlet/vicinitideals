# 517. Hillsboro: front doors that face only the end of a dead-end street

**Tags:** [Claude] [scan: YES -- false GREEN, 2]

**Status:** BUILT 12-24, branch flats/reader-finds-520, for rel32 (flats/ingest/door_end.py): 1N235CD02000 and 1S204AB01400 YELLOW with a flag (Steph 12-24), held in run 156.

Hillsboro says a street's end is not lot frontage (or/washington/hillsboro/12.50/12.50.110.txt#L35) and that the entry must face the street or be within 45 degrees (cdc.12.50.700-920.design.txt#L40-L47). All 216 Hillsboro GREENs swept: only these two. No other city in the three counties prints it.

Fix, if Steph agrees: in Hillsboro a street's end is not the street the doors face. Do not drop every line the street-end reading flags: 1S206D000800 and 1S206D000900 are right (8th Ave runs past the doors). See ../vicinitideals-worktrees/rel31.N2.read.md.
