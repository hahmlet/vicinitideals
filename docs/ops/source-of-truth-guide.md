# Building a source of truth: lessons from the FLATS zoning corpus

For an agent starting a new corpus in another field. This is what we learned building FLATS's zoning
library: about 900 stored documents across 30 places, with every encoded number traced back to the line
it came from. It covers what to build, in what order, and the mistakes that cost us weeks to undo.

The goal, in Steph's words: **accuracy in the numbers, traceability to the reasoning, and coverage of
every rule.** Results come later. A corpus that gives a confident wrong answer is worse than one that
says "not read yet".

---

## 1. Principles (non-negotiable)

1. **Every fact cites stored text.** A value with no `path#Lnn` pointer into a stored document does not
   exist. "I remember the code says 20 ft" is not a source. We found five invented numbers months after
   they were written. Each looked plausible, and each was wrong.
2. **Store as printed; derive in code.** Keep the figure exactly as the source prints it (`0.5:1`,
   `"2½ stories"`, `"one-half the lot width"`). Conversions (ratio to percent, stories to feet) happen in
   a loader that is tested. Never pre-compute in the data file: the original wording is the evidence.
3. **Unread means conservative.** Every field has a cautious default for when nothing has been read. A
   field nobody has read must never produce the generous answer. Only an explicit, cited
   exemption may relax a rule, and a wrong exemption was our single biggest source of false
   "pass" answers.
4. **Cut at intake.** Split each document into readable per-section files the day it is stored, before
   anything cites it. We stored 240 documents whole, cited them for weeks, then had to move every
   citation when we cut them later. That cost three lanes of work.
5. **Human judgement goes in a register the same day.** Every call a person makes about an ambiguous
   rule gets a dated entry, scoped to where it applies, with who made it. Agents read the register
   before reasoning, and never re-ask a question it already answers.
6. **The text you hold is a dated copy.** Record where it came from, when, which tool extracted it, and a
   hash of the extracted text. Sources change silently.

---

## 2. Layout

```
corpus/
  docs/<scope>/<doc-id>.txt              proof copy: the whole extracted text, never edited by hand
  docs/<scope>/<doc-id>.txt.meta.json    url, fetched_at, extractor+version, sha256 of extracted text,
                                         source bytes hash, licence/terms note
  docs/<scope>/<doc-id>.txt.pages.json   page map: line ranges -> printed page numbers (PDFs)
  docs/<scope>/<section>/<section>.txt   readable section files, cut from the proof copy
  docs/<scope>/sections.json             index: section id -> file, proof-copy line span, heading text
config/
  sections.yaml                          per-source cutting rules: heading regex, front matter,
                                         lead-in, back matter/menus, page furniture, "keep whole" list
  <scope>.yaml                           the encoded facts: value + citation + note (one place per file)
  rulings.yaml                           the judgement register (schema in section 6)
ledgers/                                 generated reports, never hand-edited (section 8)
carry/                                   dated files that move citation-keyed answers held elsewhere
                                         (databases) when citations move
```

- **A scope is the unit that owns rules** (a city, an agency, a product line). One folder each, plus one
  shared folder for the layer above them all (our "state" layer).
- **Section files are the citation target**, not the proof copy. They must read cleanly on their own:
  tables kept as tables, superscripts and footnote markers kept, and footnotes kept next to what they
  govern. A section file a human can't read is a section file an AI will misread.
- **The proof copy is the ground truth.** Every section line must map back to proof-copy lines; a
  "section proof" check verifies this. Lines that belong to no section (covers, menus, tables of
  contents, page headers) are named explicitly in the cutting rules, never just dropped.

---

## 3. Intake, in order

1. **Fetch politely.** Pace requests (we use a 60 s gap for rate-limited hosts) and retry after the
   host's `Retry-After`. Record refusals in a list and re-check that list later. **Never get around a
   bot check or CAPTCHA.** If a source is blocked, ask a human to download it into a drop folder.
2. **Extract with a pinned tool version.** Record the extractor and version in the meta file. Upgrading
   the PDF library changed 150 of 279 documents (spacing fixes like "Waiv er" to "Waiver"). Before an
   upgrade, re-extract the whole corpus, diff it against what you hold, and move citations if needed.
3. **Repair known extraction faults at intake, with a test each:** letter-spaced headings
   ("S E C T I O N"), words split across lines with a hyphen ("four-" / "inch"), page headers and footers
   pasted into the text ("Last Amended 9/9/2024", "1001-3"), and a page footer glued into a footnote.
   Each fault you leave in quietly breaks a later footnote match or citation.
