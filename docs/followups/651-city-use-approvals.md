# 651. City approvals for a school, day care, care home or other use on a house lot

Found 2026-12-30 (633 w13-F). The screen does not read city conditional-use approvals, so a house lot approved for a school, day care, care home or business stays GREEN. First seen: 10231 SE Pardee (garden centre, LU 22-212612 CU) and 5544 SE 128th (new K-8 school, decided 2025; the 634 list said no school).

- **Source:** Portland permit layer (BDS_Permit/MapServer/22), land-use cases (FOLDERTYPE LU) described as "Conditional Use": 921 cases on 711 lots. 42 live greens match, 8 already held. Copies: worktrees folder `permit-uses-651/`.
- **Trap:** the city maps each case to one lot only; read the case for its other lots.
- **Asked for rel43 12-30:** 5544 SE 128th (YELLOW until shown open: LU 24-100746 CU puts the school in two church buildings and needs a finalized permit; RED if open), 5526 SE 128th, 4735 NE 72nd, 6405 NE Wygant, and 10231, 10225, 10245 SE Pardee YELLOW.
- **Now:** lane Permit-Uses reads the other matches, looks for the same record in the other cities, and leaves a standing check to run before each release beside 634's.
- Churches stay as ruled. Antennas and short-term rentals are no fault. No question for Steph yet.
