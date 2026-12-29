"""Alleys that exist only on the map: the lot has none, and uses its street (FOLLOWUPS 593).

Unincorporated Clackamas sends a lot on an alley to it for all its access (ZDO
845.02(C)(3), or/clackamas/_unincorporated/845/845.02.txt#L35), and some strips the
map draws as an alley are fenced lawn with sheds and a garage on them. Steph,
2026-12-28, asked whether such a lot may be treated as having no alley: "Yes"
(:data:`RULING`). An alley a car can drive, paved or not, is still used
(2026-11-29-clackamas-unpaved-alley), and Portland's blocked alley stays RED
(:mod:`flats.ingest.blocked_alley`): its own list, its own rule.

:data:`PATH` names the lots, each with what was seen and the two people who read the
photos. The coordinator's condition is that both say no car can use the strip, so a
row short of that is refused, not skipped. :func:`flats.ingest.missed_streets.load`
leaves a listed lot's alley out, and the lot is screened on the map's own lines alone.

Three things keep the list from opening more than it read:

* the alley must be the ONE line that parts the lot's reading from the map's
  (:func:`only_the_alley`). A lot marked and never read again, or whose reading adds
  another street, stays held: a mark names one strip and may hide a second;
* a lot whose own map lines call the strip an alley keeps it: nothing here changes a
  map line;
* a lot some city has since taken in is not the county's: it is marked again
  (:func:`out_of_place`).
"""

from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

PATH = Path(__file__).resolve().parents[1] / "config" / "map_only_alleys.csv"
RULING = "rulings.yaml 2026-12-28-clackamas-map-only-alley-use-the-street"
#: Where the ruling reaches: the list's word for it, and the lot table's.
PLACE = "or/clackamas/_unincorporated"
JURISDICTION = "clackamas_unincorporated"
#: What each of the two readers must have said.
NO_CAR = "no car"


@lru_cache(maxsize=4)
def load(path: Path = PATH) -> Mapping[str, str]:
    """TLID -> what the two readers saw on the strip."""
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as src:
        for r in csv.DictReader(x for x in src if not x.startswith("#")):
            got = {k: (v or "").strip() for k, v in r.items() if isinstance(k, str)}
            tlid = (r["tlid"] or "").rstrip()
            if got["place"] != PLACE:
                raise ValueError(f"{path.name}: {tlid} is in {got['place']!r}; the ruling reaches {PLACE} alone")
            if not got["saw"] or not got["photos"]:
                raise ValueError(f"{path.name}: {tlid} does not say what was seen, and on which photos")
            readers = {got["reader_1"], got["reader_2"]} - {""}
            if len(readers) != 2 or not (got["read_1"] and got["read_2"]):
                raise ValueError(f"{path.name}: {tlid} needs two readers and the day each read it")
            if {got["says_1"], got["says_2"]} != {NO_CAR}:
                raise ValueError(f"{path.name}: {tlid} is here only where both readers say {NO_CAR!r}")
            if tlid in out:
                raise ValueError(f"{path.name}: {tlid} is listed twice")
            out[tlid] = got["saw"]
    return out


def only_the_alley(got: Mapping[str, Any]) -> bool:
    """Whether one line, drawn as an alley (or, where the strip may be either, as a
    street), is all that parts the lot's reading ``got`` from the map's own lines. The
    row holds those only as a short name, so each such line is put back to an
    ordinary side or rear line in turn and the name is made again."""
    from flats.ingest.missed_streets import EITHER
    from flats.ingest.strip_lines import lines_key

    lines = json.loads((got.get("columns") or {}).get("edges_json") or "[]")
    drawn = ("A", "F") if got["kind"] == EITHER else ("A",)
    for i, line in enumerate(lines):
        if line[4] not in drawn:
            continue
        for was in ("R", "S"):
            if lines_key(json.dumps([*lines[:i], [*line[:4], was], *lines[i + 1:]])) == got["was"]:
                return True
    return False


def set_aside(got: Mapping[str, Any], lots: Mapping[str, str] | None = None) -> bool:
    """Whether the missed street ``got`` is an alley that exists only on the map."""
    from flats.ingest.missed_streets import HOLDS_ACCESS

    lots = load() if lots is None else lots
    return got["kind"] in HOLDS_ACCESS and str(got["tlid"]).rstrip() in lots and only_the_alley(got)


def out_of_place(frame: Any, lots: Mapping[str, str] | None = None) -> Any:
    """``frame`` (the lot table's rows) with each listed lot that is no longer the
    county's marked as beside an alley nobody screened it with: never GREEN."""
    import pandas as pd

    from flats.ingest.missed_streets import ALLEY, MARK

    lots = load() if lots is None else lots
    if not len(frame) or "jurisdiction" not in frame.columns:
        return frame
    gone = [str(t).rstrip() in lots and j != JURISDICTION for t, j in zip(frame["TLID"], frame["jurisdiction"])]
    if not any(gone):
        return frame
    frame = frame.copy()
    held = frame[MARK].to_list() if MARK in frame.columns else [None] * len(frame)
    frame[MARK] = pd.Series([ALLEY if g else h if isinstance(h, str) else None for g, h in zip(gone, held)], index=frame.index, dtype=object)
    return frame
