# 258. OM email intake: read the PDF, cite every number, one-click deal

Steph 2026-12-11 (finance named; major feature, worktree
`../vicinitideals-worktrees/om-intake`, branch `feature/om-intake`).
APPROVED 12-11. BUILT + LIVE 12-11 (7affac3e7, 90a9976cd, 4dd147bfc + security fix). Claude key on VM 114 12-11 (worker test call OK). Waits on Steph: a real OM forwarded and the review page checked (E2E: tests/e2e/test_email_om_review.py with E2E_OM_EMAIL_ID).

## Goal

Forward a broker email with an OM PDF -> a Deal draft in as few clicks as
possible. Steph checks every number against where it sits in the PDF (FLATS
page-check style). Preset (deal type + financing template) picked by the
address the email is forwarded to, a code word, or on the review screen. Only
Steph forwards; it only has to work for Steph.

## Where it stands (read 2026-12-11)

- Intake: Resend inbound (Svix-signed) `POST /api/email-ingest` ->
  `InboundEmail` row -> Celery `app/tasks/email_ingest.py:process_inbound_email`.
  Built 2026-05-11/12 (Cloudflare Worker replaced by Resend, 68cfa08bd); last
  touched 9b2a75e28 (2026-09-29).
- Extraction: local Ollama (`settings.ollama_model` qwen2.5:7b via Instructor)
  on subject + first 2,000 chars of the body only: address, asking price,
  units, property type, broker. There is no Ollama service in docker-compose
  and no GPU on the homelab, so extraction is probably failing or empty in
  prod. NOT CONFIRMED: the prod DB read was blocked by the permission
  classifier on 12-11. Check `inbound_emails` status counts and
  `/ui/email-inbox/{id}/debug-log.txt`.
- The PDF is never read at ingest. It is staged in Redis for 7 days
  (`proforma:{task_id}:*`). The review page `/ui/deals/email/{id}/review` asks
  for a deal name and typed revenue/opex page numbers per file.
  `POST .../create-deals` makes Opportunity/Project/Scenario, hardcodes
  `ProjectType.value_add`, preloads equity, and redirects to the builder
  wizard. The proforma import (pdfplumber on the typed pages + Ollama) runs
  there.
- Suggestions carry a confidence float and no source location.

## Options researched 2026-12-11

- Claude API: PDF input (600 pages). Citations give a page range + the exact
  `cited_text`; no coordinates; image-only pages are not cited. Citations
  CANNOT be combined with structured outputs (HTTP 400). Documented
  workaround: a "one line per field" prompt, parsed in code. Files API GA
  2026-08-19.
- Box from a quote: find `cited_text` among the cited page's word boxes
  (PDFium/PyMuPDF) and draw the highlight. FLATS page check already renders a
  page with a box (`flats/provenance/sheet.py`, PDFium). Firewall: the app may
  reuse the idea, but copy the helper rather than touch flats/ in a commit that
  touches deal models/routers.
- Self-hosted parsers with page + box, now CPU-capable: Docling v2.158 (MIT),
  Marker 2 (code Apache, weights OpenRAIL), MinerU 4 (custom Apache-based
  licence), OpenDataLoader PDF (Apache, Java). Open "extract + highlight":
  LangExtract 1.7.2 + langextract-docling 1.6.1 (one maintainer). Scanned OMs:
  PaddleOCR-VL-1.8 and similar, which need a GPU.
- Not a fit: Unstract OSS (highlighting not in OSS), Paperless-ngx 3 AI
  (titles/tags only), Docspell (text without positions).
- Resend receives every address at the domain, and the webhook carries `to`,
  so one address per preset (or a +tag) costs nothing.

## Proposed shape (offered 2026-12-11, not approved)

1. Claude reads the whole OM; each field comes back as value + quoted text +
   page.
2. The app finds the quote on that page and draws the box. If the quote is not
   found, the field shows as unchecked and is not pre-filled (no silent
   numbers; the FLATS cautious rule).
3. The preset comes from the address forwarded to; plain deals@ -> pick on the
   review screen.
4. Review screen: page on the left with the box, field on the right,
   tick/fix. One Create button builds the deal with the preset and runs
   compute.
5. The "ready" email links straight to the review screen.

## Decided (Steph 2026-12-11)

(a) Claude reads the OM (API; PDF leaves the homelab; a few cents to ~$1 per
OM). Keep the reader swappable so a home reader can replace it later.
(b) Preset by the address forwarded to: one address per ProjectType
(acquisition@ / valueadd@ / conversion@ / newbuild@ style); plain deals@ ->
pick on the review screen.
(c) Go: build on the worktree.

## Built 2026-12-11 (what is left)

- Live without a key: address -> deal type, new review page, create-deals
  with checked numbers. ANTHROPIC_API_KEY set in VM 114 `.env` 12-11
  (backup .env.bak-* beside it); unset = the old email-text Ollama path.
- After the key: forward one real OM to valueadd@, open the review page, run
  the E2E with E2E_OM_EMAIL_ID, read the debug log for token cost per OM.
- 12-11 first real OM (Fran-Mar, Gresham, to acquisition@): webhook 500'd until
  INBOUND_EMAIL_ORG_ID was set in VM 114 .env (3 orgs now exist); reader glued a
  repeated quote onto values -> fixed 376f71c3b; re-read with
  scripts/om_reread_email.py: 18/18 fields boxed, ~22k in / 3k out tokens
  (~$0.15). E2E with E2E_OM_EMAIL_ID=72007e6c-... green. Older copy 4d26df96
  still holds the pre-fix reading.
- 12-12 Steph's review of the first OM -> six fixes, decided 12-12 (building on
  feature/om-intake): (1) scroll the whole PDF freely (stacked pages); (2) every
  page labelled "Page N of M" so the pages fields can be checked; (3) DEALS HOLD
  SEVERAL BROKERS: reader returns up to 3 brokers, review page ticks which go on
  the deal, new opportunity_brokers link table (listing / co-listing), deal page
  lists them; (4) never note that the forwarder is not the listing broker;
  (5)+(6) each yellow note gets page buttons (boxed where it can) and must be
  KEPT (copied into the deal's notes) or DISMISSED before Create.
  LIVE 12-12 (9c1259f81 + e3b081acb broker2/3 parse fix; migration 0157).
  Fran-Mar re-read: 21/21 boxed incl. Zack Ostrom as broker 2; E2E green.
- Not done: Create still lands in the builder wizard (which imports the
  rent roll / operating statement pages); it does not run compute itself.

**12-13:** 264 (Claude reads the rent roll and expense lines) built and LIVE in 942e713a6, with the import-step stall fix 44e67d097. The review page has a "Rent roll and expenses" section; ticked lines open in the import step without the local model. Fran-Mar copy 2 (4d26df96) re-read: 12 rent-roll lines (22 units) and 6 expense lines, all boxed on pages 4-5; expenses sum to the OM's $110,895.34. "Management Fees: Rent Concession" has no dollar figure and is left out. Two units print $0 rent (likely vacant or the manager's); they come in ticked, so untick if they should not count. Live E2E green with E2E_OM_EMAIL_ID=4d26df96.
