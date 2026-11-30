I answered all three questions for Durham. I edited nothing and made no rulings. I ran both ledgers. In the uncited ledger, nothing for Durham is a standard on the one-lot SDR pod that is missing from the config. In the crossrefs ledger, none of the six Durham rows changes a number for the building (ORS 92, 11.3, ORS 443, 47 CFR, NFIP 60.6, and "7.92", which looks like a typo for 7.9.2, the solar section).

Paths below are short for `flats/provenance/docs/or/washington/durham/` and `flats/config/jurisdictions/or/washington/durham.yaml`.

## Findings that could make a GREEN wrong, most serious first

1. **The NRO overlay sits on SDR land, but our zoning data cannot show it.** The code says the NRO district "allocates land that may be included in a planned residential development within a single dwelling residential district … streamside vegetated corridors along waterways" (`ddc.2.zoning-districts.txt#L265-L269`). Inside it, uses are allowed "but only as part of a Planned Residential Development" (L271-L272), and that takes 3 acres.
   - The config refuses NRO (`durham.yaml#L654-L665`), but it also says Metro's layer "carries SDR, MDR, IP, OP and NR and none of the three overlays" (`durham.yaml#L10`, `#L608`).
   - So a lot zoned SDR with NRO on it is screened as plain SDR. The countywide stream and habitat flags (`flats/rules/resource_overlays.py#L152-L163`, `#L296`) may catch it, but only as a permit, not a refusal. Where Durham's NRO line runs outside those proxy maps, nothing catches it.
   - **Open questions:** where is Durham's adopted zoning map? 2.2 says it is "appended to this Code" (`ddc.2#L13-L14`), and we don't hold it. And when NRO covers only part of a lot, does that remove just that ground or the whole lot?

2. **Chapter 7.2 (Flood Management Area) has no Durham-specific handling.** It does reach SDR: floodway "no encroachments, including fill, new construction … unless a registered professional civil engineer certifies" (`7/7.2.txt#L147`), and residential floors must be "elevated a minimum of one foot above the base flood elevation" (L103).
   - The statewide `fema_sfha` flag covers "the FEMA 100-year flood area outside the floodway" (`resource_overlays.py#L296-L297`), with a generic citation rather than Durham 7.2.
   - **Open question:** is the floodway itself refused or carved out for Durham lots? I did not trace that.

3. **The flag-lot rule in 3.1.3 is not in the config.** It reads: "Detached residential structures on flag lots shall be set back at least 10 feet from all property lines" (`3/3.1.txt#L14`). The config never mentions flag lots.
   - 12.2.35 defines "Structure" as "a walled and roofed building" (`ddc.12.definitions.txt#L155`), so the pod is arguably a "detached residential structure", whatever we say about its attached units.
   - Risk is low: 10 feet is no more than the side or rear numbers already held. It only matters if the screen treats a flag lot's line facing the street as something with less than 10 feet.
   - **Open question:** how does the screen assign the front line on a flag lot? I can't tell from the text.

4. **Chapters 1, 6 and 11 are not stored** (`durham.yaml#L25-L27`: "nothing in them places a building"). That is unverified because we don't hold them. Chapter 1 could contain a conflicts or "more restrictive governs" rule, or the adoption of the zoning map. **Open question:** fetch Chapter 1 and grep it for "conflict", "restrictive" and "map".

## A. Overlays and special districts

Every one the code names, from a grep of chapter titles plus overlay, district, hazard, resource, flood and CWS terms:

| Item | Status |
|---|---|
| MDDO (2.10) | Refused, `durham.yaml#L586-L598`. Applies only to MDR land (`ddc.2#L133`). No risk. |
| BPO (2.13) | Refused, `#L632-L642`. Sits on OP/IP only. No risk. |
| NR (2.14) | Refused, `#L643-L653`. |
| NRO (2.15) | Refused, but not mapped. Finding 1. |
| Flood Management Area (7.2) | Left out on purpose (`#L371-L373`), covered by the generic FEMA flag. Finding 2. |
| CWS vegetated corridor (`ddc.4#L92-L94`, `ddc.10#L96`) | Covered by the countywide `washington_cws_corridor` flag (`resource_overlays.py#L152-L156`). Handled. |
| Planned Residential Development (2.6, 3.2) | A route to approval, not an overlay. 3.2's smaller lots and 15-foot front setback only loosen standards. No risk. |
| Transferable density (7.8), solar "conservation landmark" (7.9.4.1) | Don't place the pod. No risk. |

