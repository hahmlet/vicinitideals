# 267. OMs at volume: self-checking read, pick one model, broker email for gaps

**Status:** offered 12-13; waiting on Steph's go-ahead and four choices (below).

**Steph's goal (12-13):** send OMs at a high rate; about 30 seconds of human
thought per OM; a fully built deal in Viciniti Deals when the OM has the numbers;
when it does not, a ready-to-paste email asking the broker for what is missing.

**Builds on:** 258 (OM email intake, live) and 264 (Claude reads each rent-roll and
expense line with its page, live 942e713a6). Reader: `app/services/om_reader.py`;
review page: `app/templates/email_deal_review.html`; create path:
`app/api/routers/email_ingest.py` create-deals, then the wizard import
(`proforma_from_staged` / `proforma_confirm` in `app/api/routers/ui_model_outputs.py`).

**Proposed slices:**
1. **Arithmetic ties.** After the read, check the OM against itself: expense lines
   sum to total expenses; income less vacancy less expenses equals NOI; NOI / price
   equals the cap rate; rent-roll units sum to the unit count; rent roll x 12 is
   close to gross rent. Each tie shown as a green tick or a named miss.
2. **Second look.** For each miss, one more Claude call with only the pages
   involved and the failing sum; it corrects a misread or confirms the OM itself
   disagrees (like Fran-Mar's taxes, $29,494 vs $30,398).
3. **Every model the OM prints.** Read each column (T12 actuals, annualized current,
   pro forma / stabilized) as its own candidate; Claude recommends one with a
   one-line reason; Steph picks one.
4. **One-screen review.** "All checks tie" means one click to create; only misses
   and missing numbers are shown for review.
5. **Missing numbers.** List what the model needs and the OM lacks (taxes,
   insurance, rent roll, year built...); a short email body to copy to the broker.
6. **Accuracy ledger.** Each OM records ties passed first time, fixed by the second
   look, and left to Steph; read it after the next 20-30 OMs.

**Choices pending (asked 12-13):** go-ahead; when the OM disagrees with itself
(cautious figure + flag, or stop); the models not picked (save as alternates or
drop); missing numbers (fill with a labelled estimate, or leave blank until the
broker answers).

Evidence so far: one real OM (Fran-Mar, 22 units) -- 20/20 fields boxed, 12 rent-roll
lines, 6 expenses summing to the OM's total to the cent; one real internal
disagreement (taxes). One OM is not a measurement.
