# 252. Fewer or no parking stalls where street parking is freely available

[Claude] [Steph: later -- says when] [scan: YES -- toward green]

Steph 2026-12-09, closing the parking trial (219): "We are going to consider less or no parking, but this is going
to be highly location-dependent. i.e. if street parking is freely available, we consider it. That's for later tho."

Starting facts (trial 219, hand-off ../vicinitideals-worktrees/parking-trial-219.handoff.md, branch flats/parking-trial-219, final tip 0c9096fd6, switch OFF; 13 turning-only yellows never re-screened):
- With NO parking, 2,982 of 4,186 near-miss reds (fit miss < 10 ft + parking-only, run 142 / rel17 inputs) stop being red.
- The prototype switch `FLATS_PARKING_TRIAL=bare` on that branch already screens a lot with no court.
- Standing ruling 2026-09-18 ("4 is enough to sell") keeps 4 stalls as the floor until Steph changes it.

Open when Steph picks it up: what counts as "street parking freely available" (a measure per lot: curb length on
the lot's own street(s), no restriction / no permit zone, kerb not taken by the drive); where the code itself lets
fewer stalls (each city's minimum); colour and flag for a reduced-parking pass. Not started.
