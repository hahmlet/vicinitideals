# 555. Do our windows meet each place's rule, wall by wall

**Tags:** [Claude] [Steph: does a window miss turn a lot YELLOW] [scan: NO -- assign step]

**Status:** MERGING into rel36 12-27 (flats/glazing-187): a flag on each street wall that misses, no colour (switch off); side-door GREENs that miss are held YELLOW. Factory reports Steph's yes to: one 60x60 upstairs front window in every home, a third upstairs window in the side-door wall, five windows in the far end wall on corner lots only and only where nothing else works. With all three 5,639 of 5,956 judged GREENs pass; miss: Gresham 209 (set aside), Hillsboro 47, Washington County 25, Clackamas County 15, Beaverton 13, Portland 8. Waits: Steph's yes to me and the factory saying it is built, then one line, `approved:` in flats/config/window_rules.yaml. Also open: does a miss turn a lot YELLOW.

Steph 12-27: "you govern what lots we comply with. Discuss with it [the Factory agent] simple tweaks that would unlock lots."
Factory's figures by face: C:/Users/Steph/Repos/Factory-Sim/docs/results/glazing-by-face-2026-12-27.md. Rules already read 11-12: ../vicinitideals-worktrees/glazing-pdx.findings.md, glazing-rest.findings.md.
First look (upper limits, not lot by lot): Portland and the state model cities ask 15 percent of each wall facing a street, door counted: front 16.5 percent passes, blank end fails on corners (Portland 2,206 GREEN corners of 4,306). Washington County: side street 5 percent (472 corners). Gresham: 17 percent street and 5 percent every other wall, all 209 GREENs miss.
Tweaks put to Factory: windows in the last home's end wall; the side-door building on corners with its entrance end to the side street; its downstairs 36x60 made 60x60 (15.2 percent is too thin); in Gresham also one front and the back window made 60x60.
Standing rule meanwhile: 2026-10-14, design details not checked do not block GREEN because the building can be adapted.

**Portland measures by window opening (Steph found it 12-27):** https://www.portland.gov/ppd/zoning-land-use/windows-street-facing-facades counts window openings at full size and the whole front door, and the wall area includes the foundation above grade (not roof, fascia or behind the eave); every street-facing facade on a corner. The code text alone was silent and our 11-12 reading never searched the city's guide pages: search guides as well as code from now on. Other places' guides being searched.

**Read 12-27 (Window-Rule):** whole window counts in Milwaukie and Hillsboro (said) and Portland (implied); glass only in Gresham, Forest Grove, Troutdale, the state model code; silent in Washington County (5 percent on a side street), Clackamas County, Beaverton. The state's December 2025 code (10 percent on a second street) applies only where a city adopts it; the fallback from 2027-01-01 stays 15 percent. SB 1537 brings windows to 12 percent inside cities, not in unincorporated land (557).

**12-27:** the front window (front_70) is in the factory's design (Factory-Sim main 02f7d5ba) and under `approved` on flats/rel36 (cc5d6b18b). The third side-door window and the far end wall wait for Steph's own yes; the end wall is not in the design yet.

**Building depth and the end wall (12-27, factory's glass estimate 80.7 sq ft; end wall only, fit of a deeper building not tested):** of the 856 end-glass GREENs, 856 hold at 25 ft outside depth, 808 at 26 ft, 679 at 28 ft. Limits: 37 / 23 / 1 in of foundation showing; the factory's counted wall is taller at depth (18.6 / 19.0 / 19.3 ft). Of the 169 judged at 15 percent on glass alone, 121 hold at 26 ft, none at 28.

**Before any deeper building is screened:** `building_glass.yaml` holds one wall height, floor height and end width, and the check never looks at which design a lot was screened on, so a deeper building could pass wrongly. Set sizes and windows per design, read the ground on that design's footprint, and refuse to judge a design with no sizes.

**STEPH 2026-12-27 (start-here page):** "Yes to both" windows (third side-door window; five end-wall windows on corners, only where nothing else works); "Yes" to the State rule, glass only, where Washington Co, Clackamas Co and Beaverton are silent; "Yes": a window miss turns a lot YELLOW. Building: flats/windows-answers-1227.

**LIVE 12-27 (run 166).**
