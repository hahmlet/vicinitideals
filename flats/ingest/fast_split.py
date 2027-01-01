"""Can the four homes be sold one by one, each with its land? (FOLLOWUPS 614)

The state's middle housing land division (ORS 92.031) is the fast split: four homes, each
on its own new lot, with no street line, least size or frontage of its own. From 2027-01-01
Portland gives it only in its house zones and its apartment zones (PCC 33.644.020 as
Ordinance 192241 amends it), and elsewhere the law reaches only land zoned for homes.

Steph, 2026-12-31, of fourplexes on Portland's commercial and mixed-use land: "We are going
to treat it as condo, so unavailable for home sales. Yellow with flag". They sell homes one
by one with their land, so a lot where the fast split cannot be had is never GREEN. The
slower, ordinary land division does not change that.

``flats/config/fast_split.yaml`` holds each place's zones: the residential ones this check
leaves alone, the business ones whose own code gives the split, the ones without it, and the
residential ones where the code rules it out or does not show it. Portland rests on Steph's
ruling; every other place on a coordinator call that carries it over (:data:`CALL` for
business land, :data:`HOMES_CALL` for residential), and the three are named apart.

**What it does.** At the assign step, no scan. A lot in a zone without the split is held
YELLOW (:data:`REASON`), GREEN or YELLOW as it stood; a RED is left alone. So is a lot partly
in such a zone: :data:`flats.geom.split_zone.PIECE_MIN_SQFT` or more of its ground, read off
the zoning maps beside quadfit's lot table. A GREEN is also held where nobody read its zone,
or where the maps of a lot in two zones could not be read: unread is never GREEN.

It runs after every other check, so the checks that ask only what is still GREEN (windows,
street lines, street width) still give their own reasons on these lots.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from flats.geom.split_zone import PIECE_MIN_SQFT, ROW_KEY, decode
from flats.ingest.holds import held as hold_lots
from flats.ingest.window_check import LOTS

CONFIG = Path(__file__).resolve().parents[1] / "config" / "fast_split.yaml"
REASON, FLAG = "FAST_SPLIT_UNAVAILABLE", "FAST-SPLIT-UNAVAILABLE"
#: Steph's ruling, and the coordinator call that carries it outside Portland.
RULING = "2026-12-31-no-fast-split-is-condo-yellow"
CALL = "2026-12-31-no-fast-split-outside-portland-yellow-coordinator-call"
#: The same outside Portland, on residential land whose code rules the split out or is unclear.
HOMES_CALL = "2026-12-31-no-fast-split-homes-zones-yellow-coordinator-call"

CONDOS = "The homes could be sold as condos, not one by one with their land"
SPLIT = "The fast split into four for-sale lots"


@dataclass(frozen=True)
class Other:
    """A residential zone without the split, or whose code does not show it."""

    #: True where the text rules it out; False where the city's code does not show it.
    sure: bool
    cite: str
    why: str


@dataclass(frozen=True)
class Place:
    name: str
    homes: frozenset[str]
    open: frozenset[str] = frozenset()
    held: frozenset[str] = frozenset()
    #: The line that says where the split is allowed, and the sentence made of it.
    text: str = ""
    why: str = ""
    #: The day it stops, as the page says it; "" where the code says so already.
    day: str = ""
    ruling: str = CALL
    other: Mapping[str, Other] = field(default_factory=dict)

    def fails(self, zone: str) -> bool | None:
        """Whether ``zone`` is without the fast split, or not shown to have it; None where nobody has read it."""
        if zone in self.homes or zone in self.open:
            return False
        return True if zone in self.held or zone in self.other else None


@dataclass(frozen=True)
class Found:
    """What one run held, each list TLIDs."""

    lots: list[str]
    #: Of them, those whose own zone has the split and part of whose ground does not.
    partly: list[str]
    #: Of them, those held because a zone or the zoning maps were not read.
    unread: list[str]
    by_zone: Mapping[str, int] = field(default_factory=dict)


def load_rules(path: Path = CONFIG) -> dict[str, Place]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    out: dict[str, Place] = {}
    for layer, p in raw["places"].items():
        zones = {k: [str(z) for z in p.get(k) or ()] for k in ("homes", "open", "held")}
        other: dict[str, Other] = {}
        for group in p.get("other") or ():
            own = {**{k: p.get(k) for k in ("text", "quote", "why")}, **group}
            if group.get("has") not in ("no", "unclear") or not all(own.get(k) for k in ("text", "quote", "why")):
                raise ValueError(f"{path.name}: {layer}: {group.get('zones')}: needs `has` (no or unclear) and the line that says so")
            cite = "; ".join(str(own[k]) for k in ("text", "law") if own.get(k))
            zones.setdefault("other", []).extend(str(z) for z in group["zones"])
            other.update({str(z): Other(group["has"] == "no", cite, str(own["why"])) for z in group["zones"]})
        every = [z for zs in zones.values() for z in zs]
        if twice := sorted({z for z in every if every.count(z) > 1}):
            raise ValueError(f"{path.name}: {layer}: named twice: {', '.join(twice)}")
        if zones["held"] and not all(p.get(k) for k in ("text", "quote", "why")):
            raise ValueError(f"{path.name}: {layer} holds a zone without the line that says so")
        for zone in zones["open"]:
            if not all((p["open"][zone] or {}).get(k) for k in ("cite", "quote")):
                raise ValueError(f"{path.name}: {layer}: {zone} is open without the line that opens it")
        out[str(layer)] = Place(
            str(p["name"]), *(frozenset(zones[k]) for k in ("homes", "open", "held")),
            text=str(p.get("text") or ""), why=str(p.get("why") or ""), day=str(p.get("from") or ""),
            ruling=str(p.get("ruling") or CALL), other=other,
        )
    return out


def _said(place: Place, zone: str, where: str) -> str:
    """The flag's words for ground in ``zone``, which fails; ``where`` says how much of the lot."""
    if at := place.other.get(zone):
        if at.sure:
            return f"{SPLIT} isn't available here: {at.why}, and {where}. {CONDOS} ({at.cite}; {HOMES_CALL})"
        return (f"The city's code does not show that the fast split into four for-sale lots is available here: {at.why}, "
                f"and {where}. Unless the city says it is, the homes could only be sold as condos, not one by one with "
                f"their land ({at.cite}; {HOMES_CALL})")
    when = f" from {place.day}" if place.day else ""
    return f"{SPLIT} isn't available here{when}: {place.why}, and {where}. {CONDOS} ({place.text}; {place.ruling})"


