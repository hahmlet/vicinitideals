I found four gaps that could make a Tigard GREEN wrong. All four are on residential land, and none of the three existing ledgers catches them fully. Below that are three "can't tell" items and a short list of things that cannot make a GREEN wrong. I edited nothing and made no rulings.

`definitions` (Tigard row: `corner_lot own, 6 uses`), `glossary` (`228 entries, read_whole=1`) and `words` ran to completion. The `crossrefs` and `uncited` rerun was still running in the background with no output when I stopped. So for those two I read the `data/flats/crossrefs.csv` and `uncited.csv` already on disk, which `git status` shows as modified and may be stale.

## Could make a GREEN wrong (ranked)

1. **Tigard has its own flag-lot rules, and nothing screens a lot for being one.** `flats/config/flag_lot.yaml` lists only Portland and unincorporated Multnomah, and `tigard.yaml` has no flag-lot field.
   - **Missed by every ledger:** for a flag lot, "The lot area of a flag lot must be provided entirely within the building site area exclusive of any access" (`tdc.18.40.measurements.txt#L212-L213`). That is a second definition of lot area. A flag lot's pole would wrongly count toward the 1,500 sq ft per rowhouse (`tigard.yaml#L650-L662`).
   - **Already listed in uncited as unread, still open:** a flag lot's width and depth are measured on the flag (18.40.080.B), and its side setback is at least 10 ft, not 5 (`18.40/18.40.080.txt#L21`, `18.805/18.805.030.txt#L201,L205`).
   - Question: should Tigard get a `flag_lot.yaml` entry? Its definition is at `18.30/18.30.020.txt#L489-L491` ("25 feet or less of frontage… the flag… the pole"). Does 18.40.080 reach an existing lot, given that 18.805 reaches only new or reconfigured lots?

2. **The required porch is not in the pod's footprint.** Each rowhouse needs "a porch that is a minimum of 48 square feet in area with no horizontal dimension less than six feet" (`18.280/18.280.040.txt` §I).
   - Only an unroofed porch may go into the front setback, and only "a maximum of 3 feet" (`18.210/18.210.030.txt` B.5). For a covered porch, "covered porches and entrances, are included in the measurement" (`tdc.18.40.measurements.txt#L97`, 18.40.030.E).
   - The config sets the porch aside as a design item (`tigard.yaml#L547-L554`). Neither pod file mentions a porch.
   - Net effect: a lot needs 3 to 6 ft more depth than the screen checks, unless the 18.280.040.I balcony substitute is used.
   - Question: is the porch part of the building's placement, or a design detail?

3. **River Terrace on-street parking (18.640.100) is not encoded and not named in the config's River Terrace note** (`tigard.yaml#L567-L576`). River Terrace covers RES-B to RES-D land and has no drawn area.
   - The applicability text says the rule reaches "all small form residential and rowhouse development in River Terrace with individual off-street parking and vehicle access on a local street…".
   - But the quantity rule (B) says only "All small form residential development…". Each space must be 20 ft long on the lot's own frontage, clear of driveways (`tdc.18.640.river-terrace.txt#L961-L990`). Uncited lists two of these lines but not B.
   - Questions: do rowhouses owe on-street spaces? Does a shared rear court count as "individual off-street parking"? If yes, frontage could fail.

4. **18.510 Sensitive Lands, and the rest of Part 18.500, is not held.** The only mention of 18.510 is "For additional definitions, see … Chapter 18.510, Sensitive Lands" (`tdc.18.30.definitions.txt#L789`), and the Triangle table names it as a required review (`tdc.18.660.triangle.txt#L289`).
   - No held text names Part 18.500's title or any other 18.5xx chapter. I grepped every Tigard file for `18\.5\d\d`: the only hits are 18.510, twice.
   - Parks says "Sites with overlay zones, plan districts, inventoried hazards, or sensitive lands are subject to additional regulations" (`tdc.18.140.parks.txt#L57`).
   - The generic screens partly cover this: FEMA, Metro Title 3 and 13, the wetland layers, and the 15% slope cut, which is stricter than Tigard's 25% (`slope.yaml#L38`).
   - Tigard's "drainage ways" (`tdc.18.30.definitions.txt#L973`) and Clean Water Services vegetated corridors are not held. Can't tell whether 18.510 is stricter.
   - For the coordinator: fetch the eCode360 table of contents for Part 18.500.

