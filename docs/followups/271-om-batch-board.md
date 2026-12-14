# 271. OM batch board: send many OMs at once, one row per OM

[Claude] [Steph] -- asked 2026-12-13; waits on Steph's answers to the batch questions.

## What Steph asked (2026-12-13)

"Can we handle batch OM submission? I'm envisioning a UI/UX where I can see
all individual jobs, one row per OM?"

## Where it stands today

- `/ui/email-inbox` (`app/templates/email_inbox.html`, route `email_inbox` in
  `app/api/routers/email_ingest.py`) already lists one row per inbound email:
  subject, sender, received, attachment chips, status badge. Static page, no
  live refresh, no OM read result (address, price, checks) in the row.
- Many forwarded emails already run side by side (Celery), so "forward 10
  emails" works today, 10 rows.
- One email with several PDFs is read as ONE property: `_read_om_for_email`
  (`app/tasks/email_ingest.py`) hands every staged PDF to one Claude read.
  That is right when the PDFs are one OM split up (OM + T12 + rent roll) and
  wrong when they are five different OMs.
- No upload on the site: email is the only way in.

## Questions put to Steph

1. How to send a batch: forward one email per OM (works now) / one email with
   several OMs attached / drag many PDFs onto a page on the site.
2. Several PDFs in one email or one drop: Claude sorts them by property, one
   row per property (recommended) / always one property / always one row per PDF.
3. "OM read" email in a batch: one per OM (as now) / one summary when the
   batch finishes.

## Planned build (once answered)

- Board: one row per OM -- address, asking price, status (waiting, reading,
  complete, needs a look, could not read), checks tied (e.g. 4/5), missing
  items, link to the review page; refreshes itself while anything is reading.
- Splitting an email or drop into one job per property (child rows), each with
  its own read, checks and review page.
- Tests: tests/api for the board and split; tests/e2e for the board page.