4. **Image-only scans:** check for a text layer first; one 339-page "scan" already had one. OCR text is
   lower trust: cite the page image and say so.
5. **Cut into sections** with that source's heading pattern (one regex per source; publishers differ).
   - Name the cover and contents list under `front`, so the cutter refuses to silently drop real text
     that sits above the first heading.
   - Name a slice that opens mid-section under `lead`.
   - Name web-page menus under `back`.
   - A document with no headings the pattern can read stays whole. Put it on a "known whole" list with
     the reason, never quietly.
6. **Guard test: nothing skips the cut.** Every stored document is either in its index or on the
   known-whole list. Without this test, 240 documents slipped through.

---

## 4. Citations

- **Format:** `section-file.txt#L23` or `#L23-L28`, quoting the words in the note: `"... at least 25 feet"
  (19.703.3.txt#L15)`. A check confirms the quoted words appear on the cited lines.
- **Never use a bare continuation** (`(#L1050)` after an earlier citation in the same note). When the
  first citation moves, the bare one silently points at a different file. This trap broke citations
  several times.
- **One citation, one section.** A quote that spans two sections stays on the proof copy and is listed as
  such. Tables are the exception: a table row and the note that qualifies it are cited together or not
  at all.
- **Citations are moved by a tool, never renumbered by hand.** Our `recut` tool records which proof-copy
  lines each section line came from (step 1), re-cuts (step 2), and moves each citation only if the new
  quote holds the same words (step 3). It refuses otherwise, and a person looks at each refusal.
  Anything keyed on a quote (sign-offs, page checks, review answers) is reissued, or written to a carry
  file for the database.
- **Page and position for PDFs:** store the printed page and its box, so a human can open the PDF to the
  exact spot.

---

## 5. Reading rules: where the errors actually came from

1. **Follow every cross-reference.** "See Section X", "subject to", "as provided in", "except as": a rule
   whose target hasn't been read is itself unread. Keep a generated ledger of pointers whose targets
   aren't held or read, and work it down. Each round of following found rules that changed answers.
2. **Find every definition, including the hidden ones.** Definitions live in the main glossary, in
   chapter glossaries, and in "for the purposes of this section" sentences. We found 687 hidden terms
   and seven different meanings of one phrase ("net acres") in one region. Bind each word to the
   definition that actually governs it.
3. **Footnotes govern a notes block, so find the row.** Check that the marker sits on the cell, row,
   column or title you encoded, and that every cell it governs carries it. A note in a table title
   applies to every cell; a column note applies to that column. Watch for notes printed on the heading
   line ("Notes: [1] ...") and notes that run on into the next lettered paragraph. Our footnote reader
   missed both.
4. **Claims that the source says nothing need a whole-document search.** "The code is silent on X" is an
   extraordinary claim: show the search. Also, "zero required" is not the same as "unregulated".
5. **The stated number governs.** If the source gives both a number and a description ("2½ stories (25
   ft)"), the stated number wins over your own conversion.
6. **Know every way a value can be written.** The same requirement shows up as a number, a fraction in
   words ("one-half"), "the full width", a formula, or silence scoped to named cases. Teach the checker
   each form narrowly, with a test; never loosen it broadly.
7. **Prohibitions hide.** A flat "X is prohibited in subdistrict A" sentence outside a table is easy to
   miss. Search for prohibition words per scope, not just tables.
8. **Read twice, both ways.** A second independent reading of a sample measures your error rate. Check
   in both directions: rules missed, and rules applied where they don't belong.
9. **Effective dates.** Hold the text in force today. When an amended version is published but not yet
   in force, keep the old text and put a dated "HOLD -- do not refresh before <date>" note on its source
   line, plus a queue item to switch over on that date.

---

## 6. The judgement register

One entry per decision:

```yaml
- id: 2026-12-07-hollywood-single-dwelling        # date + short slug, unique
  kind: steph | coordinator | worker               # WHO decided -- never blur these
  date: 2026-12-07
  scope: or/multnomah/portland                     # where it applies; narrower is better
  question: "..."                                  # plain English, as asked
  ruling: "..."                                    # plain English, as answered
  effect: "toward pass / toward fail / flag only"
  source: "question tool, 12-07"                   # or the text the analogy rests on
  encoded_in: [config file#line, test name]
  superseded_by: null
```

