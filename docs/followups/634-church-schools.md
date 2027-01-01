# 634. Churches that run a school or day care no list of ours shows

**Tags:** [Claude] [scan: NO -- assign step]

Found 2026-12-30 by Cheap-C (../vicinitideals-worktrees/cheap-greens-633): 1844 SE Cesar E Chavez Blvd (1S1E01DA  -06200) and its car park (-06100) are GREEN live; the church's own site describes a Christian school there. Steph's rulings: a school, preschool or day care is RED, one that only rents rooms YELLOW, a car park beside one YELLOW. case_site_lots.csv lists the site as `church`, not `church_school`.

**Next:** web-check every church on or beside a live or rel42 GREEN for a school, preschool or day care; set the right kind; hold the wrong ones. Bears on 609 (church-approved sites, waiting on Steph).

**Checked 2026-12-30** (../vicinitideals-worktrees/church-schools-634.csv, 197 lots): 3 RED (8050 SW Brentwood, 6420 NE Oelrich, 2505 NE 102nd), 36 YELLOW of which 34 held in rel42 (two at $100k a home or less: 4525 WI/ SE Stark, 261 S 11th Ave Cornelius), 158 GREEN (56 with low confidence). The earlier check never used the state's K-12 map. **Standing check:** match every GREEN by address and point against the K-12 map (OLCC), Metro Schools, the Multnomah child care and Preschool for All layers and OpenStreetMap; it finds 13 of the 39, so churches newly GREEN also need a website look. Left: day cares off church land (15 live GREENs listed), Washington and Clackamas child care lists not found.

**Day cares off church land, 12-30:** 38 lots matched. RED: 13908 SE Stark (Cairo Academy, own building). YELLOW: 10329 NE Prescott (two day-care names, rents rooms), 8212 SW Locust (treatment home on the school lists). 34 home day cares in family houses stay GREEN with a note; that exemption is the coordinator's reading of 2026-12-27, not Steph's words. The standing check, its steps and its scripts are in ../vicinitideals-worktrees/church-schools-634.handoff.md and church-schools-634.check/; it needs a person to read church websites. No Washington or Clackamas licence list was found to download.

**12-31 UTC:** the church reading passed two lots with shelter homes on them (16001 NE Glisan, 621 WI/ NE 76th); both held in rel43. Add the city's shelter permits (2019 on) to the standing check.
