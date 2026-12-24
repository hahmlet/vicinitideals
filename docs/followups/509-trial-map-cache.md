# 509. Every trial and scan spends about three minutes loading maps

**Tags:** [Claude] [scan: NO -- speed only]

**Status:** NEW 12-24; lane map-cache-509 RUNNING.

Left over from 394. 173 s of loading however short the list. Keep the loaded maps on disk, keyed by the content of every input and the loader code; any doubt loads fresh, so a changed map can never serve an old answer. Also: rel31's memory per worker at full width.
