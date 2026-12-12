# 259. Claude Duet project ($500/week credits) -- ends 2027-01-07

Steph 12-11: one-time work, build nothing we come to rely on. Then (12-11,
later) ARCHITECTURE: the session "Claude Duet credits for Viciniti Deals and
FLATS" is the dedicated DUET SUPPORT AGENT -- it hands Duet work, Duet hands
it results, it tracks Duet's tasks (../vicinitideals-worktrees/duet-tracker.md)
and coordinates with the FLATS Primary Development Agent, which sends it any
Duet-shaped task (web legwork, document hunts, county records, Steph question
batches). "$500 a week is a ton, so send Duet everything you can."
DEADLINE 2027-01-07: the credits expire; Steph re-evaluates whether Duet is
worth keeping. Remove this item then (or keep it, on Steph's word).
Original three jobs below; the tracker holds the live task list.

## How Duet and Claude Code talk (checked 12-11)

- Native, official (support.claude.com "Get started with Claude Duet"): Duet
  can start a Claude Code session and message a running one, in the cloud or
  on this PC through Remote Control, and reads the session's reply in its own
  thread. A Claude Code session cannot start a conversation with Duet; Duet
  always speaks first. So Duet drives and the session answers.
- Found 12-11: Duet app settings > Other Claude work > "Claude's access to
  other Claude apps" is ON. Duet's Sessions list already shows the sessions on
  this PC (TOWER). Duet talks to the session "Claude Duet credits for Viciniti
  Deals and FLATS" (started 12-11, on this PC, so it reaches the FLATS lookup
  and the database). Not the Primary Development Agent: keep its context for
  releases. The PC and that session must be open for Duet to reach it.
- Not used: the third-party bridge github.com/calebgrimes/claude-duet-bridge
  (one person's project, 25 stars; needs a Cloudflare worker, a scheduled task
  and a token on this PC, and gives an email-reading agent a shell here).
  The native route does the same job.

## Brief for the Duet-facing session (Duet's first message points here)

You answer Duet. Do only these jobs, change no lot answers and no code, and
commit only to the output files named below.
- LOOKUP: Duet sends addresses or tax lot IDs. For each, call flats_find_lot
  then flats_lot_report; reply one line each: address, county, tax lot ID,
  colour, the main reason, the lot page link. Unfound = say so, never guess.
- SOLD: once, pull GREEN lots with a county-recorded sale in the last 24
  months (the stored assessor roll has sale price and date), newest first,
  up to 100; flag rows where the price likely includes an existing house.
- FETCH: Duet sends a document link; download it into the Files for Agent
  folder, name it after its source, reply with the path. Public documents only.
- QUESTIONS: from ../vicinitideals-worktrees/question-triage.md send the next
  batch of about 5 when asked, only after the previous batch's answers are
  filed. File each answer the same day (rulings register, scoped to its
  place, plus the follow-up / HUMAN_TODO line). Every question offers a
  write-in answer.

## Job 1. Green lot price seed (up to 100 examples)
For sale, under contract, or recently sold GREEN lots, with price, to seed
what our green lots sell for. Duet: browse Zillow, Redfin, Crexi, LoopNet,
Craigslist (land, lots, teardowns) in Multnomah, Clackamas, Washington; send
addresses to the session in batches for colour; keep the greens; for each,
find the sale or list price and the county record's sale history (PortlandMaps,
Washington County, Clackamas County assessor pages). Plus the session's SOLD
list. Output: one table -- address, tax lot, status (for sale / under
contract / sold), price, date, source link, price includes a house y/n.
Saved by the session to data/flats/price_seed_2026-12.csv.

## Job 2. Document and research errands
Find the documents the queue waits on; the session downloads them. Known list:
Forest Grove six PDFs (item 17), Wood Village 235.400/490 human copy (item 80),
Tigard downtown sub-area map (HUMAN_TODO 31), overlay maps with no public
layer (item 204: Canby, Cornelius, Estacada, Sandy, Durham, Sherwood, Happy
Valley, Clackamas historic), Gresham urban service boundary near Interlachen
(item 257), Molalla PDFs (item 53 b). The question triage's chores list may
add more. Steph 12-11: hunt down ANY document the queue needs, but contact
no one -- no emails, contact forms, records requests or calls, to any city,
county, agency or person. Public web only. If a document can only be had by
asking, list it (who holds it, what to ask for) for Steph to decide later.

YES (Steph 12-11): widen Job 2 into research errands -- the
source-scout jobs in the queue (street-class maps 247c / 205 item 2, docs to
fetch in 222 and 232, overlay maps with no layer 204, Gresham boundary 257,
CWS 2026 standards revision 237): Duet finds the layer or document, its date
and licence; the session downloads it and notes it on the item. Moves scout
work off Claude Code usage onto the Duet credits.

## Job 3. Question nagger
FIRST a Claude Code triage (agent "Question Triage", launched 12-11, writes
../vicinitideals-worktrees/question-triage.md): what earlier rulings already
answer, what is no longer relevant, and the rest in batches of ~5 similar
questions in plain English, each with a write-in answer. THEN Duet sends Steph
one batch at a time, waits until all 5 are answered, hands the answers to the
session to file, then asks for the next batch.

Triage DONE 12-11: 154 cleared by rulings, 74 obsolete, 32 analogy clears
that let lots through (list S1-S32 in the triage file) need Steph's yes/no
skim, 32 open questions in 7 batches. Send order: open batch 1 (possible
false greens), then the 32 skim items as ~7 batches of 5 (each: "keep as
built / change it / write in"), then open batches 2-7 (2.1 has a 2027-01-01
deadline, so it goes no later than second). Evidence notes:
../vicinitideals-worktrees/question-triage-notes/. Rulings made 12-04..12-11
sit on the rel18 / rulings-12xx / ttops-outside-pdx branches, not yet on
main: check those branches before filing an answer.

Not offered: a GREEN spot-check by street view (Steph cut it 11-28).
