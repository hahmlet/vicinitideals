# 572. A public street touching a short piece of the lot is missed

**Tags:** [Claude] [scan: YES -- false GREEN check]

Found 2026-12-28 reading 570's GREENs. 1N2E34BA  -07300 and 1S1E19DC  -05500 (Portland) were drawn as if a private lane were their only street, but a public street parcel touches 9 to 13 ft of another line. By PCC 33.910.030 that piece is a front line, and the front doors answer to it (33.110.230, 33.120.231). Both held YELLOW in rel37. To do: count others, hold the wrong ones, then split the line where a street parcel touches it and draw again.

Counted 2026-12-28 over all 14,921 GREENs: public ground touches a line not labelled street on 1,764; 810 are alley lines, about 890 are harmless. Real: the 2 lots above, and 58 with a public strip 6 to 15 ft wide along a side or rear line, never counted (s4_edges.py, STREET_ACROSS_MIN_FT = 15). If the strip is an alley, Portland makes all cars use it (33.266.120). All 60 held in rel37; 5 of them on my call (coordinator), the reader would have left them GREEN as too narrow for a car. List: vicinitideals-worktrees/strips-572.holds.yaml.
