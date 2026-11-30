**Johnson City completeness check (FOLLOWUPS 217, tier 2)**

The short answer to all three questions: there is almost nothing in Johnson City that could be checked, so nothing found here can make a GREEN wrong. The city is switched off. Its config has `eligible: false` (`flats/config/jurisdictions/or/clackamas/johnson-city.yaml#L3`) and `pipeline.yaml#L57` reads `or/clackamas/johnson-city: false # manufactured-home park, no fourplex land`. The only zone, MR1, deliberately holds no values (`johnson-city.yaml#L31` "NOTHING IS ENCODED HERE, and that is the finding"), and lots there screen UNKNOWN (`#L37`). The only document we hold is ORS 197A.420 (`flats/provenance/docs/or/clackamas/johnson-city/ors.197a.420.txt`, 343 lines). We hold no municipal code; the config notes say none is published (`#L16-L19`, `#L40-L42`).

**What I could not run.** I did not re-run `flats.encode.crossrefs` or `flats.encode.uncited`. Both rewrite `data/flats/crossrefs.csv` and `uncited.csv`, which already have uncommitted changes in this checkout, and the brief said not to edit anything. I read the existing CSVs and filtered them to Johnson City instead.

### A. Overlays, plan districts, special areas
- **The code names none, because we hold no code.** `grep -rl -i "johnson city" flats/provenance/docs/` returns nothing: no held document mentions the city by name. There is no chapter to search for "overlay", "district" and so on.
- **Open question, low risk: regional overlays we have not read.** Metro's regional growth rules (UGMFP Title 3 water quality/flood, Title 13 Nature in Neighborhoods) cover Metro cities whether or not the city publishes a code. We hold neither. They could only make a result stricter, and with the city off there is no GREEN for them to make wrong. This only matters if the city is ever switched on.

### B. Cross-references
- **The ledger's one open row is not a real reference.** `crossrefs.csv`: `or/clackamas/johnson-city,19,1,0,,,,ors.197a.420.txt,Title 19,` comes from `ors.197a.420.txt#L17` "Title 19". That line looks like the ORS page-header breadcrumb, not a pointer to a section. Question: should the ledger mark this row as a heading so it stops showing as open?
- **Within about 12 lines of the cited lines (#L77-L81, so L65–L93):**
  - "Except as provided in subsection (4)" (#L63, #L72) points to subsection (4) of the same statute, which we hold.
  - "ORS 195.065" (#L87) is not held. It only applies to unincorporated land without urban services, and Johnson City is incorporated, so it cannot change a number.
  - Nothing unfollowed could change a number for the building.
- **The cited line range still holds.** The stored file was fetched again on 2026-08-27 (meta.json), after the 2026-08-13 reading. #L78 "Except within Tillamook County, this section does not apply to:" and #L81 "Cities with a population of 1,000 or fewer…" both still sit inside the cited L77-L81.
- **Minor gap:** the default citation names "HB 2001 Sec 4(a)" (`johnson-city.yaml#L28`). HB 2001 is the 2019 act, and we do not hold it. The statute we do hold stands in for it.

### C. Defined words
- **No local definitions exist to check.** The only definitions in play are the statute's own: "Middle housing" (#L42-L57), "Townhouses" (#L60), "Cottage clusters" (#L39). The cottage-cluster line is the one `uncited.csv` row for Johnson City (bucket "unread", field max_units). That is harmless, since no value is encoded.
- **There is a second definition set at state level:** `oar.660-046-0020` in `_state.yaml#L111`. Nothing in Johnson City depends on it today.
- **Open question: the word the whole outcome depends on is "population", and no held document gives Johnson City's.**
  - The ORS text does not say how population is measured. OAR 660-046-0020 uses a "certified PSU estimated population" (`_state.yaml#L98-L99`).
  - We hold no PSU or census figure for Johnson City; the whole-corpus grep above returns nothing.
  - `_state.yaml#L105-L107` says Johnson City "remain[s] to be reviewed" against the inside-Metro, over-1,000 test.
  - Questions: should a PSU population estimate be stored as the source for the exemption? And should that review note be closed?
  - If the figure turned out to be over 1,000, the risk is missed lots, not false GREENs. The mandate in #L63 would apply, because the city is inside Metro.
- **Side note on the 7 lots.** `flats/rules/ledger.py#L351` records 7 Johnson City lots that arrive with no zone at all (also `test_unweighed_layers.py#L55`). So the declared zone MR1 may match no lot in the zoning layer. It doesn't matter while the city is off, but someone should check it before switching the city on.

**For you to check:**
1. Whether the "Title 19" crossref row should be filed as a heading.
2. Whether to store a population source and close the `_state.yaml#L105-L107` review note.

Nothing was edited or committed.