The grep found no plan district, subarea, combining zone, historic overlay, steep-slope overlay or airport overlay in the stored text.

## B. Cross-references within about 12 lines of cited lines

| Reference | Target | Held? | Could it change a number? |
|---|---|---|---|
| 3.1.7 vision clearance "as provided for by City ordinance" (`3.1.txt#L26`) | Municipal Code 132.01 | Read, not stored (`durham.yaml#L334-L343`) | Already handled as a doubt. |
| 3.7.4.5 "landscaping and screening required … in the underlying zoning district" (`3.7.txt#L66`) | Ch. 3 landscaping rules | Held | No. The grep finds parking landscaping only for OP, IP, BPO and cottage clusters (`ddc.3#L233,L278,L293`; `ddc.7#L821-L825`), none for SDR. Closed. |
| 3.1.6.2 and 2.17.2 "Oregon Residential Specialty Code" | ORSC | No | No. Accessory structures only. |
| 3.7.1 access "to public right of way … by recorded property interest" (`3.7.txt#L3`) | none | n/a | No number. A lot on a private street needs a recorded easement, which matters for the private-street reading at `#L123-L141`. |
| 3.9.5 private streets to City Engineer standards | Engineering standards | No | Only for new streets above 6 units (`#L358-L360`). Low. |
| 8.9.2.8 → 3.7.3 dedication | 3.7.3 | Held | Left out on purpose (`#L348-L351`). |
| 4.2.15 CWS "development" / service provider letter | CWS Design and Construction Standards | No | Covered by the CWS flag. |
| 3.1.1 → 7.12 / Ch. 8; 7.12.8 "all other … same as for the SDR zone" | Held | Held | Already read. |
| 2.2 "Zoning Map appended to this Code" | Zoning map | No | Yes, through Finding 1. |

## C. Defined words

I grepped all stored chapters for `“term` and "for the purposes of". The only definitions outside Chapter 12 are:
- 3.3.4.1–8 (MDDO only)
- the Chapter 5 tree terms
- 8.9.2.2 ("an Accessory Dwelling Unit is not a dwelling unit"; doesn't affect our values)
- 8.1.1 "All terms used in this Chapter are as defined by ORS Chapter 92" (`ddc.8#L9`)
- 8.9.2.10.1 middle housing "as defined in ORS 197.758" (`ddc.8#L284`, deed-restriction clause only)

On ORS 92: the crossrefs ledger already shows it as not held. It would give a second definition of "lot" for Chapter 8 (the middle housing land division path) alongside 12.2.18, "a generic term for any unit of land" (`ddc.12#L77`). Not likely to make a GREEN wrong.

**Defined and used by our values:**
- Quadplex 12.2.29 (L116), Middle Housing 12.2.22 (L93), Townhouse 12.2.39 (L176): all cited.
- Structure 12.2.35 (L155): not cited, but it bears on 3.1.3's "corner of a residential structure" and the flag-lot rule (Finding 3).
- Townhouse Project 12.2.40 (L180): used by the 7.12.9 corner-access variant. The citation is missing but the reading is consistent.
- "Development" 12.2.7 (L32) is a flood-only definition, and the CWS "development" in 4.2.15 is a different one. Neither drives a number.

**Not defined anywhere stored** (grep for a quoted definition returned nothing): corner lot (used 4 times), through lot (0), flag lot, lot width (2, OP only), lot depth, front lot line, yard, setback, street, frontage, alley, driveway, "vehicle access way" (8), "multi-unit residential development", story (flood accessory structures only), lot coverage, floor area (only FAR, 12.2.14), and **"average grade"** (3 uses, including the SDR height rule at `ddc.3#L21`). All fall to 12.1's ordinary meaning (`ddc.12#L4-L7`), as the config says at `#L99-L104` and `#L263-L266`.
- **Open question:** "average grade" decides the 35-foot height on a sloping lot, and the code gives no method for measuring it.

## Not done / for you to check
- I did not trace whether the screen refuses the floodway or a CWS corridor's core for Durham lots, or how it assigns lot lines on a flag lot (Findings 2 and 3).
- I did not fetch Chapters 1, 6 and 11 or the zoning map, since they aren't held.
- I did not check whether ORS 197.758 or ORS 92 are held under `flats/provenance/docs/or/*.txt`, beyond what the ledger shows.