## Can't tell

5. **Backing into the street.** "The design of the service drive or drives must not require or facilitate the backward movement… of a vehicle within a street, other than an alley. Small form residential development is exempt" (`18.920/18.920.030.txt` H.3, about L73-L76). Rowhouses are not exempt. This is not cited and not in uncited, which only sees numbers. A pod with a rear turning court probably passes. Question: does every pod layout turn cars on site?

6. **Accessible parking points to rules we don't hold.** "…as specified by the state building code and federal standards… in compliance with ORS 447" (`18.410/18.410.030.txt` J, near cited L160-L171). Probably moot for four private stalls.

7. **"Story" points to the Oregon Residential Specialty Code** (`18.30/18.30.020.txt#L767-L768`), and only `orsc.2021.significant-changes.txt` is held. This matters only for the story counts in TMU and Washington Square; the pod is 2 stories against limits of 4 to 6.

## Ledger defects and second definitions (no GREEN risk found)

- **`words` reports "lot width" as silent**, but 18.30 defines it at `18.30/18.30.020.txt#L542-L545`. 18.40.060.A and 18.40.080.B add measurement rules.
- **`words` gives "building height" the tree-trunk (DBH) definition**: "The average diameter of the trunk of a tree…" (`#L896`, under "Diameter at Breast Height (DBH)"). The real definition is `#L112-L114`, "The exterior vertical measurement of a building. See Section 18.40.040."
- **Second definition of "street":** "as used in this chapter, the term 'streets' shall mean 'public streets'" (`tdc.18.910.improvement-standards.txt#L41`), against 18.30's "public or private". The config ranks a private street as local (54 ft), and private-street design is left to the City Engineer (`18.910.030.T`, L647-L653). Conservative.
- **Triangle redefines "parking structure":** "For purposes of this chapter, a parking structure includes an individual garage associated with a residential use" (`tdc.18.660.triangle.txt#L715`). This relaxes the 35 ft rule; the config holds the stricter 35.
- **"Grade" is never defined.** Height is measured from "lowest grade" by "the method that yields the greater height" (`tdc.18.40.measurements.txt#L120-L136`). The pod is 20 ft against limits of 35 or more.
- **A Downtown table note points at the wrong subsection.** Table 18.650.3 note [1] says "See Subsection 18.650.080.D", which is about street corners. The height and density bonus is at L1013-L1041. It is a relaxation, so no GREEN risk.

## Already handled (checked, not re-listed)

- Bridgeport, Washington Square and its Apartment Subdistrict are drawn (`tigard.yaml#L2210-L2268`).
- Downtown subareas and the station-area overlay take the strictest value (`#L1816-L1928`).
- The Triangle's four-story map holds 4 (`#L1996`).
- The Historic Resource Overlay is read as doubtful (`historic/protection.yaml#L100-L115`).
- The River Terrace Boulevard standards are a stated doubt (`#L567`).
- Lot coverage includes impervious surface (`#L713-L716`).
- Crossrefs still open, already shown: 18.810, 18.820 and 18.830 marked "later".

## Stale config comments (no GREEN risk)

- `tigard.yaml#L556` says vision clearance is NOT ENCODED, but it is, in `clear_vision` at L2270.
- `#L563` says the 18.920 driveway spacing is NOT ENCODED, but it is, in `driveway_spacing.yaml#L59-L90`.
- `#L401` says "nothing measures street class", but `street_class_tigard` now exists. `front_lot_line_through` could be revisited.

## Not done

- I didn't wait for the `crossrefs` and `uncited` rerun.
- Part B was done by hand with grep around the main cited residential passages (18.280.040, 18.805.030, 18.410.030, 18.210.030, 18.40, 18.920.030, 18.650.070), not every cited line. My scan script needed approval and couldn't run.

