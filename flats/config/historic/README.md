# Historic resource lists (FOLLOWUPS 87)

Each CSV holds one city's or county's listed resources and the taxlot each is on.
`protection.yaml` says what that code does with a listing, quoting the stored lines
(`flats/tests/test_historic_lists.py` holds the quotes to them).
`flats/geom/historic_lists.py` puts the answer on the screen:

- **RED** (`historic_listed`): the code clearly makes demolition wait on a hearing
  that can refuse it, the listing is a building, and the address fixes the lot.
- **YELLOW** (`HISTORIC-LISTING-UNSETTLED`): any of those is in doubt.
- **Nothing** (`reading: none`, or a row in a list's `not_designated`): the code's
  protection does not reach it (a review that can only postpone, an inventory entry
  outside the adopted overlay). The row is kept and reported and raises nothing; a
  National Register building still binds by OAR 660-023-0200(8).
- A row that names no lot is written to `historic_lists.csv` in every bridge's output
  and counted in the test. It is never dropped.

Run `scripts/flats_match_historic.py <s1_lots.parquet> --write` to fill in taxlots.
Match methods, surest first: `taxlot` (the source names it), `point-in-lot`,
`address-exact`, `address-range` (the number falls in the lot's range, same side of the
street) go red on a protected list. `address-fuzzy` (the suffix or the direction
disagrees) and `address-ambiguous` (several lots; `;` between taxlots) only ever go
yellow.

`point-only` (a state list's point falls in the lot, the address does not agree) also
only ever goes yellow.

## Lists wired to the screen

Paths are under `flats/provenance/docs/or/`.

| List | Reading | What the code says |
|---|---|---|
| `gresham` | protected; 5 objects doubtful | Type III hearing, approve, deny or delay: `multnomah/gresham/5.0300.historic-cultural-landmarks.txt#L319-L326`. Owner objection keeps a resource off the list: `#L141-L143`. Only the owner at designation who objected may have it removed: `#L157-L162`. Objects: `#L368-L371`. |
| `west-linn` | protected | Permit only with approval, on value to the community: `clackamas/west-linn/25.willamette-historic.txt#L518-L526`. Owner consented in writing: `#L218`. The 25 addresses are on the city's page: `clackamas/west-linn/historic-landmarks.city-page.txt`. |
| `troutdale` | protected; 2 trees and 2 cemeteries doubtful | Type III before the Historic Landmarks Commission, on findings: `multnomah/troutdale/6.500.historic-landmarks.txt#L195-L204`. |
| `tualatin` | protected; the cemetery doubtful | Type II, granted only on lost significance or benefits outweighing value to the community: `clackamas/tualatin/68.historic-preservation.txt#L236`, `#L261-L267`. The list is TDC 68.040(4), each row with a tax lot; five lots the county no longer carries are placed by address (Wager House on two lots, yellow). |
| `tigard` | doubtful | Demolition in the overlay zone needs approval (`washington/tigard/tdc.18.755.historic-resources.txt#L81`), but nothing held shows each row of the Historic Sites map carries that zone. |
| `washington-county` | protected; Inventory-only records none; 10 records doubtful | The hearing may deny a demolition that precludes no reasonable development (`washington/_unincorporated/cdc.373.historic-cultural-resource-overlay.txt#L255-L258`). The owner exemption (`#L287-L291`) rests on ORS 197.772(3), which `oar.660-023-0200.txt#L125-L128` limits to the owner at designation. The list is the county's Goal 5 Historic/Cultural layer, which holds the whole inventory and the overlay district (`washington/_unincorporated/goal5-cultural-resources.layer-description.txt#L3`): Status Overlay records are protected; Status Inventory or None records are outside the adopted subset and raise nothing (`not_designated`); records the county's note doubts are yellow (`unsettled`, `cdc.373#L166-L171`). Held whole (`own_list`). |
| `oregon-city` | protected; 15 demolished doubtful | The Historic Review Board may approve or deny demolishing a landmark or anything in a conservation or historic district, at a public hearing: `clackamas/oregon-city/17.zoning.txt#L9278-L9279`, `#L9235-L9236`, `#L9239-L9240`. The list is the city's Historic Designations map layer, which 17.40.030 B's special zoning map names (`#L8920-L8921`) and the city's page sends owners to (`clackamas/oregon-city/historic-preservation.city-page.txt#L4-L5`): 334 McLoughlin, 193 Canemah, 96 landmarks outside the districts (the city's own page of them, `landmarks-outside-districts.city-page.txt`). Held whole (`own_list`). |
| `beaverton` | doubtful | Demolishing a designated landmark is Type 3 before the Planning Commission, on a weighing (`washington/beaverton/bdc.40.35.historic-review.txt#L134-L135`, `#L143-L144`). A landmark is what the Council designates (`bdc.90.definitions.txt#L1336-L1338`); the list is the city's 1984-86 inventory, and which entries were designated is not held. |
| `hillsboro` | protected; trees, a cemetery, two sites and an object doubtful | Demolishing a designated structure is a Type III Major CRA on findings of deterioration, economic necessity and value to the community: `washington/hillsboro/12.27/12.27.370.txt#L7`, `12.80/12.80.030.txt#L45-L51`. The list is the city's Cultural Resource Inventory layer (12.27.320.A), each point placed on the city's taxlot layer; a lot whose address disagrees is point-only (yellow). |
| `milwaukie` | doubtful | The Commission reviews demolishing a significant or contributing resource (`clackamas/milwaukie/19.400.overlays.txt#L2706`) but may only suspend the permit, then it issues (`#L2782-L2786`). |
| `canby` | protected | Demolishing a Historic Landmark needs the City Council's approval: `clackamas/canby/cmc.16.110.075.txt#L23`; every landmark carries the Historic "A" overlay (`cmc.16.110.040.txt#L7`). The six addresses are on the city's page (`clackamas/canby/historical-sites.city-page.txt`); the Mack House has no lot with its situs. Not the whole register (three 1984 designations are unnamed, `cmc.16.110.040.txt#L5`), so the state lists still answer for the rest of Canby. |

## The state's lists

`state/shpo-<date>/` is the State Historic Preservation Office's Historic Sites layer, and
`state/nps-<date>/` the National Park Service's National Register points, each with a
`SOURCE.json` saying where it came from, the date, what was kept and what was left out.
`scripts/flats_historic_state_build.py` builds them. `protection.yaml`'s `state` section
reads them by class:

| Class | What the layer says | Answer |
|---|---|---|
| `nr-individual` | listed itself, and a building | RED on a sure match |
| `nr-district-contributing` | in a listed district, contributing | RED on a sure match |
| `nr-object` | listed itself, not clearly a building | YELLOW |
| `nr-district-noncontributing` | in a listed district, not contributing | YELLOW |
| `determined-eligible` | found eligible, not listed | YELLOW |
| `surveyed-eligible`, `surveyed-undetermined` | an inventory entry only | YELLOW |

The red rests on OAR 660-023-0200(8): a National Register Resource gets a hearing that can
deny demolition, "regardless of whether the resources are designated", and that applies
directly until the city's code does (`oar.660-023-0200.txt#L113`, `#L119`).

Where a city's list is held it is the authority (Gresham, West Linn, Troutdale, Tigard, Hillsboro): a
surveyed entry adds nothing, and a National Register building the list does not carry is
YELLOW. Oregon City, Clackamas County's unincorporated land (its HL/HD zoning is the
register) and Washington County's are held whole the same way, but with
`keep_national_register`: a National Register building their register does not carry stays
RED by the state rule. Fairview reads `none` (FMC 18, `multnomah/fairview/18.historic-preservation.txt#L552`:
the board shall approve unless a postponement of at most 120 days would save it), so a
surveyed entry raises nothing there and the National Register still binds. Troutdale's own code reaches National Register resources (`6.500`), so there it
stays RED. Portland has its map, so nothing from the state lands there.

