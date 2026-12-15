"""A property's site address from the tax lot number its OM prints (FOLLOWUPS 268).

Some OMs give no street address -- "Bailey Hill Road between West 18th Avenue
& Village Avenue" -- but print the tax lot (map-taxlot) number. Steph 12-14:
pull the real address from county records.

There is no statewide tax-lot service that can be searched (the Forestry
layer covers all 36 counties but is display-only), so this asks, at once:

- Lane County's address points (one per unit, by map-taxlot),
- Marion County's parcels (a SITUS field, by taxlot),
- the Water Resources Department's tax lots, which carry a site address for
  13 counties: Baker, Benton, Clackamas, Curry, Grant, Harney, Jackson,
  Jefferson, Klamath, Lake, Lincoln, Tillamook and Wheeler.

Other counties are added here as OMs from them arrive. A map-taxlot number
is geographic (township, range, section, quarter, lot), so one number does
not name two lots; the first service that knows it answers.

A complex can have many addresses (Churchill Village: 127 unit points on three
streets). The one chosen is on the street the OM names, the most common house
number there; failing that, the most common overall.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

GetJson = Callable[[str, dict[str, str]], Awaitable[dict[str, Any] | None]]

LANE = ("Lane", "https://lcmaps.lanecounty.org/arcgis/rest/services/LaneCountyMaps/AddressParcel/MapServer/0/query")
MARION = ("Marion", "https://gis.co.marion.or.us/arcgis/rest/services/Public/Parcels/MapServer/0/query")
OWRD = ("OWRD tax lots",
        "https://gis.wrd.state.or.us/server/rest/services/tax/Tax_Lots_Public_View_WGS84/FeatureServer/2/query")

_UNIT = re.compile(r"\s+(APT|UNIT|STE|SUITE|BLDG|#)\s*\S*$", re.IGNORECASE)
_SAFE = re.compile(r"^[A-Za-z0-9-]{4,40}$")


def taxlot_key(printed: str) -> str:
    """The number as the services store it: no spaces or dashes, upper case."""
    return re.sub(r"[\s\-.]", "", printed or "").upper()


def _params(where: str, fields: str) -> dict[str, str]:
    return {"where": where, "outFields": fields, "returnGeometry": "false", "f": "json"}


def _rows(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [f.get("attributes") or {} for f in (payload or {}).get("features") or []]


async def _lane(get: GetJson, key: str, _printed: str) -> list[str]:
    rows = _rows(await get(LANE[1], _params(
        f"maptaxlot='{key}'", "concat_address,city_name,five_digit_zip_code")))
    out = []
    for r in rows:
        street = _UNIT.sub("", str(r.get("concat_address") or "")).strip()
        if street:
            out.append(f"{street}, {r.get('city_name') or ''}, OR {r.get('five_digit_zip_code') or ''}".strip())
    return out


async def _marion(get: GetJson, key: str, _printed: str) -> list[str]:
    rows = _rows(await get(MARION[1], _params(f"TAXLOT='{key}'", "SITUS,SITUSCSZ")))
    return [f"{r['SITUS']}, {r.get('SITUSCSZ') or ''}".strip(", ")
            for r in rows if str(r.get("SITUS") or "").strip()]


async def _owrd(get: GetJson, key: str, printed: str) -> list[str]:
    # Counties store the number their own way (Lincoln keeps its dashes).
    keys = sorted({key, printed.strip().upper()})
    where = " OR ".join(f"maptaxlot='{k}'" for k in keys if _SAFE.match(k))
    if not where:
        return []
    rows = _rows(await get(OWRD[1], _params(where, "site_address,site_citystatezip")))
    return [f"{r['site_address']}, {r.get('site_citystatezip') or ''}".strip(", ")
            for r in rows if str(r.get("site_address") or "").strip() not in ("", "0")]


ADAPTERS: tuple[tuple[str, Callable[[GetJson, str, str], Awaitable[list[str]]]], ...] = (
    (LANE[0], _lane), (MARION[0], _marion), (OWRD[0], _owrd),
)


def pick(addresses: Sequence[str], om_text: str) -> str | None:
    """The address to use: on the street the OM names first, the most common
    house number there; failing any named street, the most common overall."""
    if not addresses:
        return None
    text = (om_text or "").upper()
    generic = {"ROAD", "AVENUE", "STREET", "WEST", "EAST", "NORTH", "SOUTH", "AVE", "STREET"}

    def first_mention(a: str) -> int | None:
        street = re.sub(r"^\d+\S*\s+", "", a.split(",")[0]).upper()
        spots = [m.start() for w in re.findall(r"[A-Z0-9]+", street)
                 if len(w) > 2 and w not in generic and (m := re.search(rf"\b{w}\b", text))]
        return min(spots) if spots else None

    counts = Counter(addresses)
    named = [(first_mention(a), -n, a) for a, n in counts.items()]
    named = [t for t in named if t[0] is not None]
    if named:
        return min(named)[2]
    return counts.most_common(1)[0][0]


async def http_get_json(url: str, params: dict[str, str]) -> dict[str, Any] | None:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) and "error" not in data else None
    except Exception:
        return None


async def site_address(
    printed_taxlot: str, om_text: str = "", *, get: GetJson = http_get_json,
) -> tuple[str, str] | None:
    """(address, which records) for a printed tax lot number, or None."""
    key = taxlot_key(printed_taxlot)
    if not _SAFE.match(key):
        return None
    found = await asyncio.gather(*(fn(get, key, printed_taxlot) for _n, fn in ADAPTERS),
                                 return_exceptions=True)
    for (name, _fn), addresses in zip(ADAPTERS, found):
        if isinstance(addresses, list) and addresses:
            chosen = pick(addresses, om_text)
            if chosen:
                return chosen, name
    return None
