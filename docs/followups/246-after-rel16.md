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

- **Lane detail moved from the index line, 2026-12-16:**
  **Release train: rel18 LIVE (run 144); rel19 full re-screen DONE 12-14 (fp 8250f6fb, 7,964 moves); move read BLOCKED (1 false GREEN Gresham split frontage; 213 Beaverton wrong reds: 6 ft curb ruling only honoured for no-fit + placement regression; 4 placement faults) -> lane rel19-fix 1160e01cd (split frontage, Beaverton strip-held at reach 3, Steph 12-14 inch rule FOUNDATION-STAIR-TIGHT, tied-yard steps yellow, Milwaukie GMU conditional) finishing full suite; then re-screen its tlid list on 137 + re-read, then release; Forest Grove/Molalla lot-width rule (why FG got 0 greens) -> lane fg-molalla-width for rel20; rel20 packs the 12-12/13 lanes** -- flats/rel20 08d6a833a = 22 lanes merged off rel19 (full FLATS suite rerun still owed; 137 prep: NHD lake layer fetch + s5o/s6/s7/bridge --sources, passing-plan scope from rel19 output; hand-off ../vicinitideals-worktrees/rel20.handoff.md). Still to merge at pack: rel19-fix (after rel19 ships), steps-allowance-271, fg-molalla-width, fg-holds-2, pdx-stairs-1214 (c5b5ff148: 76 PDX ->G read right, 95 R->Y, 0 lost; conflicts with steps-allowance-271 text only; county-pocket extension in progress), parallel-rungs-92 (dd9f777: +8 Portland R->G/Y, 3 GREEN read right; 0 lost); rel20 list: drive-strip-firsttry, curve-entrance, fg6-leftovers, rulings-1212, unread-drive-2 (carries street-end-247 + drive-spacing-3), street-class-figs, pool-rss-265, catalog-findings, nhd-streams-207, greenway-105, wrong-reds-68-201, fg-tct, wv-tc-80, fu222-rest, passing-plan-267 (bed62ddfa), leads-263-rest (423dad7c1), parking-cap-270 (292476f49, stores OAR 660-012 + DLCD list; no moves -- no state cap reaches Canby/Sandy/Molalla/Estacada), rulings-1213-duet (a2932003d, Steph batch 3 C1-C5) + rulings-1213-build (1b195e4e: C5 Hillsboro SIGHT-DRIVEWAY-ENGINEER green+flag, C4 King City no multi-family buffer; scan 286 lots 0 colour moves; KTTC/KTBB commercial-property strip kept -- Steph Q via Duet), fg-molalla-width (e09fbf7e5: FG/Molalla lot width on the code's line, 26 FG Y->G read right; FG yellows now stop on driveway spacing 361 / min density 162 -> fg-holds-2 887b20f8d: FG driveway spacing 17.8.130 encoded, 0 colour moves -- the street-width check holds every FG lot on a mapped street -> fg-street-width 2a7502fec: City-owned streets keep the 96 ft strip and no longer hold, 5 FG Y->G read right, coordinator call (Steph confirm via Duet); FG yellows' real blockers are entrance side, driveway spacing, resource permits), steps-allowance-271 (f7df94a4f: Sherwood 2 R->G + 34 R->Y across Sherwood/FG/Molalla, 0 lost; ~50% slower screening in stair-heavy places; quadfit re-port patch beside its hand-off), pdx-stairs-1214 (building), gresham-usl-257 (5207edaf6), parallel-read-92 (ba4de6684, carries parallel-court-92 079dfbdac; turns.py 3-line hook vs sandy-aisle at merge), cws-restore-237 (098889463; pack: regenerate the 3 data ledgers in full -- rel19's were already stale, mostly Forest Grove), canby-53 (a95888e75) + sandy-aisle (bb2917826, on top; one hand-added 1 ft dead-end turns row -- keep it if the solver is ever re-run fresh; quadfit re-port +3 Estacada lines; exemptions ledger 329->332 done), parking-strips-36 (5ad51933a) + parking-chapters-36b (1b5630e63, on top of it; pack: update test_refusals 322->321 and quadfit zone-mirror counts 50->51 / 16->17); state-cutover-249 (BUILT bcb87b5be) waits for 2027-01-01.

- **rel19 LIVE 2026-12-16** (run 146, main e1ab0d9df; code 85c552bc = rel19 + rel19-fix + alley fix + rear-alley stall row): red 550,659 / yellow 30,540 /
  green 6,616; three move reads (../vicinitideals-worktrees/rel19-fix-move-reader.md). Bundle /root/bundle_rel19alley2, assign /root/assign_rel19alley2 on 137.
  FINGERPRINT RECIPE (use the runner's, cmpfull.py): TLID with spaces and hyphen stripped, lines sorted in C locale, md5 over the file WITH its trailing
  newline. "TLIDs as stored, head -c -1" gives another md5 for the same moves and stopped this promotion for a while.

- **rel21 PACKED 2026-12-16**: flats/rel21 105f92aa1 = rel20 43a5feae5 + load-speed bb104a646 + placement-search c8d68f9c1 + red-leftovers c92b3aa5d + origin/main 3ca68b484.
  Gate passed (flats 13,413 / quadfit 489 / app 3,082). NO merged answer seen on a real lot yet. Hand-off ../vicinitideals-worktrees/rel21.handoff.md, scope script rel21-scope.py.
  Order once rel20 frees 137: (1) load-speed proof on flats/load-speed; run everything with FLATS_LOAD_JOBS=1 until it passes; (2) /root/ps/serial.sh pointed at rel21 --
  stop if any hold-back lot reads GREEN; (3) scope from rel20's assign, splice (do not reuse rel20's loaded rows), lots over 3 acres alone (one worker reached 6.9 GB);
  (4) read every gained and lost GREEN. Read closely: Portland RM lots with no measured depth going YELLOW to GREEN (the test one sits exactly on the half-the-rear-yard limit).
  Expected: ~55 R>G, ~830 R>Y, ~90 Portland alley R>Y, Portland RM rear yards both ways (not counted), load-speed 0 (any move is a bug).
  Molalla 52E08A 05300 to check in the run; 52E08A 05600 stays a wrong RED (needs a new search; item 276). gaps.json not regenerated.