def _unread(what: str, place: Place | None) -> str:
    return (f"{SPLIT} may not be available here: {what}. If it is not, the homes could only be sold as condos "
            f"({place.ruling if place else CALL})")


Pieces = Callable[[Iterable[str]], Mapping[str, Mapping[str, float] | None]]


def run(frame: Any, rules: Mapping[str, Place], pieces: Pieces | None = None) -> tuple[Any, Found]:
    """The assign ``frame`` with every lot that cannot have the fast split held, and those.

    ``pieces`` (:func:`zone_pieces`) answers, for the lots it is handed, each one that lies in
    more than one zone: zone -> square feet outside its own, or None where the maps could not
    be read. Without it only a lot's own zone is asked.
    """
    if not len(frame):
        return frame, Found([], [], [])
    holds: dict[str, str] = {}
    unread: set[str] = set()
    partly: set[str] = set()
    by_zone: dict[str, int] = {}
    ask: dict[str, tuple[Place, str, bool]] = {}
    seen: dict[str, tuple[str, str, bool]] = {}
    live = frame[frame["colour"] != "red"]
    for tlid, layer, zone, colour in zip(live["TLID"], live["layer_id"], live["zone"], live["colour"], strict=True):
        t = str(tlid).rstrip()
        green = colour == "green" or (t in seen and seen[t][2])
        seen[t] = (str(layer), str(zone), green)
    for t, (layer, zone, green) in seen.items():
        place = rules.get(layer)
        fails = place.fails(zone) if place is not None else None
        if fails:
            holds[t] = _said(place, zone, f"this lot is zoned {zone}")
            by_zone[f"{layer}/{zone}"] = by_zone.get(f"{layer}/{zone}", 0) + 1
        elif fails is None:
            if green:
                holds[t] = _unread(f"nobody has read whether this lot's zone ({zone}) has it", place)
                unread.add(t)
        else:
            ask[t] = (place, zone, green)
    for t, got in (pieces(ask) if pieces is not None and ask else {}).items():
        place, zone, green = ask[t]
        if got is None:
            if green:
                holds[t] = _unread("part of this lot is in another zone, and the zoning maps could not say which", place)
                unread.add(t)
            continue
        out = {z: ft for z, ft in got.items() if ft >= PIECE_MIN_SQFT and place.fails(z) is not False}
        known = {z: ft for z, ft in out.items() if place.fails(z)}
        if known:
            z = max(known, key=lambda k: (known[k], k))
            holds[t] = _said(place, z, f"about {known[z]:,.0f} sq ft of this lot is zoned {z}")
            partly.add(t)
            by_zone[f"{place.name}: {zone} partly {z}"] = by_zone.get(f"{place.name}: {zone} partly {z}", 0) + 1
        elif out and green:
            z = max(out, key=lambda k: (out[k], k))
            holds[t] = _unread(f"about {out[z]:,.0f} sq ft of this lot is zoned {z}, and nobody has read whether that zone has it", place)
            unread.add(t)
    frame, lots = hold_lots(frame, holds, FLAG, REASON)
    return frame, Found(lots, sorted(partly & set(lots)), sorted(unread & set(lots)), dict(sorted(by_zone.items())))


