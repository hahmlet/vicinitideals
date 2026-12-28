# 563. GREENs resting on a car turn that was never checked

**Tags:** [Claude] [scan: YES -- false GREEN check]

Found 2026-12-27 by Clack-Drive while building 351: Cornelius, Troutdale, Gresham, Fairview and Sandy may have GREENs whose cars' turn into or out of the stalls was never measured. STARTED 12-27, branch flats/turns-563: count them in rel36's results, measure each, make the check run everywhere, re-screen what fails. For rel37.

BUILT 2026-12-27, 116af683e. The five places named above were wrong. Real count 150 GREENs in rel36: Beaverton 123, Gladstone 16, Hillsboro 8, Estacada 3. All 150 re-screened: 139 stay GREEN with a plan the car can drive, 11 go YELLOW. Re-screen list 4,134 lots; the 417 GREENs must run. Hand-off: vicinitideals-worktrees/turns-563.handoff.md. Must ship with 351.
