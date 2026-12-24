# 385. A narrow driveway hard against the aisle's far side can leave the first stall unreachable

Tags: [Claude] [scan: YES -- possible false GREEN, up to 59 live GREENs, most expected to stay GREEN by sliding the drive]

Found 12-23 by lane 376. The turning check assumes the drive is as wide as the parking aisle. Where a 12 ft drive enters from the
side street hard against the aisle's far side, a car cannot turn into the first stall (shown for Portland's 36 ft court; other
cities' court sizes being tested). The same drive in the middle, or by the stalls, works. 59 live GREENs have a side-street drive
and a court under 52 ft long; most of the 25 looked at are drawn against the far side.

Do: measure the turn from the drive as drawn; slide the drive first (about 7 ft looks enough); YELLOW with a plain reason only if no
slide works. Share one car-path measure with 378, not a second one. Branch flats/narrow-drive-385, off flats/rel30.

**12-23, tested by court shape, lots not re-screened:** of the 59, 28 fail wherever a 12 ft drive is slid (27 still GREEN live): Portland
10, Washington County 11, Oregon City 4, Beaverton 2, Gresham 1. The other 31 pass once slid. Rescues to try first: deeper aisle, aisle
kept full width past the row, a wider drive.
