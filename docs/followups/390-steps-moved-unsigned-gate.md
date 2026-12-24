# 390. A "steps moved" hold on the unsigned reading alone turns a good plan down

**Tags:** [Claude] [scan: YES -- toward green, not counted]. NEW 12-23, found by the 373 lane.

**What.** The search for another plan finds a GREEN one, and the search's own final gate refuses it because the plan's
unsigned (preliminary) reading has gained the "steps moved" hold. The unsigned reading was YELLOW already; the signed
reading, which sets the lot's colour, is GREEN. Seen on Beaverton 1S114BD01900 (GREEN live, YELLOW in rel29 and after),
1 of 257 lots tried. It errs cautious.

**Where.** `flats/ingest/all_holds.py` and `flats/ingest/quadfit.py`: the test that a found plan is no worse than the first.
The gate's blind spot came with the 318 search; 373's driveway check is what set it off on this lot. BUILT 62537b393
(flats/steps-moved-gate-390), 966-lot trial queued.

**Do.** Find the change, count the lots it holds, then let the gate pass over that hold only when it stands on the
unsigned reading alone. Nothing the signed reading asks may be passed over.

**Test.** 1S114BD01900 GREEN again; a plan whose signed reading carries the hold is still refused. Own trial: the lots
whose search found a GREEN plan and refused it, plus a control of GREENs.

**Status 2026-12-24:** 12-24 BUILT 62537b393, in flats/rel31.