Left out when the file is built, and counted in `SOURCE.json`: an entry found not eligible,
one marked demolished or delisted, a district's single point, cities FLATS does not screen.

## What each local code does

No local list is held for these, so these readings move no lot: the state's lists answer
there, and the `why` travels on the YELLOW. They wait for whoever brings the local list in.
`protection.yaml` holds the cites and quotes.

| Place | Reading | Demolition |
|---|---|---|
| Sandy | protected | Type IV, City Council decides |
| Canby | protected | City Council approval; the city page is held as a local list but not claimed as the whole register |
| Wilsonville | protected | Prohibited unless its criteria are met |
| Estacada | doubtful | Committee review; may not prevent removal of an uneconomic building |
| Clackamas County | doubtful | Type II; "may issue". Held whole: its HL/HD zoning is the register, so a surveyed entry adds nothing |
| Gladstone | protected | GMC 2.48: the board may deny a landmark's demolition (`clackamas/gladstone/2.48.historic-preservation.txt#L120`); no list of landmarks is held, so surveyed entries stay yellow |
| Happy Valley | doubtful | Names Goal 5 inventories; no demolition rule stored |
| Beaverton | doubtful | Chapter 40 governs; its landmark sections are not stored |
| Sherwood | protected | Landmarks Advisory Board may deny a landmark's demolition (16.168.010(2)); the designated list is not published |
| Tualatin | doubtful | Definition only; the landmark chapter is not stored |

Thin, a passing mention only: Durham 7.9.4.1 and the flood chapter's definitions in
Cornelius. Lake Oswego is switched off.
