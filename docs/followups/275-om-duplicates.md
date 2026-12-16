# 275. Duplicate OMs: skip the same file; merge a newer OM into its row or deal

[Claude] [scan: NO] -- asked 2026-12-15 ("how are we handling duplicate files?").

## Steph's answers

1. (12-15) Same file again: do not read it. Agreed.
2. (12-15) Same property, different file: a "merge" -- update the row when no
   deal exists, put the new numbers into the deal when one does. 12-16: "build
   the merge. If a number has been changed by hand, default to that one, but
   yes, the new deal might change it".
3. (12-15) Two versions in one batch: read the newest, say the other was there;
   "if identical, pick one and I don't care to know".
4. (12-15) Second deal from the same OM: covered by the merge.

## Built: same file, and versions in a batch (migration 0162)

- `app/services/om_duplicates.py`: matched by SHA-256 in `attachments_meta[].sha256`.
  A job is status `duplicate` only when ONE earlier job had all its files; an OM
  resent with a new T12 is read. Failed, unread and deleted-deal jobs do not
  count. Row: "Already sent", link to the first (or its deal), "Read anyway".
- The email text is NOT read on a repeat; the reply says so (a price change
  written in the email needs "Read anyway").
- Versions: the sorting call names the older one (`superseded`); tried on
  Claude with made-up PDFs 12-15, right twice (kept two years' T12s and a flyer).
- Rows from before: `scripts/om_backfill_file_hashes.py --apply`.

## Built 12-16: the merge (migration 0163, `app/services/om_merge.py`)

- Same property = same street address or a shared tax lot. The row says "Seen
  before", old price and new. Nothing merges without a click.
- No deal: the newer row keeps its numbers, takes the older one's where it is
  blank (a whole rent roll or expense list only when it has none), and the older
  row folds under it. Undo puts both back.
- Deal: `/ui/deals/email/{id}/merge` lists every number that differs; ticked =
  the deal takes the OM's. By hand = a deal number no earlier OM of that deal
  said: starts unticked. Saves the deal to History first, writes, recalculates.
- History puts back the model (price, rents, expenses), NOT the property facts
  (asking price, year built, NOI...); those are listed old -> new in the deal's
  notes.
- A deal made from an OM is not made twice by accident (create-deals opens the
  existing one unless "Create a second deal").

## Left out, take up if Steph asks

- A new broker named in the newer OM is not added to the deal.
- Loans with a typed-in amount do not change when the price does.
- Dates on the OM Inbox are UTC (an evening email shows the next day).

## Live 12-16 (5f8d2bf72), and one question

- Smoke and the live E2E passed (`E2E_OM_MERGE_ID=4d26df96-3dd0-4f04-a263-1033eddfd5c5`,
  Fran-Mar; looks, never merges). That deal holds no rents or expenses, so the
  merge would add all 22 units and 6 expense lines.
- **Steph to decide:** a unit the rent roll PRINTS at $0 (Fran-Mar: one vacant,
  asking $1,550; one manager's, $1,515) stays at $0. The 12-14 rule fills only a
  unit whose rent is blank (`om_rent.settle_rents`, `printed_rent is None`).
  Options: fill both, with the review page saying so (recommended: a vacant or
  employee unit still has a market rent, and any free rent is a cost of its own),
  fill the vacant one only, or leave both at $0.
- Review-page parser limit (e7648c8ba): a typed "1e999999" can no longer slow the
  merge page; a typed non-number no longer replaces the OM's figure.
