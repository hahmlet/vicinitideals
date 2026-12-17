# 284. Delete an OM from the inbox

Was numbered 283 until 12-16 (another item took 283 the same day); code comments still say 283.

[Claude] [scan: NO] -- asked 2026-12-16 ("add a "delete" button for OM import so
we can delete dupes").

Built 12-16 (`app/services/om_delete.py`, no migration): a Delete on every row,
with Undo above the table until the page is left.

- Hidden (status `deleted`), not erased. A deal made from the OM stays. The same
  file sent again is read afresh.
- Deleting the first of two identical files hands its reading to the copy that
  stays (the copy was never read). Its old links lead to the copy.
- No Delete while an OM is being read; a row stuck for over an hour has one.

Left: ship it (gate, push, deploy; no OM may be mid-read), then the live E2E
`test_an_om_can_be_deleted_and_put_back`. Close once live.
