# 275. Duplicate OMs: catch the same file, and the same property, before it is read again

[Claude] [Steph: go/no-go on the proposal] [scan: NO] -- asked 2026-12-15 ("how are we handling duplicate files?").

## Today: no handling (read from the code and production 12-15)

- Same PDF sent twice (two emails, or email then upload): two rows, two paid
  reads, and either can become a deal. Happened: "Fw: 3 options" 12-12
  (4d26df96 and 72007e6c) carry the same Fran Mar PDF (same SHA-256); one is a
  deal, the other still sits in review.
- Same PDF twice in ONE batch, or an old and a new version of one OM: the
  sorting call should put them with one property, and `_read_job` hands every
  PDF in the group to one read, so two versions' numbers can mix.
- A repeat webhook for the same email makes a second row (the Resend email id
  is not stored).
- `email_create_deals` has no status guard: submitting a review page again
  after its deal exists makes a second deal.
- `stage_file` already computes a SHA-256, but keeps it in Redis only (7 days).
- The 23 corpus PDFs hold no identical files.

## Proposed

1. Identical file (same SHA-256, same org): do not read it. The row says
   "Already sent <date>" and links to the first row or its deal, with a "Read
   anyway" button. A failed or spam first read does not count. Store the hash
   per file in `attachments_meta` (or an indexed column) for new rows. Inside
   one batch, drop the second copy. The batch reply names what was skipped.
2. Same property, different file (cleaned address or tax lot matches an earlier
   job or deal): read it, mark the row "Seen before", link the earlier one, show
   old vs new price. Never merge or block: it may be a price cut.
3. Two versions of one OM in one batch: read the newest, note the other.
4. Guards: store the Resend email id (unique); a review page whose deal exists
   asks before making another.

Tests: tests/tasks/test_email_ingest_batch.py, tests/api/test_om_batch_board.py,
and the OM inbox E2E for the badge.
