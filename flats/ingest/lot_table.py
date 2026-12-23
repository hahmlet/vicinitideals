"""Is the lot table still the one today's rules would write? (FOLLOWUPS 356)

:mod:`flats.ingest.normalize` writes every lot's place, zone and gate once,
with the rules of that day. :mod:`flats.ingest.assign` reads them back on every
release. The table written on 2026-12-02 was still in use three weeks after
Forest Grove and Molalla were encoded, so 2,536 of their lots read "city not
encoded" while the rules for both sat in the repo.

This asks the table itself, never a date. The facts it holds that no rule
wrote -- the county, the map's city code, the map's zone code, the side of the
growth boundary -- are put through today's rules with normalize's own
functions, and the place, the zone and the gate that come out have to be the
ones the table carries. Any difference, either way round, means the table and
the rules are not a pair, and the release stops (:func:`require_current`).

One thing cannot be read back: a pocket whose label names no district is read
off the other layer's map, and the table does not keep that code. Such a lot
is checked for the layer it is screened under and that the layer holds its
zone, not for which zone.

By hand, before a scan is spent on an old table (exit 1 when it is stale)::

    python -m flats.ingest.lot_table --normalized data/flats/normalized/<date>
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from flats.ingest.normalize import Jurisdictions, gate_for, pocket_of, pocket_zone, ruling_for, zone_for
from flats.ingest.sources import Pipeline, load_pipeline
from flats.ingest.unscreened import Unscreened
from flats.ingest.unscreened import load as load_unscreened
from flats.rules.loader import load_rules
from flats.rules.model import Layer

#: What a lot's place, zone and gate follow from (read off the maps) ...
FACTS = ("county", "juris_city", "zone_raw", "inside_ugb")
#: ... and what the rules of the day made of them.
READINGS = ("jurisdiction", "zone", "rules_layer", "gate")


class StaleLotTable(SystemExit):
    """The lot table was written with other rules than the ones in hand."""


@dataclass(frozen=True, slots=True)
class Difference:
    """One reading the table and today's rules disagree on, and for how many lots."""

    what: str
    where: str
    table: str | None
    rules: str | None
    lots: int

    def __str__(self) -> str:
        return f"{self.where}: {self.what} is {self.table or 'none'} in the table, {self.rules or 'none'} by today's rules ({self.lots:,} lots)"


def _read(
    facts: Mapping[str, Any],
    tlid: str | None,
    layers: Mapping[str, Layer],
    pipeline: Pipeline,
    places: Jurisdictions,
    unscreened: Unscreened,
    boundary_read: bool,
) -> dict[str, Any]:
    """What today's rules make of one lot's facts; ``zone`` is absent where the
    table does not keep what it was read from (a pocket read off another map)."""
    layer_id = places.layer_for(facts["juris_city"], facts["county"])
    layer = layers.get(layer_id) if layer_id else None
    code, zone = zone_for(layer, facts["zone_raw"])
    by_hand = layer.lot_zones.get(tlid) if layer is not None and tlid is not None else None
    if by_hand is not None:
        zone = by_hand.zone

    def gate(of: Layer | None, of_id: str | None, held: str | None, ruling: str | None) -> str | None:
        return gate_for(
            of,
            on=bool(of_id and pipeline.enabled(of_id)),
            inside_ugb=bool(facts["inside_ugb"]),
            zone_raw=facts["zone_raw"],
            zone=held,
            ruling=ruling,
            ugb_governs=unscreened.ugb_governs(facts["juris_city"]) if boundary_read else None,
        )

    out: dict[str, Any] = {
        "jurisdiction": layer_id,
        "zone": zone,
        "rules_layer": None,
        "gate": gate(layer, layer_id, zone, ruling_for(layer, code) if zone is None else None),
    }
    pocket = pocket_of(layer, code) if out["gate"] == "ZONE_POCKET" else None
    if pocket is None:
        return out
    if pocket.pocket_code(str(code)) is None:
        # The label names no district: normalize read the other layer's map.
        other, held = layers.get(pocket.of or ""), facts.get("zone")
        if other is None or facts.get("rules_layer") is None:
            return out
        held = held if held is not None and other.holds(str(held)) == held else None
        if held is None:
            return out
    else:
        other, held = pocket_zone(pocket, str(code), dict(layers))
    if other is not None and held is not None:
        out.update(zone=held, rules_layer=pocket.of, gate=gate(other, pocket.of, held, None))
    return out


