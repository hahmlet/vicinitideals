# 646. Buildings drawn in a recorded easement the plan does not know

Found 2026-12-30. Oregon City's public map has an "Easements" layer (maps.orcity.org, LandUseAndPlanning_PUBLIC, layer 39), drawn by the city from recorded plats. The deeds themselves are not read.

- **Power line (637):** a PGE tower line with a 125 ft easement, about 50 ft one side of the wires and 75 ft the other. Holds asked for rel42: 32E18AB11000 (12777 Myrtlewood), 32E07CD05500, 32E07DC01000, 32E07DD05200, 32E08BD03200.
- **Utility, storm and gas strips:** holds asked for rel42: 32E16AA02000, 31E01DA00301, 31E01DA00302, 31E01DA00303, 22E28CB01309, 32E07BC02700 (the last could slide clear by 52 ft). Coordinator call 12-30, not Steph's: a building drawn inside a recorded easement is YELLOW until the easement is read. It needs its own entry in rulings.yaml with the fix; ruling 2026-10-05-oregon-city-utility-easement covers only the yard along the street line, not this.
- Left GREEN: 31E12AD02300 (slides clear in 9 ft); 31E01AD03100 (shape covers the whole site; document 2016-038096 unread).
- Being done: which other cities or counties publish such a map, and how many greens it touches.
- Lasting fix: load the easements as ground no building may stand on, for the release after rel43.
- **New greens of rel42** (all 493 checked, 8 hits, holds asked): power-line strip 32E07DD01912, 32E07DD01913, 32E08BC06100, 32E08BC06200, 32E08BC06300, 32E08BC06400; gas strip 32E16AA03100, 32E16AA03000.

**Every map found, checked 12-30** against all 14,568 live greens and 493 new ones: Oregon City (21 building hits), West Linn (2), Wilsonville, Lake Oswego, Portland parks, Troutdale (0 each). Two more holds in West Linn: 21E36CB00700 (20 ft water easement, deed read), 31E02BB00101 (tree conservation); and 32E08BC07700 for its parking. No map found for Gresham, Beaverton, Hillsboro, Tigard, Milwaukie, Forest Grove, Multnomah or Washington counties; Tualatin, Sherwood, Canby and Clackamas County not reached. Greens there stay unchecked. Map addresses and traps: ../vicinitideals-worktrees/new-homes-635.handoff.md.

**Built 12-31 UTC, for the release after rel43 (rel44):** flats/easements-646 3dba32a82, not deployed. Five maps loaded (Oregon City, West Linn, Wilsonville, Troutdale, Portland parks). A building on an easement is moved clear or the lot goes YELLOW, never RED for this alone; parking and drives may cross with a note, except on Bonneville, tree or conservation ground, access strips and strips of unknown kind. 14 greens go YELLOW, none at $100k a home or less; 2 moved plans for a reader (19494 Westling Dr, 1004 Josephine St); 21 holds may come off.
- rel44's source folder needs the five maps: ready copy /root/e646/SRC on 137 (do not delete).
- 11521 Salmonberry Dr (31E12AC00500) held by name in rel43.
- Re-screen 108 lots (about an hour); 200 more YELLOW ones are optional (10 to 30 hours).
- Not covered: cities with no public map (Gresham, Beaverton, Hillsboro, Tigard, Milwaukie and others). Hand-off: worktrees folder `easements-646.handoff.md`.
