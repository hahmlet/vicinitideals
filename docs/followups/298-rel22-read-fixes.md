# 298. rel22 read: wrong REDs from the side-door fix, one too-harsh loss

Opened 2026-12-19 from the rel22 move read (../vicinitideals-worktrees/rel22.read.md; ledger rows tagged rel22 on 137 /root/read_ledger.csv, last verdict per lot wins). rel22 has 0 false GREENs; every error below only makes lots look worse.

## A. 17 lots wrongly RED (Y>R) -- regression from rel21b-read-fixes F3 (1e25d034a)
`side_door_checked` in flats/ingest/quadfit.py swaps in the side-door reading; after the swap `court_short` no longer sees the fit miss, so the L-court and parallel-court last tries in `_screen_lot_whole_once` never run and the rel20b YELLOW plan is lost. Proven on all 17 by re-screening with the old `_side_red_elsewhere` (137 /root/rd22/tr_old*.txt).
Lots: 1N3E32AD-03200, 1N3E32DA-00400, 1N2E36AA-02500, 1S3E10DA-06300, 1S3E13AB-01801, 1S3E24AA-00800, 1S202CC17000, 1S128AA01300, 1S115CA00400, 1S115BC04601, 1N331AC02500, 22E06AD00100, 22E17AB02901, 1S111CC00100, 1S213BA00600, 32E16BA10800, 1N3E21DA-03700 (Multnomah spelling has two spaces before the dash in lot lists).
Fix: swap only the displayed reading and keep the fit miss where `court_short` and the parallel gate read it (or run the L/parallel tries before the swap). Test: the 17 come back YELLOW; the 17 Gateway lots F3 fixed stay RED; 1S101AC01300 stays GREEN.

## C. 1S2E15DD-02700 lost green -- too harsh
YELLOW on slope 5.29 vs 5.0; a green mirrored plan at 4.71 exists. Let the passing/mirror search run on the first screen (court-setback hold off) before the second screen compares colours, in `_screen_lot_whole_once`.

## B. 52E09CA01500 (Molalla R-2) probably wrongly RED -- Someday (1 lot, Y/R only)
Building now 63.9 ft back on the 24 ft drive, fails the 20 ft front maximum and fire reach; rel20b had it 11.2 ft back, YELLOW. Same gap as the molalla-streets hand-off: `_front_max_flush` only slides the plan. Placement search inside the front-maximum band would fix it (see 297 (c)).

## Status
- 12-19: A + C sent to an encoder (branch flats/rel22-read-fixes off rel22 cca631471), to ride the next scan. rel22/rel23 may go live first: no false GREEN, the 17 are Y>R only and are fixed forward.
