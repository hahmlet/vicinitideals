"""Where code text comes from, and whether that source can back a signature.

Two questions this answers, and they are not the same question.

**Can we get the text at all?** Half the codifiers serving Oregon municipal
code refuse a plain HTTP client. Code Publishing and eCode360 return 403 to
anything that does not look like a browser; Municode returns an empty shell and
renders in JavaScript. A fetcher that gives up on a 403 silently narrows the
project to the jurisdictions that happen to publish PDFs, which is a coverage
decision nobody made. So there is a ladder: cheapest first, browser
impersonation after, and a named failure at the end rather than a shrug.

**Should we believe it?** A citation is a promise that a human can go read the
same words. That promise is only as good as the host. A city's own site and its
contracted codifier publish the ordinance; a commercial aggregator publishes
*its reading* of the ordinance, which is a secondary source no matter how
accurate it usually is. Quadfit cited one of these for West Linn's standards.
Nothing here deletes such a document — it is still a lead — but it may not
stand behind a verified value, because signing it would mean a reviewer
certified the code by reading someone's summary of it.

Unknown hosts are `unknown`, not `official`. A host earns official status by
being named here, which is a one-line change somebody makes deliberately.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, replace
from typing import Sequence

#: Impersonation targets, cheapest first. The plain client covers most PDFs and
#: every well-behaved site; the rest exist because specific hosts reject
#: specific fingerprints. Code Publishing takes chrome124 and refuses chrome131,
#: which is not a fact anybody could have reasoned out — it was measured.
STRATEGIES: tuple[str, ...] = ("plain", "chrome124", "chrome", "safari17_0", "firefox133")

#: Sent with impersonated requests. A referer from the same host is what
#: separates a browser from a scraper on several of these platforms.
BROWSER_HEADERS = {"Accept-Language": "en-US,en;q=0.9"}

TIMEOUT = 60.0


class Authority(str, enum.Enum):
    """How close this source is to the ordinance itself."""

    #: The jurisdiction's own site, its contracted codifier, or the state.
    #: These publish the adopted text.
    official = "official"
    #: A third party restating the code. Useful for finding things, never
    #: sufficient to certify one.
    aggregator = "aggregator"
    #: Not classified. Treated as an aggregator for trust purposes, because
    #: assuming otherwise is how a summary becomes a citation.
    unknown = "unknown"

    @property
    def may_verify(self) -> bool:
        """Whether a reviewer may sign a value citing this source."""
        return self is Authority.official


#: Registrable domains that publish adopted municipal or state code. Codifiers
#: are here because a city contracting Municode is publishing through Municode
#: — the text on those hosts is the ordinance, not a description of it.
OFFICIAL: frozenset[str] = frozenset(
    {
        # Oregon jurisdictions
        "portland.gov",
        "portlandoregon.gov",
        "greshamoregon.gov",
        "multco.us",
        "clackamas.us",
        # Washington County's own land-use site: its eleven community plans.
        "washingtoncountyor.gov",
        "happyvalleyor.gov",
        "ci.oswego.or.us",
        "cityoffairview-or.gov",
        "troutdaleoregon.gov",
        "oregonmetro.gov",  # Metro, the regional government (Metro Code 3.08)
        "ci.wood-village.or.us",  # redirects to woodvillageor.gov
        "woodvillageor.gov",
        "milwaukieoregon.gov",
        "orcity.org",
        "westlinnoregon.gov",
        "wilsonvilleoregon.gov",
        "tualatinoregon.gov",
        # Cornelius's own site: its Public Works Standards, which CMC 18.143
        # sends access spacing to (FOLLOWUPS 169).
        "corneliusor.gov",
        "ci.gladstone.or.us",
        # Molalla's own site: its 2018 TSP (Ord. 2018-14), whose Figure 8 classes the
        # streets (duet-leads-fetch).
        "cityofmolalla.com",
        # Estacada's own site: its 2024 TSP (Ord. 2023-007), whose Figure 12
        # classes the streets EMC 16.116.030 spaces driveways by.
        "cityofestacada.org",
        # Canby's own site: its 2026 TSP, whose Figure 18 classes the streets
        # CMC 16.10.070(B)(9)(g) spaces driveways by.
        "canbyoregon.gov",
        # Sherwood's own site: its 2014 TSP (Ord. 2014-012), whose Figure 17
        # SZCDC 16.106.020 A classes streets by, and Ordinance 2022-004.
        "sherwoodoregon.gov",
        # Sandy's own site: its 2023 TSP, whose Table 4 prints the right-of-way
        # widths SDC 17.84.50 F.7.f dedicates to (lane dedicate-sandy-glad).
        "ci.sandy.or.us",
        # Forest Grove's own site: its ordinances (2014-03, the TSP whose
        # classes FGDC 17.8.610 E.1.a dedicates by; 2022-01, which folded R-10
        # into R-7; 2022-05; 2025-02), lane forest-grove-streets.
        "forestgrove-or.gov",
        # Not rivergroveoregon.gov, which was guessed here and resolves
        # nowhere. Thirty Rivergrove and Wood Village values were reading as
        # unknown-authority for that reason alone — a typo in this set is
        # indistinguishable, from every other module, from a city that
        # publishes nothing.
        "cityofrivergrove.org",
        # Clackamas Fire District #1, a special district and the fire code
        # official across most of Clackamas County. Its Applications Guide is
        # the issuing fire marshal's own statement of what the OFC requires
        # of a site plan (FOLLOWUPS 28; the 2025-code edition since
        # FOLLOWUPS 212).
        "clackamasfire.com",
        # Tualatin Valley Fire & Rescue, a rural fire protection district and
        # the fire code official across most of Washington County and the
        # Clackamas cities it serves (West Linn, Wilsonville, Tualatin). Its
        # guide for houses and townhouses is its own statement of what the
        # 2025 OFC requires of them (FOLLOWUPS 212).
        "tvfr.com",
        # Canby Fire District, the fire code official for Canby. Its own host
        # on the shared special-district platform (the platform as a whole is
        # many districts, so only this host is named). Its Conditions of
        # Construction states the district's dead-end length (FOLLOWUPS 168).
        "cfpd.specialdistrict.org",
        # Clean Water Services, the Washington County sewer and stormwater
        # district. Its Board adopts the Design and Construction Standards by
        # Resolution and Order (R&O 26-25, effective 2026-11-01); Chapters 1 and
        # 3 are its own statement of the stream and wetland corridor (FOLLOWUPS
        # 237; until then the Internet Archive's copy of R&O 19-22).
        "cleanwaterservices.org",
        # State
        "oregonlegislature.gov",
        "sos.state.or.us",
        "oregon.gov",
        # Codifiers publishing on a jurisdiction's behalf
        "codepublishing.com",
        "municode.com",
        "ecode360.com",
        "amlegal.com",
        "qcode.us",
        "sterlingcodifiers.com",
        "generalcode.com",
        # The .codes-TLD codifier platform (woodvillage.municipal.codes et al.)
        # — the city's contracted publisher, found via the redirect notice on
        # its old codepublishing.com index. Distinct from municipalcodes.com,
        # the aggregator below.
        "municipal.codes",
        # CivicPlus Municipal Code Online, the codifier Estacada publishes its
        # code on (estacada.municipalcodeonline.com).
        "municipalcodeonline.com",
    }
)

#: Third parties that restate code. Not banned — just not evidence.
AGGREGATOR: frozenset[str] = frozenset(
    {
        "zoneomics.com",
        "zoninghub.com",
        "municipalcodes.com",
        "law.justia.com",
        "casetext.com",
    }
)


def host_of(url: str) -> str:
    """The bare host of a URL, lowercased, without port or credentials."""
    rest = url.split("://", 1)[-1]
    host = rest.split("/", 1)[0].split("@")[-1].split(":", 1)[0].lower()
    return host[4:] if host.startswith("www.") else host


def _registrable(host: str) -> list[str]:
    """Candidate parent domains, longest first — ``library.municode.com`` matches ``municode.com``."""
    parts = host.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


#: Publishers whose reader-facing URL and whose fetchable URL are different
#: strings for the same text, with no key in common. Municode's library page is
#: ``library.municode.com/...?nodeId=CH3ZODI`` and the document that actually
#: downloads is ``api.municode.com/PublicationPdfDownload/1813``; nothing in
#: either names the other. Two URLs from here are not comparable, and guessing
#: that they differ would report every correctly-declared Municode chapter as
#: a chapter nobody fetched.
OPAQUE: frozenset[str] = frozenset({"municode.com"})


def document_key(url: str) -> tuple[str, str] | None:
    """A key two URLs share when they serve the same document, or ``None``.

    Comparing citation URLs to declared ones by string equality answers the
    wrong question. A value cites the address a person opens; ``code:`` declares
    the address a fetcher can read, and for eCode360 those are
    ``ecode360.com/43076426`` and ``ecode360.com/print/LA4508?guid=43076426`` —
    the same node, reached two ways.

    ``None`` means "cannot tell", which callers must treat as *declared*. The
    cost of a false "you never fetched this" is somebody re-declaring a chapter
    that is already in the store; the cost of a false silence is one gap going
    unreported, and only the first wastes an afternoon on a document that was
    never missing.
    """
    host = host_of(url)
    domains = _registrable(host)
    if any(d in OPAQUE for d in domains):
        return None
    path = url.split("://", 1)[-1].split("/", 1)[-1] if "/" in url.split("://", 1)[-1] else ""
    if "ecode360.com" in domains:
        # The node id, wherever it is: a `guid` query on the print endpoint, a
        # bare path segment for the reader. The code id (LA4508) is a number
        # too, so the query is read by name rather than by position.
        guid = re.search(r"guid=(\d+)", path) or re.search(r"(?:^|/)(\d{5,})", path)
        return ("ecode360.com", guid.group(1)) if guid else None
    return (domains[-1], path.rstrip("/").lower()) if path.rstrip("/") else None


def authority_for(url: str) -> Authority:
    """How much a value citing this URL may claim."""
    for domain in _registrable(host_of(url)):
        if domain in OFFICIAL:
            return Authority.official
        if domain in AGGREGATOR:
            return Authority.aggregator
    return Authority.unknown


@dataclass(frozen=True, slots=True)
class Fetched:
    """Bytes off the wire, and what it took to get them."""

    content: bytes
    strategy: str
    status: int
    authority: Authority

    @property
    def impersonated(self) -> bool:
        return self.strategy != "plain"


class FetchFailed(RuntimeError):
    """Every strategy was tried and none returned the document.

    ``attempts`` carries what each one got — an HTTP status, or the name of the
    exception that ended it. A caller deciding what to do next needs that: a
    404 means the URL is wrong, a 403 means the fetcher is, and they are
    opposite problems that look identical in a log line.
    """

    def __init__(self, message: str, attempts: Sequence[tuple[str, int | str]] = ()) -> None:
        super().__init__(message)
        self.attempts: tuple[tuple[str, int | str], ...] = tuple(attempts)

    @property
    def statuses(self) -> tuple[int, ...]:
        return tuple(code for _, code in self.attempts if isinstance(code, int))


def _plain(url: str) -> tuple[bytes, int]:
    import httpx

    response = httpx.get(url, follow_redirects=True, timeout=TIMEOUT, headers=BROWSER_HEADERS)
    return response.content, response.status_code


def _impersonated(url: str, target: str) -> tuple[bytes, int]:
    from curl_cffi import requests as curl

    headers = dict(BROWSER_HEADERS)
    headers["Referer"] = f"https://{host_of(url)}/"
    response = curl.get(url, impersonate=target, timeout=TIMEOUT, headers=headers)
    return response.content, response.status_code


def _indirect(url: str, content: bytes) -> str | None:
    """The real address, when the body that came back was one."""
    from flats.provenance.municode import resolve

    return resolve(url, content)


def fetch(url: str, *, strategies: Sequence[str] = STRATEGIES) -> Fetched:
    """Try each strategy in turn, returning the first that actually answers.

    A 403 is not an answer, and neither is an exception. The ladder exists
    because the alternative — treating a blocked host as an unavailable one —
    quietly restricts the project to jurisdictions with friendly web servers,
    and that would look like a coverage gap rather than a fetching bug.
    """
    problems: list[str] = []
    attempts: list[tuple[str, int | str]] = []
    for target in strategies:
        try:
            content, status = (
                _plain(url) if target == "plain" else _impersonated(url, target)
            )
        except Exception as exc:  # noqa: BLE001 — any transport failure is one more strategy down
            problems.append(f"{target}: {type(exc).__name__}")
            attempts.append((target, type(exc).__name__))
            continue
        if status == 200 and content:
            hop = _indirect(url, content)
            if hop:
                # One host answers a document request with the document's
                # address: Municode's publication endpoint returns a signed
                # blob URL that expires in minutes. Declaring the signed URL
                # would produce a citation that stops working before anybody
                # follows it, so the stable endpoint is what a rule file holds
                # and the hop happens here, once, for every caller.
                # Authority stays with the URL a rule file declares. The blob
                # host is Municode's own storage under a signature; judging the
                # hop would demote an official document to `unknown` and block
                # every value citing it from ever being signed.
                return replace(fetch(hop, strategies=strategies), authority=authority_for(url))
            return Fetched(content, target, status, authority_for(url))
        problems.append(f"{target}: HTTP {status}")
        attempts.append((target, status))
    raise FetchFailed(f"{url} — every strategy refused ({'; '.join(problems)})", attempts)


__all__ = [
    "AGGREGATOR",
    "OFFICIAL",
    "STRATEGIES",
    "Authority",
    "FetchFailed",
    "Fetched",
    "authority_for",
    "fetch",
    "host_of",
]
