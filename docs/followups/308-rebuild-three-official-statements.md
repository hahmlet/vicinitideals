# 308. Rebuild the other three Freddie official statements

**Status:** offered 12-20 after Steph asked how many fully documented Freddie
deals had been tested. Waits on Steph's pick.

**What.** Of the four official statements in
`C:\Users\Steph\Downloads\Credit Enhanced\` (each with sources and uses to the
cent), only 4252 Crenshaw (130483KH2) is rebuilt and checked by the engine
(`tests/engines/test_crenshaw_rebuild.py`). The other three were read only for
single facts (tax escrow months, senior share of the bonds):
Evergreen Heights (13079PC68), Elliot Baymeadows (74441XJG5), Paddock Club &
Fairways (837031H63). The CDC of Oregon structure (Steph's own workbook, not
an official statement) is rebuilt in `tests/engines/test_cdco_rebuild.py`.

**How.** As the Crenshaw rebuild: enter each closing with generic settings,
compute, and read back against the statement's sources and uses and bond
schedules; undisclosed items (NOI, Freddie fee rates, junior coupons) entered
as labelled assumptions. Bible: `C:\Users\Steph\Repos\fundingoregon\freddie-ce-bible\10-official-statements.md`
(pull first). Each mismatch is a finding.
