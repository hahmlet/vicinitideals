# 333. Steps in the gap beside the parking are read as landing on the parking

[Claude] [scan: YES -- 1,161 RED to YELLOW, 0 GREEN] Status: open, lane beside-steps-333 RUNNING.

`flats/ingest/foundation_cap.py` `stair_room_of` (~374; 847a0d3ee, item 213) gives a
court beside the building no standoff, though the drawn court band already includes
the 5 ft clear gap. 1,161 lots are RED on this alone (Portland 1,128); 30 of 30
re-screened open to YELLOW. 685 more steps reds do not clear outright; 1,093 YELLOW
lots may lose FOUNDATION-STAIR-MOVED. Fix: use `standoff_ft` for a beside court too;
correct the test in flats/tests/test_stair_room.py (~88).
Report: `../vicinitideals-worktrees/wrong-red-3.report.md` lead 1.
