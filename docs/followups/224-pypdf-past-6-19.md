# 224. pypdf held at 6.19 by the extraction hold -- 18 Dependabot alerts stay open until the corpus is re-extracted

224. [Claude] [scan: maybe -- only if re-extracted text differs]
   The 2026-11-28 security pass (item 217 tier 1) cleared every open alert it could. pypdf
   stopped at 6.19.0, and pyproject now caps it at `pypdf>=6.16.1,<6.20`.
   - **Why:** flats/provenance/pdf_hold.py#L44-L66 pins extraction to the rules the stored
     corpus was read under by rewriting three exact pypdf source lines. 6.20.1 removed the
     line in `recurse_to_target_op`, so the hold raises (#L84) and every PDF extraction fails.
     test_fetch and test_provenance_mend failed under 6.21.4.
   - **What stays open:** 18 pypdf alerts (GitHub count after the 11-28 push) (high/medium/low) with first fixes from 6.20.0 to
     6.21.4. Real exposure is small: pypdf reads only city/county code PDFs we fetch
     ourselves, and it runs in the FLATS provenance tools, not on user uploads.
   - **To lift the cap** (pdf_hold.py#L26-L29 says so):
     1. Re-extract the whole stored corpus under the newest pypdf, with the hold rewritten
        for its source.
     2. Diff the result against the stored text.
     3. If the text is unchanged, bump the lock. If it changed, the drift tools (`--repoint`)
        re-point citations before the bump.
   - **Also still open after the pass:** one PyJWT alert with no fixed version yet (watch
     for it). soupsieve went to 4.1.3, so its alerts should close; confirm on GitHub after
     the push.

**12-04 Copilot trial (1 premium request):** under pypdf 7.2.0 the hold's seven pinned lines still match, but other
extraction logic changed. Of 279 PDF documents compared, 150 read differently and 129 the same; 15 could not be
compared. The differences are mostly kerning mends ("Waiv er" -> "Waiver", "T able" -> "Table"), which make better text
but MOVE citations. The bump was not committed. Report: ../vicinitideals-worktrees/cp-pypdf-224.report.md (outside git).
**Coordinator call:** do this together with the 242 catch-up, since both re-text the corpus and move citations, so pay
the re-point once. Exposure is low (we only read our own fetched code PDFs).

**12-23:** alert 188 (HIGH, opened 12-22: a crafted PDF can use up memory) is fixed only in pypdf 7.2.0. The exposure is no longer
"only our own code PDFs": the finance side now reads offering PDFs that arrive by upload and email (app/services/om_pages.py, om_batch.py).
**Coordinator call:** make the 7.x move, with the re-point, in the January clean-up (item 300, about 2027-01-11), when no lane is editing
citations. Until then the finance session was asked to put a memory and time limit round its PDF reading. Alert 187 (Pillow, medium) has no fix yet.

**12-24 BUILT, waits for the January clean-up:** flats/pypdf7-224 at 55860ae30 (pypdf 7.4.2, our own copy of the old text reader, stored text
does not move, no scan). Steps: ../vicinitideals-worktrees/pypdf7-224.handoff.md. app/ does not use pypdf. 242 has nothing to fold in.
