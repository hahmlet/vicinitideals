"""Which supplier a pasted link belongs to: each supplier's website domains (Steph 2026-12-31).

A supplier document's ``website`` is its domains, comma separated ("homedepot.com, hd.com").
Where the field was never set, a few known suppliers start with their own domain; a value that
was set, blank included, always wins. Links are only read as text, never fetched.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

#: Domains Steph gave for the suppliers on the list, by name without case, spaces, dots or hyphens.
DEFAULTS = {
    "homedepot": "homedepot.com",
    "thehomedepot": "homedepot.com",
    "hd": "homedepot.com",  # how the list writes it
    "mcmaster": "mcmaster.com",
    "mcmastercarr": "mcmaster.com",
    "supplyhouse": "supplyhouse.com",
    "supplyhousecom": "supplyhouse.com",
    "uline": "uline.com",
    "contractfurnishingsmart": "cfmfloors.com",
    "cfm": "cfmfloors.com",
    "cfmfloors": "cfmfloors.com",
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = re.compile(rf"(?:{_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{1,59}})")


def host_of(text: str) -> str | None:
    """The domain in an address, with or without https://; None when it is not a web address."""
    s = (text or "").strip()
    if not s or re.search(r"[\s\\]", s):
        return None
    if not re.match(r"[a-z][a-z0-9+.-]*://", s, re.I):
        s = "https://" + s.removeprefix("//")
    try:
        parts = urlsplit(s)
        host, _ = parts.hostname or "", parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc:
        return None
    host = host.removesuffix(".").removeprefix("www.")
    return host if len(host) <= 253 and _DOMAIN.fullmatch(host) else None


def read_website(text: str) -> tuple[list[str], str | None]:
    """The domains typed in a Website field, and the first part that is not one."""
    out: list[str] = []
    for part in re.split(r"[,;\s]+", text.strip()):
        if not part:
            continue
        host = host_of(part)
        if host is None:
            return [], part
        if host not in out:
            out.append(host)
    return out, None


def domains_of(supplier: dict) -> list[str]:
    """A supplier's domains: its own, or the known one while the field was never set."""
    own = supplier.get("website")
    if own is not None:
        return read_website(str(own))[0]
    known = DEFAULTS.get(re.sub(r"[\s.\-]", "", str(supplier.get("name") or "")).lower())
    return [known] if known else []


def taken_by(domains: list[str], suppliers: list[dict], but: str | None = None) -> tuple[str, dict] | None:
    """The first of these domains that another supplier already has, and that supplier."""
    for d in domains:
        for s in suppliers:
            if s.get("id") != but and d in domains_of(s):
                return d, s
    return None


def supplier_for(link: str, suppliers: list[dict]) -> str | None:
    """The id of the supplier whose domain a link is on, or a subdomain of; the closest match wins.

    None when no supplier matches, or when two fit equally well.
    """
    host = host_of(link)
    if host is None:
        return None
    fits = [(len(d), s.get("id")) for s in suppliers for d in domains_of(s) if host == d or host.endswith("." + d)]
    best = {sid for n, sid in fits if n == max(n for n, _ in fits)}
    return best.pop() if len(best) == 1 else None
