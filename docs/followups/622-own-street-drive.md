# 622. Redraw a driveway that uses the next plat's court onto the lot's own street

From 619, 2026-12-30: 19 live GREENs have their drive drawn onto the private court of the plat next door though each has its own public street (15015 SW Trenton Ct; at $100k a home or less: 17180 SW Florence St, 301 NE South Shore Rd). They are held in rel41 and go YELLOW by rule in rel43. Better: in `flats/geom/drive_ground.py`, draw the drive again onto the lot's own street and screen the plan whole. Rides rel43 with 619; then remove the hold rows.
