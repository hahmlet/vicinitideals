# 379. West Linn: the driveway check asks for a drive wider than the parking aisle

Tags: [Claude] [scan: YES -- toward green, about 4 West Linn lots, other places not counted]

Found 12-23 while proving the rel29 scan. The undrawn-driveway check (355) asks a 24 ft drive to fit inside the parking aisle;
West Linn's aisle is 23 ft, so no drive can be proven there. 31E02AB02000 goes GREEN to YELLOW in rel29 for this, probably wrongly.
Fix: read the drive width the code really asks, and count any other place with the same mismatch. Branch flats/west-linn-drive-379, off
flats/rel30.

**Status 2026-12-24:** 12-24 BUILT, in flats/rel31 (10 GREEN, all read).
