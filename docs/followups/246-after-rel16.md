# 246. Owed after rel16 (run 142, live 2026-12-05)

[Claude] [scan: YES]

- **Full re-screen owed.** The rel16 splice used `--remeasure-red` (flats/ingest/splice.py, 0dcd07174/0b5f4e062): about
  79,000 RED or institutional lots outside the bound scope carry new s4 widths and depths with their old RED answers. The
  bound covered 162,557 of 447,022 lots. Run the full re-screen once the home pool (65) and 244(a) are in, so it is
  fast.
- **Foundation stage for run 142.** 157 gained greens have no foundation record (142 were on slab before). Carry the
  old soil class forward as described in ../vicinitideals-worktrees/stair-churn-rel16.handoff.md, then run the
  foundation step on new drawings. Do it after the pool proof releases heavy.lock.
- **rel17** is being packed (rounds 1-4): ../vicinitideals-worktrees/rel17.handoff.md.
- **Move-read fix-forwards** are on rel17: clack-assumed-yellow, mult-fixfwd, stair-churn (Steph's 12-04 pile ruling),
  tigard-porch-layout. Verdicts are in ../vicinitideals-worktrees/rel16-read-*.md.
- **For the full re-screen (12-05):** the move reader also checks the lots in ../vicinitideals-worktrees/stair-221-225.handoff.md
  (221 F-A corners, F-B held-at-first yellows, 225's 151 dcourt reds). Recipe/runner: the bound control rule counts
  only NEW reason codes and runs with foundation classes; cmp's move label must show plan/form switches (225 findings 2-3).
  Coverage-lane hand-offs (cov-*.handoff.md, carve-drive-206, flood-gaps-202-205) list their lots to read too.
- **Lanes to merge into the pack before the full re-screen (12-05):** cov-mult 22437cbea, cov-clack-b b7bf500f7,
  cov-clack-a 4d092236e, carve-drive-206 95f13aa8e (206 closed: drive-vs-carve live since 72f0d4c2f; adds cited flags;
  0 moves), plus running: cov-wash, cov-clack-c, flood-gaps-202-205, hunts-201-58, library-242a, reason-cites,
  flag-shape, street-class-maps, unscreened-colours, bound-tail-244. None has run the full flats suite (PC load):
  the packer runs it once on the merged tree.
- **Packer note (12-05):** after merging hunts-201-58 (b261af93a), quadfit rules.yaml needs
  `min_density_du_per_acre: 10` on the Happy Valley MURA row (via Lot Analysis/quadfit/port_from_flats.py --write, never
  flats.encode.port_quadfit --write); mirror test then 31/31. Also done/pushed: unscreened-colours 8aecf6031 (UGB/LO RED,
  6 cities YELLOW+flag; applied at assign), flag-shape beb8ea152, overlays-204 3913afcad, flood-gaps-202-205 8b0171854.
- **First pack DONE 12-05:** flats/rel17 dcba045d0 (25 lanes; suite fixed; batch/slope fail only in the full run, Copilot job flaky-order-tests).
  Second pack SENT to the packer 12-05 (the list below + West Portland repoint + HV MURA quadfit). New release-runner step: the bridge must
  measure Milwaukie's county-roads map or Milwaukie greens drop in bulk.
- **Second pack DONE 12-05:** rel17 d012dd7e5 (7 lanes; holds-pdx drive-setback false GREEN fixed by packer; CI1 joins West Portland
  Subdistrict C; West Portland text unchanged). Third pack SENT 12-05.
- **Third pack DONE 12-05:** rel17 0cb105979 (holds-outlines, holds-misc, driveway-street-end chain; suite green).
- **Fourth pack DONE 12-06:** rel17 1c0daf446 (7 lanes + strip no-worse fix + drive-to-side-line; suite 12,006 pass, 5 fail, 4 fixed; turning ledger gained the Wilsonville 20 ft drive court -> some Wilsonville Y->G possible). LEFT: test_cut_district red on WashCo R-6 NB / R-15 NB (connectivity rule reaches NB, no NB trace -> blanket YELLOW); nb-connectivity 1379af2ae MERGED (rel17 tip): North Bethany Map 19 traced, 3,157 lots; NB zones mostly Y->R (~150 lots >=7,000 sq ft worth a look), no lot can gain GREEN; R-9/R-24 NB gained the parking-lot street rule. wash-408-5 0241c7288 MERGED (rel17 tip): off-map lots were silently passed (possible false GREEN) -> stub streets RED/YELLOW, ped/bike districts ~600 G/Y->R (coordinator call), 7,460 accessway/trail lots YELLOW; bridge must compute stub_streets_json. jog-front b37339b6a MERGED (rel17 tip): stepped front <=10 ft read as one (coordinator call); 7 of 15 back, ~40 Y->G, 11 Y->R / 6 G->Y possible. Code library (242) cut on rel17, zero value changes: county-cuts 08ea66a0f, pdx-cut 04671a952, city-cuts (16 small cities + state) 99bfeff50 = rel17 tip. Carry files data/flats/carry/2026-12-06.* (20 files) run at release. Runner notes: rel17.handoff.md "Fourth pack (12-06)".
- **Fourth pack list:** flaky-order-tests 5fe82fafa (Copilot), canby-cut 3f2d61a35 (Copilot; 201 citations moved), rulings-1205 fc4ae4b64 +
  bound-tail-244 f60cca4b2 (244(a) PROVEN: local SAME 1,199 lots, B 26% faster, solo big lot OK, pooled 600 SAME);
  rulings-1205-a DONE cb33a56a2; rulings-1205-shapes DONE 6712c5aed (odd-lot widths: 790 meet, 125 short); regular-width-faults DONE 650313600
  (chains shapes; 15 live greens measured off a stub/jog -> yellow, none a real false green on drawing; 4 West Linn R->Y; lead: read a
  jog's two street pieces as one front would return some of the 15);
  rulings-1205-strip DONE 36a37ed4a (~430 Y->R, ~70 Y->G incl ~50 Hillsboro assigned stalls). FOURTH PACK SENT 12-06.
  drive-to-side-line DONE d1311bbbb (drive must meet a street or is routed; else YELLOW; up to ~1,009 strip reds -> Y) -- added to the
  fourth pack after a strip fix (swap without no-worse check; 1 Y->R + 1 G->Y wrong on sample). (12-06 follow-ups: Hollywood/EC red, paving green, Hillsboro assigned stalls,
  odd-lot width, 9 possible wrong strip reds); rulings-1205-b DONE 41eeda365 (Milwaukie/Sandy porch, Wilsonville PD-only + driveways every lot). 244: local proof SAME; pooled 600-lot check running -> then merge bound-tail-244.
- **Third pack list:** holds-outlines 222b3c29a (619 many-segment outlines read; releases 259 Y + 1,369 R; up to 67 R->G need the
  move read; needs quadfit's lot-shape stage re-run in the full re-screen).
  holds-misc c36e6608d (Hillsboro station distance two-way, ~49 resolve to the stricter row, ~267 newly held all non-green; Portland RM1-3
  depth bound by the longest chord; WashCo connectivity kept held).
  access-street-400 fffc90e90 (freeway-side drive the city counts as a street; $0 road-tract private road = in a tract, coordinator call,
  reach ~10,280 lots -- read every GAINED green; needs s4 re-run). dead-end-frontage f3a2ea997 (chained on access-street-400; street ends meeting a lot read as frontage, 30 ft cap;
  2,507 lots change in s4: 420 gain frontage, 817 become corner/through -- read every move). driveway-unread-2 aa2a5bbff (cross-street width measured, narrower only; 280 unread->clear, 2 worse; coordinator call
  2026-12-05-driveway-spacing-cross-street-width; bridge loads property-line map -- watch run time). driveway-street-end b07b5d49c CHAINS driveway-unread-2 + dead-end-frontage + access-street-400 (merge it alone for all four;
  275 more unread->clear at street ends; coordinator call 2026-12-05-driveway-spacing-street-end). NOT packed: holds-drawn (Someday 247D).
- **Second pack list (lanes finished after the first packer's list):** holds-traces e04a3325c; holds-pdx 2e0f5e670 (mirror count 43->44); holds-lotdims 97b3a26a2 (735 of 1,194 width/depth holds close); pdx-plan-measures 55a5c9e41 (Gateway/East
  Corridor; 4 likely false greens on E Burnside -> yellow); pdx-plan-measures-2 42750ce0e
  (6 districts; 3 false greens in North Interstate); holds-reading 185ff59fd; pdx-plan-measures-3 e13ae70d7 (5 more districts;
  NOTE: Portland West Portland plan-district text held differs from today's download -- refresh/repoint before the
  full re-screen, via the drift/--refresh --repoint tooling).

- **rel18 lanes (off rel17 10ec2b61d, 12-07):** reds-recheck 8779d7afc (West Linn/Fairview front-line width on curved fronts; quadfit s4, ~2 R->G ~24 R->Y), code-refresh-218 85ee3f015 (OAR 340-071-0160 refresh; no value change), crossref-6 6953cd890 (Troutdale/Fairview alley access coordinator call; test_refusals 318->320 owed at pack), cards-240-work 86de5e343 (drop its tip ledger commit, regenerate after merge), rulings-1207 (Steph 12-07 answers, 4 batches; running), footnote-scope (running), drive-unread-big3 (running). rel17 full re-screen: OOM at 00:49Z 12-08, resumed 03:43Z with fewer slots (body2.sh steps down on failure); finish est. 12-09/10 UTC.
