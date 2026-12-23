# 364. The "works as apartment / townhomes" record is written before the last checks

364. [Claude] [scan: rides rel29 -- no colour change]
   Found 2026-12-23 by lane 349. The record of which building form works is written before the screen's last checks, so 569 live lots (390 RED,
   179 YELLOW) still read as working on the lot page and in the Lots filter. 349b fixed it for the stream check (`kept_form_reread`); run it
   for every lot. `1S1E06CB  -02800` reads "townhomes" because its townhouse plan clears the stream: maybe a missed GREEN.
