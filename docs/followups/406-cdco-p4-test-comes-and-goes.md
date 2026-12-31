# 406. A finance test fails now and then

**Tags:** [Claude] [finance]

`tests/engines/test_cdco_rebuild.py::test_what_p4_does_not_need_is_passed_to_the_other_buildings` failed once in the full gate on LXC 138 on 2026-12-31 (flats/rel44, no finance code changed), off by $37,136. It passed when run again on both main and rel44.

**Why it matters:** it can block a push at random, and an answer that changes between identical runs may be a real ordering fault in the engine, not only in the test.

**Next:** run it repeatedly, alone and after the rest of `tests/engines/`, to find what varies (row order without ORDER BY, state left by an earlier test, today's date). Fix the cause; do not loosen the figure.