- **Agents may make "coordinator calls" only when an existing human ruling clearly extends by analogy.**
  Label them as such, never as the human's ruling.
- **Ask the human only what the text and the register can't settle.** Before asking about an undefined
  term, check the definitions chapter and show what it does and doesn't say. Our owner pushed back on a
  question asked without that check.
- **Ask in batches, highest impact first, once.** Asking the same question repeatedly erodes trust fast.
- **Conservative while waiting.** Build the cautious side until a ruling lands, never the generous side.

---

## 7. Keeping it current

- **Check for drift by extracted-text hash, not file bytes.** A re-saved PDF has new bytes but the same
  text. A monthly check re-fetches every source, paced. Only documents whose cited lines changed get
  read: unchanged, changed (new number), removed, or can't tell, each with a verbatim quote.
- **Refresh and re-point in one step**, then re-cut and carry citations (section 4).
- **Publishers move.** One city's whole code moved to a new host and left only a stub page. Update the
  source URLs, re-fetch, and diff.

---

## 8. Ledgers and guard tests: make gaps visible

Generated reports, regenerated after every change and committed:

| Ledger | What it lists |
|---|---|
| uncited | measured lines in the source that no value quotes |
| cross-refs / routing | pointers whose targets aren't held, read, or ruled |
| refusals | passages read and deliberately not encoded, each with its reason |
| footnote states | every note: unread / dismissed (with reason) / encoded / unmeasured |
| gaps | per scope, the fields still unread |

- **Count tests pin each ledger's totals.** Any change to a total must come with a dated comment naming
  the work that moved it. Silent drift was how gaps hid.
- **Never hand-edit a generated file.** Regenerate it. On Windows, check whether a diff is only line
  endings (CRLF) and revert it if so.
- **A gate that runs nothing is worse than no gate.** We found six CI gates that collected zero tests.
  Read the CI output.

---

## 9. Access for humans and AI

- **Readable section files are the interface.** Plain text, one section per file, folder per chapter,
  the original numbering intact. An AI can read one section with its citations without loading a whole
  document.
- **Indexes give stable ids:** `sections.json` per scope, plus the config files keyed by scope / field
  / zone. Every answer the system gives carries its reasons as plain sentences, each with citation(s)
  and any ruling id.
- **A lookup tool before reading.** Our agents call a "find the item, then get its report" tool first.
  The report shows the answer, its reasons and the rulings for that scope, and it outranks the agent's
  own reading of the text.
- **Agent instructions say where things are.** One short file per kind of worker (encoder, reader,
  section cutter, source scout, runner) stating its scope, its checks, what it must never do, and the
  hand-off format.

---

## 10. Process rules for agents

- **Verify first.** Before building anything, check whether it already exists. Over and over, briefs
  named work an earlier lane had already finished.
- **One commit per source or scope**, each passing the same before/after checks: section proof 0
  problems; 0 non-citation values changed; footnote states and value links identical; moved citations
  quote the same words.
- **Write a hand-off file** for every lane: what changed (with citations), what moves and in which
  direction, what's left, and questions in plain English.
- **List judgement calls separately from mechanical work.** Cutters cut; a separate reviewer rules on
  notes and tables.
- **Use measured geometry only.** Hand-drawn boundaries are marked as drawn and quarantined from
  anything that claims precision.

---

## 11. Pitfalls we hit (check each before you start)

- Storing documents whole "for now". (Cut at intake.)
- Bare continuation citations that silently re-target when the first citation moves.
- Page headers and footers inside footnote text, which changes the text a note's ruling is matched on,
  so the ruling falls off.
- Words hyphenated across a line break, rejoined by the cutter, which changes the note's text and
  breaks its match.
- A note-to-value link that only works inside one file, so cutting the chapter breaks it.
- Pre-converted numbers in data files. (Store as printed.)
- An exemption flag applied wider than its source allows. One state relief reached small cities and
  commercial zones it doesn't cover.
- "Silent" claims made without a whole-document search.
- Unfollowed cross-references treated as read.
- One definition assumed for a word that has several.
- An extractor library upgrade without re-extracting and diffing the whole corpus.
- Rate-limited fetches recorded as "unchanged". (Record refusals; re-check them.)
- Re-asking a question the register already answers.
- A human's ruling and an agent's analogy mixed up in the register.
- Counts and ledgers drifting without a dated reason.
- Parallel test runs crashing the shared machine. (Cap workers.)
