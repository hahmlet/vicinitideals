# 382. Washington County street-connection rule read too widely

Tags: [Claude] [scan: YES -- toward green, up to 17]

Found 12-23 by the second wrong-RED read (vicinitideals-worktrees/wrong-red-2.md, 100 near-miss REDs: 4 wrong, all would be YELLOW).

17 REDs fail only this rule and already meet both block limits; 5 more have another fail, 74 more are over on the block perimeter alone. Code: or/washington/_unincorporated/cdc.408.neighborhood-circulation.txt#L342-L345. Read each before any opens.

Branch flats/washco-connection-rule-382, off flats/rel30.

**12-23, cause found:** Aloha Map 7.2 (PDF page 21, reissued February 2025) carries an old position tag, so our trace sits 4,992 ft
west and 8,502 ft north of true. 654 traced features are phantom: 45 live REDs on this alone, 25 YELLOWs, about 12 with no other
hold (not screened). Page 22 draws the same green in the right place. Fix: re-trace Aloha from pages 20 and 22 only. The earlier
"up to 17" is at most one (1N119BB05700, its symbol needs a hand check); do not loosen on block size (1S107BC08600 would be a false GREEN).

**Status 2026-12-24:** 12-24 BUILT 5f48d029, in flats/rel31 (11 GREEN, all read); rest is 508.
