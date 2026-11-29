# 230. Monthly document reads: guaranteed-real quotes (Citations) at half price (Batches)

230. [Claude] [Steph: yes/no] [scan: NO (changes how a read is checked, not a rule)]
   Opened 2026-11-28 from Steph's question about four API features
   (Citations, Batch processing, Embeddings, Fallback credit).

   **What:** rebuild the two single-shot monthly reads (item 217 standing orders 2 and
   3b: the code-change check reader and `scripts/building_code_watch.py --read`) as
   direct Messages API calls instead of `credit_worker.py` headless Claude Code workers:
   - Each changed document goes in as a `document` block with `citations: {enabled: true}`.
     The quote the model gives is then guaranteed to come from the document (with a
     page number for PDFs), so "unchanged / changed / removed / cannot_tell" answers
     cannot carry an invented quote. `cited_text` is not billed as output.
   - Send them as one Message Batch (50% off, most finish within an hour, 24 h max).
     Citations is incompatible with structured outputs (`output_config.format`);
     parse the answer label from the text instead.
   - A batch request is one model turn; no tools run. It suits these reads only,
     not build jobs or the "do we have everything?" pass (those search the repo).
   - Side benefit: no tools at all means fetched web text cannot steer a worker
     into running anything. That retires the read-only worker profile for these two jobs.

   **Why it is small money:** the reads cost ~$3-10 a month, so the saving is a few
   dollars. The real gain is that the quotes are guaranteed real.

   **Declined/not applicable (11-28):** Embeddings (Anthropic sells none; Voyage is billed
   separately through MongoDB, so it can't use the credit, and FLATS has no need).
   Fallback credit (only saves cache cost when a refused request is retried on another
   model; zoning text isn't refused, and Claude Code handles it anyway).

   **Pending:** Steph yes/no. If yes, build before 2027-01-01, when both reads next run.
   Test: a fake document plus a canned batch result. The parser rejects any answer
   whose quote does not come from a citation block.
