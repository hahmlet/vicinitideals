# 275. Duplicate OMs: skip the same file; merge a newer OM into its row or deal

[Claude] [Steph: go on the merge, lower priority] [scan: NO] -- asked 2026-12-15 ("how are we handling duplicate files?").

## Steph's answers (12-15)

1. Same file again: do not read it. Agreed.
2. Same property, different file: wants a "merge" -- update the row when no deal
   exists, put the new numbers into the deal when one does. Lower priority;
   asked for the lift first.
3. Two versions in one batch: read the newest, say the other was there. Agreed;
   "if identical, pick one and I don't care to know".
4. Second deal from the same OM: covered by the merge (2).

## Built 12-15 (1 and 3; migration 0162)

- `app/services/om_duplicates.py`: matched by SHA-256 in `attachments_meta[].sha256`.
  A job is status `duplicate` only when ONE earlier job had all its files; an OM
  resent with a new T12 is read. Failed, unread and deleted-deal jobs do not
  count. Row: "Already sent", link to the first (or its deal), "Read anyway".
- The email text is NOT read on a repeat; the reply says so (a price change
  written in the email needs "Read anyway").
- Same file twice in one email or drop: one copy kept, silently.
- Versions: the sorting call names the older one (`superseded`); tried on
  Claude with made-up PDFs 12-15, right twice (kept two years' T12s and a flyer).
- Rows from before: `scripts/om_backfill_file_hashes.py --apply`.

## Open: the merge (2 and 4), in two steps

A. **No deal yet** (small). After a read, match on cleaned address or tax lot
   against open rows and deals; badge "Seen before", old price -> new price; a
   Merge button folds the older row under the newer reading. Nothing to lose:
   review edits are saved only at Create.
B. **Deal exists** (medium). A side-by-side page, deal now vs new OM (price,
   unit mix and rents, other income, expenses, taxes), tick what to take, then
   write and recompute. Pieces that exist: scenario snapshots with revert
   (`app/exporters/snapshot.py`) for undo; `proforma_confirm` writes lines, but
   by deleting ALL income and expense lines, so it cannot be reused as is. The
   hard part is Steph's hand edits: compare three ways (first OM, deal now, new
   OM) and leave edited lines unticked. Unit types and expense lines need
   matching by name/category. No engine change. `email_create_deals` gets its
   "this OM already has a deal" guard here.

Decision pending: hand-edited numbers stay unless ticked (recommended), or the
new OM wins.
