# 300. Data-first review of the screen: step caching and a cleaner core

Opened 2026-12-20 from an outside senior engineer's comment relayed by Steph ("ask whether you have a data problem first"; ~500k lines is a yellow flag for conceptual clarity / whack-a-mole). Offered to Steph as two options; waiting on a yes for either.

Measured 12-20: Python ~500k lines in all, of which tests ~250k (flats/tests 164k, tests 86k). FLATS product code ~139k; app ~94k; scripts 17k. City rules are data, not code: flats/config YAML ~163k lines. The screening core is concentrated: flats/ingest/quadfit.py 15,093 lines, flats/score/screen.py 7,297.

Data-shaped wins already taken: reach scope (scan only lots a change can touch), sleeping reds, grey big lots, read ledger.

## Option 1 -- remember each step's answer per lot (step cache / trace store)
Every scan recomputes a lot end to end. Storing per-lot intermediate results (geometry, parcel facts, per-stage outcomes) keyed by the inputs and the code of that stage would let a change recompute only the stages it touches. Also gives reach a trace store, so a code change no longer falls back to a full scan without --declared-lots. Expected: big cut in scan hours for most changes; cost is storage and invalidation care.

## Option 2 -- break the screening core into named stages
quadfit.py and screen.py hold many interleaved last tries and place-specific branches; fixes in one corner break another (example: 298 A, rel21b F3 broke 17 lots). Split into stages with explicit inputs/outputs and move place-specific variation into config where possible. Behaviour must not change: prove with a full-scan fingerprint equal to the pre-refactor run. Large; risky; do in a worktree.

Order if both: 2's stage boundaries are what 1 caches, so design them together.

## Timing (proposed to Steph 12-20, awaiting yes)
Steph: this is pause-other-development work. Proposal: plan the stage layout on paper now (no pause); freeze new screen features ~1 week before the full check sweep (~2027-01-18) and do option 2 then; the sweep's full scan doubles as the no-change proof (fingerprint must equal the pre-refactor answers, except what the sweep itself is meant to find -- compare the refactor on the old code's skipped-lot answers separately); then build option 1 on the new stages.

- Left from 377 (12-24): the January clean-up measures two of the five safety tests on the paved row.