def differences(
    lots: Any,
    *,
    layers: Mapping[str, Layer] | None = None,
    pipeline: Pipeline | None = None,
    unscreened: Unscreened | None = None,
) -> list[Difference]:
    """Every reading of ``lots`` (the table's frame) today's rules would write
    differently, the most lots first; empty for a table that is current.

    The gate is compared as :mod:`flats.ingest.assign` uses it, with the
    growth boundary put first (:meth:`Unscreened.gate_of`).
    """
    import pandas as pd

    layers = layers if layers is not None else load_rules()
    pipeline = pipeline or load_pipeline()
    unscreened = unscreened or load_unscreened()
    missing = [c for c in ("tlid", *FACTS, *READINGS) if c not in lots.columns]
    if missing:
        raise StaleLotTable(f"the lot table has no {', '.join(missing)}: write it again with flats.ingest.normalize")
    places = Jurisdictions.from_layers(dict(layers))
    boundary_read = bool(lots["inside_ugb"].fillna(False).astype(bool).any())
    named = {t for layer in layers.values() for t in layer.lot_zones}
    keys = [*FACTS, *READINGS]
    frame = lots[["tlid", *keys]].copy()
    frame["tlid"] = frame["tlid"].astype(str).str.rstrip()
    # A lot named by hand is read on its own; every other lot by its facts.
    frame["tlid"] = frame["tlid"].where(frame["tlid"].isin(named), None)
    found: dict[tuple[str, str, str | None, str | None], int] = {}
    for values, n in frame.groupby(["tlid", *keys], dropna=False, sort=False).size().items():
        row = {k: (None if pd.isna(v) else v) for k, v in zip(["tlid", *keys], values)}
        want = _read(row, row["tlid"], layers, pipeline, places, unscreened, boundary_read)
        has = {**{k: row[k] for k in READINGS}, "gate": unscreened.gate_of(row) if boundary_read else row["gate"]}
        # A lot whose place differs is told once: its zone and gate follow.
        for what in ("jurisdiction", "rules_layer", "zone", "gate"):
            if has[what] == want[what]:
                continue
            place = str(want["jurisdiction"] or has["jurisdiction"] or row["juris_city"] or "(no city)")
            where = place if what == "jurisdiction" else f"{place} {row['zone_raw'] or '(no zone)'}"
            key = ("place" if what == "jurisdiction" else what, where, has[what], want[what])
            found[key] = found.get(key, 0) + int(n)
            break
    return sorted((Difference(*k, n) for k, n in found.items()), key=lambda d: (-d.lots, d.where, d.what))


def read(normalized: Path) -> Any:
    """The columns of a lot table this check reads (the outlines are not loaded)."""
    import pandas as pd
    import pyarrow.parquet as pq

    path = normalized / "lots.parquet"
    present = set(pq.read_schema(path).names)
    return pd.read_parquet(path, columns=[c for c in ("tlid", *FACTS, *READINGS) if c in present])


def require_current(normalized: Path, **rules: Any) -> int:
    """The number of lots checked; :class:`StaleLotTable` when the table is not
    the one today's rules would write, naming every place it differs."""
    lots = read(normalized)
    found = differences(lots, **rules)
    if not found:
        return len(lots)
    lines = [str(d) for d in found[:20]]
    if len(found) > 20:
        lines.append(f"... and {len(found) - 20:,} more")
    raise StaleLotTable(
        f"STOP: the lot table {normalized} was not written with the rules in hand; "
        f"{sum(d.lots for d in found):,} lots would read differently.\n  "
        + "\n  ".join(lines)
        + "\nWrite it again: python -m flats.ingest.normalize --snapshot <date> --out <a new folder>"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--normalized", type=Path, required=True, help="the normalize stage's output directory")
    args = ap.parse_args(argv)
    print(f"lot table current: {require_current(args.normalized):,} lots read as today's rules read them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
