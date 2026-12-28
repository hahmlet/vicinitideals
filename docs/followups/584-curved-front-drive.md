# 584. A curved street edge refuses every proven driveway

**Tags:** [Claude] [scan: YES -- toward green, 21 lots] For rel39.

Found 2026-12-28 (Redrawn-38). Where the street line is curved it bows 0.8 to 1.4 ft inside the straight line the screen uses, so every proven drive is refused as leaving the lot. Six good GREENs go YELLOW in rel38: 1N2E23DC  -11600, 1N2E23DC  -12400, 1N2E35BD  -03400, 1S2E12AC  -02400, 1S3E07CB  -00200, 1S3E07CB  -02000. All six came back GREEN with the tolerance widened (a blunt test). 21 YELLOW lots have this as their only reason: /root/redrawn38/curved_front_only_reason.csv on LXC 137.

**Fix:** in flats/ingest/side_drive.py let the street end of the drive have the front line's own bow, as yards already get. Must not let a drive cross a neighbour's lot line.

**Smaller, same reading:** four Portland lots settle on a tight sideways plan with moved steps (1N2E20BD  -00300, 1N2E35BA  -07000, 1S1E19BA  -08000, 1S1E19BA  -10601); three 80 ft lots are 2 to 2.8 ft short of width with 31 to 36 ft of spare depth (1N2E34AD  -07600, 1S1E17CB  -11900, 1S1E18CD  -08500).
