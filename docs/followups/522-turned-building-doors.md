# 522. A building turned to fit is not asked again about its doors and steps

**Tags:** [Claude] [scan: YES -- false GREEN, 1]

**Status:** 12-24 one lot held in rel31; lane reader-finds-520 RUNNING.

flats/ingest/all_holds.py held_turned turned 40 GREENs; one now stands end-on to its only street and has no stored step height. Fix: turn_passes refuses a plan with no door side or no step height. The other 39 have both.
