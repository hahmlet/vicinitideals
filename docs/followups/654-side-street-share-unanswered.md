# 654. Portland's side-street driveway limit left unanswered on 38 live greens

Found 2026-12-31 UTC by Red-Fix-641. On corner lots no more than 20 percent of the land between the building line and the side street may be driveway (33.266.120, line 22 of the stored text). 520 Portland lots (38 GREEN, 482 YELLOW in run 175) carry the check with no answer, and no answer does not hold a lot out of GREEN. Settled corners where the drive clears the limit on the longer street and not on the shorter.

**Now (Corner-Check):** read the 38, hold what fails; then make an unanswered share hold a lot YELLOW.

**Answered 12-31 UTC (Corner-Check):** all 38 greens pass. A small fix that answers the share is built (flats/corner-parking-653 0d4f1be67); it rides rel44 if its trial passes before 10:00 UTC.

**Fix passed its trial 12-31 UTC:** flats/corner-parking-653 aeec5b061, on rel44's try-out branch; 537 lots to scan, no moves expected. An unanswered share now holds a lot YELLOW.