def zone_pieces(quadfit_dir: Path, corpus: Callable[[], Mapping[str, Any]]) -> Pieces:
    """:func:`run`'s ``pieces``, off the lot shapes and the zoning maps in ``quadfit_dir``.

    A lot is asked where its table row says it is split, or where its main zone leaves room
    for a piece of :data:`PIECE_MIN_SQFT`. ``corpus`` loads the rules files, which spell the
    maps' codes; it is called only where there is a lot to ask.
    """

    def read(tlids: Iterable[str]) -> Mapping[str, Mapping[str, float] | None]:
        import pyarrow.parquet as pq

        from flats.encode.port_quadfit import QUADFIT_RULES
        from flats.geom.split_zone import zoning_layers
        from flats.ingest.quadfit import with_split_zones

        need, path = set(tlids), quadfit_dir / LOTS
        names = set(pq.read_schema(path).names) if path.is_file() else set()
        if not {"TLID", "jurisdiction", "zone", "zone_frac", "split_zone", "wkb"} <= names:
            return {}
        import shapely

        keys = pq.read_table(path, columns=["TLID", "zone_frac", "split_zone"])
        at = [
            i for i, (t, frac, split) in enumerate(zip(*(keys[c].to_pylist() for c in keys.column_names), strict=True))
            if str(t).rstrip() in need and (split or frac is None or frac < 1)
        ]
        if not at:
            return {}
        rows = []
        for r in pq.read_table(path, columns=["TLID", "jurisdiction", "zone", "zone_frac", "split_zone", "wkb"]).take(at).to_pylist():
            area = shapely.from_wkb(r["wkb"]).area if r["wkb"] else None
            left = None if area is None or r["zone_frac"] is None else area * (1 - float(r["zone_frac"]))
            if r["split_zone"] or left is None or left >= PIECE_MIN_SQFT:
                rows.append({**r, "lot_wkb": r["wkb"], "split_zone": True})
        if not rows:
            return {}
        with_split_zones(rows, quadfit_dir, corpus())
        maps = zoning_layers(QUADFIT_RULES)
        got: dict[str, Mapping[str, float] | None] = {}
        for r in rows:
            split = decode(r.get(ROW_KEY))
            mapped = r["lot_wkb"] and (quadfit_dir / f"s1_zoning_{maps.get(str(r['jurisdiction']))}.parquet").is_file()
            read_ = mapped and (split.pieces or not split.unresolved)
            got[str(r["TLID"]).rstrip()] = {p.zone: p.sqft for p in split.pieces} if read_ else None
        return got

    return read
