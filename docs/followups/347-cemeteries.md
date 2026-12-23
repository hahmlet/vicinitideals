# 347. Cemeteries are not caught outside Washington County

347. [Claude] [scan: YES -- false GREEN, at least 1 waiting to happen]
   Found 2026-12-23 reading lane 326's new GREENs. `1N2E19CD  -02400` (Portland) is a graveyard: the aerial shows graves
   and the city's tax lot record says "CEMETERY LAND" (Japanese Ancestral Society). Multnomah's roll codes it vacant (100),
   so neither the institutional layer nor `flats/config/roll_red.yaml` catches it. Only Washington County's 930 code reads
   cemeteries. A shared-court hold was hiding the gap; lane 326 lifts it.
   - **Build:** read cemeteries from public map data (OpenStreetMap `landuse=cemetery`, `amenity=grave_yard`; Metro's parks
     and natural areas layer has a Cemetery class, see `flats/config/pipeline.yaml#L157`) and from the roll's or tax lot's
     words, with the institutional layer's share rule. RED like other institutional land (Steph's ruling).
   - **Blocks rel29:** that lot must not ship GREEN.
   - Status: lane cemetery-347 RUNNING off flats/rel29.
