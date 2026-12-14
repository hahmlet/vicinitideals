# 272. OM batch board: send many OMs at once, one row per OM

[Claude] -- asked 2026-12-13 (numbered 271 at first; renumbered, another session took 271). Built 12-13.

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

## Questions put to Steph (answered 12-13)

1. How to send a batch: forward one email per OM (works now) / one email with
   several OMs attached / drag many PDFs onto a page on the site.
2. Several PDFs in one email or one drop: Claude sorts them by property, one
   row per property (recommended) / always one property / always one row per PDF.
3. "OM read" email in a batch: one per OM (as now) / one summary when the
   batch finishes.

## Steph's answers (12-13)

1. Both: one email with several OMs attached, and dragging PDFs onto the site.
2. Claude sorts the files by property (one row per property).
3. One reply per email that came in, sent only when every OM in it is done
   (a job that fails counts as done). Uploads send no email: they are
   watched on the board.

## Built and LIVE (12-13, eceaebed3; deploy smoke passed, live E2E passed)

- `/ui/email-inbox` is now the "OM Inbox": a drop box (up to 40 files, one
  request per file, then start) and one row per job, refreshing every 5 s
  while any is waiting or reading. A split email/upload is not a row.
- Two or more PDFs: `app/services/om_batch.py` sends each PDF's first two
  pages (spreadsheets by name) in one low-effort call and groups them; several
  properties become child `InboundEmail` rows (`parent_id`, migration 0160)
  each read by its own `read_om_job` task. A failed sorting call = one job per
  PDF. The email text stays on the parent (it speaks of all of them).
- `_finish_batch` sends the one reply once (claims `notified_at`), threaded
  under the forward via the stored `message_id`.

## Open

- Own lane LIVE 12-14 (621d15649; Steph: up to 10 at once): queue `om`, container
  `worker-om`, `--autoscale=10,1`. Before, OM reading shared the 2-slot
  analysis lane with scenario computes, imports and exports.
- A worker that dies mid-read leaves a job "Reading" and its email unanswered.

## Planned build (as first written)

- Board: one row per OM -- address, asking price, status (waiting, reading,
  complete, needs a look, could not read), checks tied (e.g. 4/5), missing
  items, link to the review page; refreshes itself while anything is reading.
- Splitting an email or drop into one job per property (child rows), each with
  its own read, checks and review page.
- Tests: tests/api for the board and split; tests/e2e for the board page.

## OM test corpus (12-14)

Steph wants ~100 public OMs as a base of data (collected via the Duet
session); what to do with them is Steph's call later ("we will test various
ways"), so nothing is read or spent yet. Drop 1: 23 PDFs (159 MB), copied
(not moved) from Steph's Downloads to `data/om_corpus/2026-12-14-duet/pdfs/`
(gitignored) with Duet's `om-index.csv` and `files.csv` (file -> index row;
the three cityfeet `document*.pdf` are Trymax, The Topanga, Fountain Court).
All 23 open and have a text layer; Roseland Apartments has a row but no file.
