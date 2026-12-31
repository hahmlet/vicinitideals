# 651. City approvals for a school, day care, care home or other use on a house lot

Found 2026-12-30 (633 w13-F). The screen does not read city conditional-use approvals, so a house lot approved for a school, day care, care home or business stays GREEN. First seen: 10231 SE Pardee (garden centre, LU 22-212612 CU) and 5544 SE 128th (new K-8 school, decided 2025; the 634 list said no school).

- **Source:** Portland permit layer (BDS_Permit/MapServer/22), land-use cases (FOLDERTYPE LU) described as "Conditional Use": 921 cases on 711 lots. 42 live greens match, 8 already held. Copies: worktrees folder `permit-uses-651/`.
- **Trap:** the city maps each case to one lot only; read the case for its other lots.
- **Asked for rel43 12-30:** 5544 SE 128th (YELLOW until shown open: LU 24-100746 CU puts the school in two church buildings and needs a finalized permit; RED if open), 5526 SE 128th, 4735 NE 72nd, 6405 NE Wygant, and 10231, 10225, 10245 SE Pardee YELLOW.
- **Now:** lane Permit-Uses reads the other matches, looks for the same record in the other cities, and leaves a standing check to run before each release beside 634's.
- Churches stay as ruled. Antennas and short-term rentals are no fault. No question for Steph yet.

**Read 12-31 UTC (Permit-Uses):** 100 lots read, 37 new YELLOW holds in rel43, none RED; none of the three approved schools and day cares is shown open. 5 rest on rulings (two preschools, garden centre, two shop buildings). About 30 are working care homes, shelters, treatment or retirement sites: coordinator call YELLOW, own kind so they lift together, **asked of Steph 12-31 UTC** (pick: yellow; ordinary houses with a few residents stay GREEN). The 12-24 call that care homes "stay screened" was about the owner's name.
- **Left:** 34 shop, bank and motel lots that fail the small-shop test because the rule asks only lots OpenStreetMap marks (being read, fix being sized); 3 lots with no case text; 23 greens with approved new homes need the 635 note (`permit-uses-651/new-home-cases-for-635.csv`).
- **Standing check:** `permit-uses-651/standing/permit_uses.py`, about 8 minutes, before each release. Hand-off `permit-uses-651.handoff.md`.
- **Blind:** Beaverton, Hillsboro, Milwaukie and the counties' own cases; largest is Washington County outside its cities (1,729 greens), whose search works only by hand in a browser.

**Shops read, 12-31 UTC:** all 34 fail Steph's small-shop test and 16 more found the same way; with 1166 NE 31st and 4404 SE 99th that is 52 YELLOW holds sent for rel43. Umpqua at 3333 N Lombard is YELLOW, not RED (the bank ruling is about a bank inside a shopping centre). Held by hand because our county roll copy is older than the county's newest and would let four back to GREEN.
**Care sites:** 30 held in rel43 (`care_sites` switch), none at $100k a home or less, cheapest about $275k. Only one looks like spare land: a bare lot on SE Alder St inside a care campus's approved plan.
**To build (with the January county refresh, 596):** use Multnomah's use codes as the shop marker next to OpenStreetMap, judged on the newest county values. 111 more greens asked, 55 to YELLOW, 51 of them already held; 4 need a hand answer. It mostly guards new greens. Proposal in the hand-off.
