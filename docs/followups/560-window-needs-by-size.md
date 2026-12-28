# 560. Window requirements as the building grows and shrinks

**Steph 2026-12-27:** "I'm not asking you and the factory agent to work out the physical fit of different dimension buildings. I do want to work out the window requirements as buildings grow and shrink so that they are compatible with zoning requirements. The question I just want factory agent to be working on is CAN they be built, not what is the optimal sizing to fit lots."

**Split:** the factory session says whether a size can be built and sends wall sizes and windows per size; FLATS says how much window each wall needs, by place and size. Nobody works on which size fits lots best; the screen stays at 80 x 25 ft.

**Build (Glass-Check, branch flats/window-needs-560 off flats/rel36, started 12-27):** a tool and table giving square feet of window needed on each wall by place, width and depth, with what counts (glass or whole opening, doors, foundation) and the shortfall against the factory's windows. Same branch: sizes held per design, and the lot check refuses a design it has no sizes for (see 555).

**Waiting on:** the factory's wall sizes and windows at each size (asked 12-27). 78 ft wide is its narrowest. Design changes need Steph's yes.

**Test:** the 5,956 judged lots answer exactly as before; table cites match window_rules.yaml.

**12-27:** table BUILT for the factory's 31 sizes (flats/window-needs-560 229e924af, not merged): one set per size meets every place judged but Gresham. Open: ground-floor heights and sill heights from the factory; Steph: should the back wall be good enough to face a street (36 of 5,956 lots)? Pick: no.

**STEPH 2026-12-27:** "No to back wall windows." The back wall stays; the 35 GREENs whose back faces a street and misses go YELLOW (9 miss on the back alone).

**12-28, relayed by the factory session (not said to FLATS directly):** Steph set the deepest building at 28 ft outside in all three versions; range 78 ft to about 97 ft 8 in wide, 25 to 28 ft deep. Checked on live run 170: all 15,177 GREENs were screened at 80 x 25 ft only, so none relies on a deeper building, and none is proven at 26 to 28 ft. The screen stays at 80 x 25.
