# 339. The same code sometimes gives a different answer

[Claude] [scan: NO until the cause is known] Status: open, lane determinism-339 RUNNING.

Two signs on 12-23, maybe unrelated:
- `32E07CD05500` (Oregon City) at cc37a16b5: RED on the scan pool and on 137, GREEN on Steph's PC.
- `flats/tests/test_alley_endwise.py::test_the_row_and_the_steps_share_one_half_foot[73.7-True]`
  failed once in the finance gate on LXC 138 (`[] == ['court']`), with FLATS code
  unchanged since a passing gate; it passes alone with five hash seeds.
Find what the answer depends on besides code and inputs (test order, caches, library
or processor differences, a map file missing on one machine). A GREEN must not
depend on which machine screened the lot.
