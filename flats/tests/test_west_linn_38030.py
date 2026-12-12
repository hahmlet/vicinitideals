"""West Linn CDC 38.030, the rest of it (FOLLOWUPS 222, fg-222-rest).

38.030 C (25 ft plus the zone's yard off an abutting street's centre line) is
held on every public street since flats/credit-west-linn-38030. What this lane
adds is where the held 25 does not answer the code:

* an alley is a street in West Linn (CDC 02.030), so C reaches it, and the
  strip is never measured on an alley line: a lot on one is YELLOW with
  ALLEY-AS-STREET, never RED on this alone;
* 38.030 B's TSP cross-sections are within the 25 on every exhibit class, and
  the lines it cannot measure (Highway 43, a freeway, a private street, an
  unclassed line) are held by MEASURE-ROW-WIDTH-UNREAD
  (flats/tests/test_row_width_unread.py).
"""

from __future__ import annotations

import pytest

from flats.tests.test_quadfit_bridge import (
    corpus,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

WEST_LINN = "or/clackamas/west-linn"
ZONES = ["R-40", "R-10", "R-4.5", "R-2.1", "NC", "GC", "MU"]


@pytest.mark.parametrize("zone", ZONES)
def test_west_linn_reads_an_alley_as_a_street_only_on_an_alley_lot(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(WEST_LINN, zone, ("abuts_alley",)).get("alley_read_as_street") is True
    assert corpus.resolve(WEST_LINN, zone).get("alley_read_as_street") is False


def test_the_alley_reading_cites_the_definition_and_38_030() -> None:
    from flats.rules.loader import load_rules

    layer = load_rules()[WEST_LINN]
    value = layer.defaults["alley_read_as_street"]
    assert value.prov.quote == "or/clackamas/west-linn/02/02.030.txt#L1390-L1391"
    (variant,) = value.variants
    assert "38.030 C" in variant.prov.cite


def test_the_quoted_lines_say_what_the_reading_rests_on() -> None:
    from flats.rules.loader import CONFIG_ROOT

    docs = CONFIG_ROOT.parents[1] / "provenance" / "docs" / "or" / "clackamas" / "west-linn"
    definitions = (docs / "02" / "02.030.txt").read_text(encoding="utf-8").splitlines()
    assert definitions[1389].startswith("Street. A public or private right-of-way")
    assert "“alley,”" in definitions[1390] and "also considered streets" in definitions[1390]
    yards = (docs / "38.yards.txt").read_text(encoding="utf-8").splitlines()
    assert yards[26].startswith("C. The minimum distance from the wall of any structure to the centerline")
    assert "“constrained”" in yards[24]
    tsp = (docs / "tsp.cross-sections.txt").read_text(encoding="utf-8").splitlines()
    assert "Highway 43" in tsp[6] and "OR 43 Conceptual Design Plan" in tsp[7]
    assert tsp[150] == "Alley"
