# 572. A public street touching a short piece of the lot is missed

**Tags:** [Claude] [scan: YES -- false GREEN check]

Found 2026-12-28 reading 570's GREENs. 1N2E34BA  -07300 and 1S1E19DC  -05500 (Portland) were drawn as if a private lane were their only street, but a public street parcel touches 9 to 13 ft of another line. By PCC 33.910.030 that piece is a front line, and the front doors answer to it (33.110.230, 33.120.231). Both held YELLOW in rel37. To do: count others, hold the wrong ones, then split the line where a street parcel touches it and draw again.

Counted 2026-12-28 over all 14,921 GREENs: public ground touches a line not labelled street on 1,764; 810 are alley lines, about 890 are harmless. Real: the 2 lots above, and 58 with a public strip 6 to 15 ft wide along a side or rear line, never counted (s4_edges.py, STREET_ACROSS_MIN_FT = 15). If the strip is an alley, Portland makes all cars use it (33.266.120). All 60 held in rel37; 5 of them on my call (coordinator), the reader would have left them GREEN as too narrow for a car. List: vicinitideals-worktrees/strips-572.holds.yaml.

BUILT 2026-12-28, flats/strips-572 7c3ce4863. Reaches 64 GREEN, 123 YELLOW, 1,982 RED. Of the 60 held: 58 YELLOW by the screen's own rules, 1 GREEN on a new plan (1S2E17AC  -00800), 1 not reached (1S2E10AB  -07400, hold lifted in rel38, coordinator). 271 lots to re-screen, 128 of them owed. Its last commit removes 59 holds: use only with the re-screen.

**Ask Steph:** ten held lots sit beside a narrow public footpath on the city's street map (e.g. 1736 SE 106th Ave). If the plan keeps a street's yard from the path: GREEN with a note, or YELLOW? Pick: YELLOW, as built.

Possible next: five YELLOW lots on alleys the city maps could go to the two-reader photo check (list in ../vicinitideals-worktrees/strips-572.handoff.md).

**STEPH 2026-12-28:** "footpaths aren't anything from a zoning law so I think we just treat them as nothing?" Portland's code does count a public footpath as a street (33.910.030), so (coordinator): a known footpath never makes a lot YELLOW by itself, but in Portland the plan must keep the street yard from it. Kept: GREEN with a note. Not possible: YELLOW. Told Steph; building for rel38.
