"""Another plat's private court is no street of the lot for the lowest-class rule (FOLLOWUPS 625).

A code that sends a lot with two streets to the one of the lowest class
(``corner_access_street: lowest_class``) was read with every street line of the lot, the
private court of the plat next door among them. The lot has no right to that court
(:func:`flats.ingest.plat_road.courts`), and the court, of the lowest class or of none,
took the driveway away from the lot's only public street: 13331 SE Harold St
(1S2E14AC  -06100) stood YELLOW between a drive the neighbours need not let it have and one
the screen said the code forbids.

Whether the court is one of the streets the code compares is the code's own word, so
:data:`PUBLIC_ONLY` names the places whose words reach a public street alone, each with the
sentence. Where the code counts a private street, or its words can be read both ways, the
rule stays as it was.

:func:`mark` gives such a line the rank of a public footpath
(:data:`flats.geom.edges.FOOT_RANK`): the yards the code asks along a street are still owed
on it, no car comes in over it, and the corner's rule compares the lot's other streets.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from typing import Any

from flats.geom.edges import FOOT_RANK

RULING = "rulings.yaml 2026-12-30-corner-rule-leaves-out-another-plats-court"

#: The places whose lowest-class rule compares public streets alone, and their words.
PUBLIC_ONLY: Mapping[str, str] = {
    # "a driveway in the public right-of-way"; the class is the adopted TSP's, which gives a
    # private road none. Read so already: 2026-12-07-private-road-frontage-no-public-cut,
    # "D.6 chooses among the public frontages only".
    "or/multnomah/portland": "or/multnomah/portland/trn-10.40.txt#L78; 17.28/17.28.110.txt#L9",
    # "Streets or Roads: Any public highway, road, street, avenue, alley, way, easement, or right-of-way".
    "or/clackamas/wilsonville": "or/clackamas/wilsonville/pws.txt#L1079-L1081; pws.201.2.23.txt#L22-L23",
    # "within the boundary lines of a public right-of-way which provides for public use".
    "or/clackamas/tualatin": "or/clackamas/tualatin/31/31.060.txt#L172; 75/75.020.txt#L4",
    # "every way which provides for public use".
    "or/clackamas/canby": "or/clackamas/canby/16.04/16.04.570.txt#L3",
    "or/washington/cornelius": "or/washington/cornelius/18.195/18.195.190.txt#L65; 18.20/18.20.060.txt#L27-L29",
    # "A right-of-way", and that is "real property owned by a roadway authority".
    "or/clackamas/molalla": "or/clackamas/molalla/17-5.1/17-5.1.030.txt#L729,L672",
    # "the street with the lowest functional classification from which the lot has legal access".
    "or/clackamas/_unincorporated": "or/clackamas/_unincorporated/845/845.02.txt#L34-L35",
}


def mark(row: dict[str, Any], layer_id: str | None, courts: Collection[int]) -> bool:
    """Give the ``courts`` (indexes into s4 ``edges_json``) of a lot in a
    :data:`PUBLIC_ONLY` place the rank no car comes in by. Whether any was."""
    if layer_id not in PUBLIC_ONLY or not courts:
        return False
    edges = json.loads(row.get("edges_json") or "[]")
    ranks = json.loads(row.get("street_ranks_json") or "[]")
    if len(ranks) != len(edges):
        ranks = [None] * len(edges)
    row["street_ranks_json"] = json.dumps([FOOT_RANK if n in courts else r for n, r in enumerate(ranks)])
    return True


__all__ = ["PUBLIC_ONLY", "RULING", "mark"]
