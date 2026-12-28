"""A lot RED only on a roof, porch or wall-offset rule the city must waive on request.

Oregon's SB 1537 makes a city grant a housing project the design exceptions it lists,
until 2032 (``flats/config/state_waiver.yaml``, FOLLOWUPS 557). Steph, 2026-12-27:
"Red with a flag". So the lot stays RED and says what fails, that the city must waive
it when asked, and that asking costs a request. **No colour comes from this**, and it
reads only what the assign row holds, so it needs no re-screen.

A lot is flagged when one of the building's two forms misses nothing but such rules, the
lot is inside a city the law reaches, and it is small enough for four homes to make the
density the law asks. Any other miss on that form means no flag; so does a lot whose
area is unknown. The conditions nothing here can check are named in the flag's words.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "state_waiver.yaml"

FLAG = "STATE-WAIVER"
FLAG_UNCLEAR = "STATE-WAIVER-UNCLEAR"
STATE_WAIVER_ROOF = "STATE_WAIVER_ROOF"
STATE_WAIVER_PORCH = "STATE_WAIVER_PORCH"
STATE_WAIVER_OFFSET = "STATE_WAIVER_OFFSET"
STATE_WAIVER_SEVERAL = "STATE_WAIVER_SEVERAL"
STATE_WAIVER_UNCLEAR = "STATE_WAIVER_UNCLEAR"
#: Every reason a flag here can carry (its words: ``ui_flats._REASON_WORDS``).
REASONS = (STATE_WAIVER_ROOF, STATE_WAIVER_PORCH, STATE_WAIVER_OFFSET, STATE_WAIVER_SEVERAL, STATE_WAIVER_UNCLEAR)
_BY_KIND = {"roof": STATE_WAIVER_ROOF, "porch": STATE_WAIVER_PORCH, "offset": STATE_WAIVER_OFFSET}

HOMES = 4
SQFT_PER_ACRE = 43_560
#: What each check asks, in words, from the limit the row holds.
_ASKS = {
    "roof_pitch": "a roof slope of at least {:g} in 12 (ours is flat)",
    "front_porch_gap_ft": "a front porch within {:g} ft of the street line (ours has none)",
    "front_porch_sqft": "a front porch of at least {:g} sq ft (ours has none)",
    "front_porch_depth_ft": "a front porch at least {:g} ft deep (ours has none)",
    "townhouse_offset": "the front wall to step at least {:g} ft every two homes (ours is straight)",
}
_FORMS = {"apartment": "the building as an apartment on one lot", "townhomes": "the building as four townhouse lots"}


@dataclass(frozen=True)
class Rules:
    """``flats/config/state_waiver.yaml``, checked."""

    ends: date
    kinds: Mapping[str, str]
    largest_sqft: Mapping[str, float]  # a reached city -> the most ground four homes may stand on
    exempt: frozenset[str]
    fees: Mapping[str, float]
    unclear: tuple[Mapping[str, Any], ...]
    #: The most of a window share a city must give up on request, and the least of the
    #: wall that must stay window (:mod:`flats.ingest.window_check`).
    windows: tuple[float, float] = (0.0, 1.0)

    def unclear_why(self, place: str, zone: Any, checks: Iterable[str]) -> str | None:
        for u in self.unclear:
            if u["jurisdiction"] == place and str(zone) in u["zones"] and set(checks) & set(u["checks"]):
                return str(u["why"])
        return None


def load_rules(path: Path = CONFIG) -> Rules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    kinds = {check: spec["kind"] for check, spec in raw["checks"].items()}
    if unknown := {c for c, k in kinds.items() if k not in _BY_KIND or c not in _ASKS}:
        raise ValueError(f"{path.name}: no words for {sorted(unknown)}")
    if both := set(raw["cities"]) & set(raw["exempt"]):
        raise ValueError(f"{path.name}: both reached and exempt: {sorted(both)}")
    if not isinstance(raw["ends"], date):
        raise ValueError(f"{path.name}: `ends` is not a date")
    largest = {k: SQFT_PER_ACRE * HOMES / v for k, v in raw["homes_per_net_acre"].items()}
    return Rules(
        raw["ends"], kinds, {city: largest[size] for city, size in raw["cities"].items()},
        frozenset(raw["exempt"]), raw["fees"], tuple(raw["unclear"]),
        (float(raw["windows"]["most"]), float(raw["windows"]["floor"])),
    )


@dataclass(frozen=True)
class Answer:
    code: str
    by: str
    said: str  # the flag's own words


def _views(row: Mapping[str, Any]) -> list[tuple[str | None, list[dict[str, Any]], list[dict[str, Any]]]]:
    """Each form of the building with every miss it stands on, and its open questions. A miss on the row that no
    form holds was put there for the whole lot (its use, its owner, a cemetery), so it
    counts against each of them."""
    top, held, flags = (json.loads(t) if isinstance(t := row.get(c), str) and t else None for c in ("binds", "forms", "flags"))
    top, held = top or [], held or {}
    forms = {k: v for k, v in held.items() if isinstance(v, dict) and v.get("colour")}
    if not forms:
        return [(None, top, flags or [])]
    of_a_form = {b["check"] for v in forms.values() for b in v.get("binds") or ()}
    lot = [b for b in top if b["check"] not in of_a_form]
    return [(name, [*(v.get("binds") or ()), *lot], v.get("flags") or []) for name, v in forms.items()]


def _open(flags: list[dict[str, Any]]) -> bool:
    """Whether these questions alone would hold the lot YELLOW."""
    from flats.score import flags as flag_plan

    return flag_plan.colour([], [flag_plan.Flag.from_json(f) for f in flags]) is not flag_plan.Colour.green


def answer(row: Mapping[str, Any], place: str | None, rules: Rules, on: date) -> Answer | None:
    """The flag for one RED assign ``row`` of a lot in ``place`` (its city's layer id), or
    None: another colour, another miss, a place the law does not reach, or too much ground."""
    if row.get("colour") != "red" or place is None or not _reached(row, place, rules, on):
        return None
    only = [
        (_open(flags), len(binds), form, binds) for form, binds, flags in _views(row)
        if binds and all(b["check"] in rules.kinds for b in binds)
    ]
    if not only:
        return None
    still_open, _, form, binds = min(only, key=lambda v: v[:2])
    checks = {b["check"]: b for b in binds}
    kinds = {rules.kinds[c] for c in checks}
    asks = " and ".join(_ASKS[c].format(float(b.get("threshold") or 0)) for c, b in checks.items())
    whose = f", with {_FORMS[form]}," if form in _FORMS else ""
    fails = f"The only thing that makes this lot red{whose} is a design rule: the code asks for {asks}."
    fee = _fee(place, rules)
    ask = (
        f"Asking takes a written request with the permit and a fee ({fee}), and the request must say why, such as cost or "
        f"delay. The lot is inside the city and small enough for the law. Not checked: that the homes add to the housing "
        f"there, that the rule is not there for safety or nature, and any protected ground on the lot. The law ends "
        f"{rules.ends:%B} {rules.ends.day}, {rules.ends.year}."
        + (" Even with the rule waived, the lot's other open questions would keep it from green." if still_open else "")
    )
    why = rules.unclear_why(place, row.get("zone"), checks)
    if why:
        return Answer(FLAG_UNCLEAR, STATE_WAIVER_UNCLEAR, f"{fails} Oregon law (SB 1537) makes a city waive most design rules "
                      f"on request, but whether it reaches this one is not settled: {why}. {ask}")
    by = _BY_KIND[next(iter(kinds))] if len(kinds) == 1 else STATE_WAIVER_SEVERAL
    return Answer(FLAG, by, f"{fails} Oregon law (SB 1537) says the city must waive it on request. {ask}")


def _reached(row: Mapping[str, Any], place: str | None, rules: Rules, on: date) -> bool:
    """Whether the law reaches four homes on this lot: a city it binds, on or before its
    last day, and little enough ground."""
    largest, area = rules.largest_sqft.get(place or ""), row.get("lot_sqft")
    return on < rules.ends and largest is not None and isinstance(area, int | float) and 0 < area <= largest


def window_words(row: Mapping[str, Any], place: str | None, rules: Rules, on: date, only_doors: bool = False,
                 building: str = "the building") -> str:
    """What to say of a lot in ``place`` held for its windows, that would have enough at
    the share the law makes a city allow; "" where the law does not reach it. The lot
    stays held (Steph, 2026-12-27). ``only_doors``: it has enough only with its doors
    counted toward the law's 12 percent "as window area". ``building``: which one has it."""
    if not _reached(row, place, rules, on):
        return ""
    most, floor = rules.windows
    if_doors = " if its doors count as window, which the law does not say" if only_doors else ""
    return (
        f"Oregon law (SB 1537) makes the city lower its window share on request, by up to {most:.0%} and to no less than "
        f"{floor:.0%} of the wall, and at that share {building} has enough{if_doors}. The lot stays yellow: asking takes a written "
        f"request with the permit and a fee ({_fee(place, rules)})"
    )


def _fee(place: str | None, rules: Rules) -> str:
    if place in rules.fees:
        return f"about ${rules.fees[place]:,.0f} in this city"
    return "about $3,600 in Portland; this city's fee was not read"


def places_of(lot_rows: Iterable[Mapping[str, Any]]) -> dict[str, str | None]:
    """TLID -> the layer of the city the lot is in, by the county's record (not whose
    zoning it carries). A number two counties share names no one place."""
    out: dict[str, str | None] = {}
    for row in lot_rows:
        tlid, place = str(row["tlid"]).rstrip(), row.get("jurisdiction")
        place = place if isinstance(place, str) else None
        out[tlid] = place if out.get(tlid, place) == place else None
    return out


def run(frame_: Any, places: Mapping[str, str | None], rules: Rules, on: date) -> tuple[Any, dict[str, Any]]:
    """The assign ``frame_`` with the flag on every lot it fits, its colours as they were,
    and the lots by reason. A lot with a design that is not RED needs no waiver."""
    import pandas as pd

    from flats.ingest.window_check import noted

    if not len(frame_):
        return frame_, {"lots": {}, "by_city": {}}
    keys = frame_["TLID"].map(lambda t: str(t).rstrip())
    reached = keys.map(lambda t: places.get(t) in rules.largest_sqft)
    red = frame_["colour"] == "red"
    standing = set(keys[~red])
    # Most REDs miss no such rule: they are passed over before a row is read.
    named = "|".join(f'"{check}"' for check in rules.kinds)
    said = [frame_[c].astype("string").str.contains(named).fillna(False) for c in ("binds", "forms") if c in frame_]
    reached &= pd.concat(said, axis=1).any(axis=1)
    notes: dict[str, dict[Any, tuple[str, str]]] = {FLAG: {}, FLAG_UNCLEAR: {}}
    lots: dict[str, set[str]] = {}
    cities: Counter[str] = Counter()
    columns = [c for c in ("colour", "zone", "lot_sqft", "binds", "forms", "flags") if c in frame_]
    for i in frame_.index[red & reached]:
        tlid = keys.at[i]
        if tlid in standing:
            continue
        got = answer({c: frame_.at[i, c] for c in columns}, places[tlid], rules, on)
        if got is None:
            continue
        notes[got.code][i] = (got.by, got.said)
        if not any(tlid in seen for seen in lots.values()):
            cities[str(places[tlid])] += 1
        lots.setdefault(got.by, set()).add(tlid)
    for code, found in notes.items():
        frame_ = noted(frame_, found, code)
    return frame_, {"lots": {by: sorted(t) for by, t in sorted(lots.items())}, "by_city": dict(sorted(cities.items()))}


__all__ = ["Answer", "FLAG", "FLAG_UNCLEAR", "REASONS", "Rules", "answer", "load_rules", "places_of", "run"]
