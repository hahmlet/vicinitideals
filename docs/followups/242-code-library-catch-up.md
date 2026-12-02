# 242. Code library catch-up: documents added since the 10-31 rollout are not cut

[Claude] [Steph 12-02: GO, start after rel16 ships] [scan: NO -- text layout only; citations move]

Steph asked 12-02 whether the new code we found and encoded made it into the readable, section-cut library (item 73).
It has not. Measured on flats/rel16 (5e066dc40): **240 city documents were added under flats/provenance/docs since
2026-10-31, and none is in its city's sections.json.** There are also 11 new state and region documents (ORS 197A, OAR
660-023-0200, OFC/ORSC guides, Metro 3.08), and state-level files were never cut.
The biggest backlogs are Wood Village (41 new, city never cut), Portland 36, Clackamas county 35, Canby 18 (city never
cut), Multnomah county 16, WashCo 13 and Gresham 12. The rest of the cities have 1-10 each. Re-downloads of
documents that were already cut, and whether they need a recut, were not checked.

The rule text and citations are fine. The gap is only that the new text is still in whole-document form. It has not been
broken into readable per-section files with clean text.

Plan, when Steph says go:
1. **After rel16 ships.** Cutting moves citations, so it would collide with a release in flight.
2. Run flats-section-cutter lanes by county: recut, carry citations, and run `scripts/flats_carry_answers.py`.
3. Add a guard test so this can't happen silently again: a new document must either be cut or be listed as a known
   whole-document gap in docs/followups/73-code-library.md.
4. **Cut at intake from now on (Steph 12-02 asked; coordinator recommends yes).** When a new document is stored, cut it
   into sections in the same step, before any rule cites it, so no citations ever need to move. If a document can't be
   cut (scanned image, no section numbers, no page map), it is stored whole and listed as a known gap in item 73. The
   guard test in step 3 enforces this. Put it in the flats-encoder, flats-source-scout and credit-worker briefs.
