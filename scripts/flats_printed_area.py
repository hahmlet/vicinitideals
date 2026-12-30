"""Read a lot's printed sides off its county tax map, and the area they make.

Clackamas and Washington counties record no area for a lot they value by the lot,
so ``flats_recorded_area.py`` cannot compare it. Their tax maps print the length
of each side. This lays the page on the state plane by its lot numbers and lines,
looks beside each side of our outline for a printed length that agrees, and says
which lots have one on every side (FOLLOWUPS 542). A lot it cannot confirm is
printed to the screen: a person reads that one, and the area read goes into the
list with ``by eye``. Run it on the GREEN lots of a new run that neither list
holds, a TLID a line, then join its rows to ``flats/config/printed_area.csv``::

    python -I scripts/flats_printed_area.py --lots new.txt --maps <folder> --out rows.csv

It confirms, it does not find fault: 1,152 outlines stretched by a tenth were put
to it on 2026-12-30 and 12 passed. Public pages only: Metro's tax lot layer,
Clackamas County's tax map folder, ORMAP for Washington and Multnomah counties. A scanned page
has no text and gives nothing.
"""

from __future__ import annotations

import argparse
import collections
import csv
import ctypes
import itertools
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

METRO = "https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/Taxlots_(Public)/FeatureServer/3"
CLACKAMAS = "https://maps.clackamas.us/taxmap/03_{0}s{1}.pdf"
ORMAP = "https://ormap.net/Services/OrMap/api/assessormaps/3401.00{0}0{1}.00W{2}{3}--0000/map"
MULTNOMAH = "https://ormap.net/Services/OrMap/api/assessormaps/260{0}.00{1}0{2}.00{3}{4}{5}--0000/map"
AGENT = {"User-Agent": "taxlot-list-client"}
PAGE = 2000
NEAR = 9.0  # how far from its line a printed length may stand, points on the page
SKEW = 9.0  # and how far off the line's own slant, degrees


def _open(url: str, data: bytes | None = None) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, data, headers=AGENT), timeout=120) as r:
        return r.read()


def page_of(tlid: str) -> str:
    """The tax map a lot is on: ``2S108BB08000`` is on 2S108BB, and Multnomah
    County's ``1N1E24CB  -18100`` on 1N1E24CB."""
    return tlid.partition("-")[0].strip() if "-" in tlid else tlid[:7].strip()


def map_url(page: str) -> str:
    if page[3] in "EW":  # Multnomah writes 1N 1E 24CB
        return MULTNOMAH.format(page[0], page[1], page[2], page[3], page[4:6], (page[6:] + "00")[:2])
    if page[2] == "E":  # Clackamas writes 2 2E 18CD; Washington 2S 1 08BB
        return CLACKAMAS.format(page[0], page[1:].lower())
    return ORMAP.format(page[1], page[2], page[3:5], (page[5:] + "00")[:2])


def outlines(page: str) -> dict[str, Any]:
    """Every lot the region's layer draws on the page, state plane feet."""
    from shapely.geometry import Polygon

    out: dict[str, Any] = {}
    start = 0
    while True:
        q = {
            "f": "json", "where": f"TLID LIKE '{page:<7}%'", "outFields": "TLID", "outSR": 2913,
            "orderByFields": "FID", "resultOffset": start, "resultRecordCount": PAGE,
        }
        got = json.loads(_open(f"{METRO}/query", urllib.parse.urlencode(q).encode()))
        if "error" in got:
            raise RuntimeError(f"{METRO}: {got['error']}")
        for f in got["features"]:
            shape = Polygon()
            for ring in (f.get("geometry") or {}).get("rings") or []:
                shape = shape.symmetric_difference(Polygon(ring).buffer(0))
            if not shape.is_empty:
                out[f["attributes"]["TLID"].rstrip()] = shape
        start += len(got["features"])
        if len(got["features"]) < PAGE:
            return out


# --- the page's text and lines ---------------------------------------------------


def _objects(page: Any) -> tuple[list[tuple], list[tuple[float, float]]]:
    """The page's text runs (words, matrix, bounds, height) and line ends."""
    import pypdfium2.raw as raw

    text_page = page.get_textpage()
    texts, ends = [], []
    for o in page.get_objects(max_depth=6):
        if o.type == raw.FPDF_PAGEOBJ_TEXT:
            n = raw.FPDFTextObj_GetText(o.raw, text_page.raw, None, 0)
            buffer = (ctypes.c_ushort * n)()
            raw.FPDFTextObj_GetText(o.raw, text_page.raw, buffer, n)
            said = bytes(buffer).decode("utf-16le", "replace").rstrip("\0")
            if said.strip():
                m, size = o.get_matrix().get(), ctypes.c_float()
                raw.FPDFTextObj_GetFontSize(o.raw, size)
                texts.append((said, m, o.get_bounds(), size.value * math.hypot(m[0], m[1])))
        elif o.type == raw.FPDF_PAGEOBJ_PATH:
            m, x, y = o.get_matrix().get(), ctypes.c_float(), ctypes.c_float()
            for i in range(raw.FPDFPath_CountSegments(o.raw)):
                raw.FPDFPathSegment_GetPoint(raw.FPDFPath_GetPathSegment(o.raw, i), x, y)
                ends.append((m[0] * x.value + m[2] * y.value + m[4], m[1] * x.value + m[3] * y.value + m[5]))
    return texts, ends


def _words(texts: list[tuple]) -> list[tuple[str, tuple[float, float], float]]:
    """Letters joined into words where the next starts about where the last ends,
    at the same slant: (word, its middle, its slant in degrees)."""
    runs: list[dict[str, Any]] = []
    for said, m, box, high in texts:
        slant = math.degrees(math.atan2(m[1], m[0]))
        if runs:
            r = runs[-1]
            dx, dy = m[4] - r["at"][0], m[5] - r["at"][1]
            c, s = math.cos(math.radians(slant)), math.sin(math.radians(slant))
            along, off = dx * c + dy * s, abs(dy * c - dx * s)
            if (
                abs((slant - r["slant"] + 180) % 360 - 180) < 4 and abs(high - r["high"]) < 0.3
                and not r["said"].endswith((" ", "\n")) and off < 0.25 * high
                and -0.1 * high < along < 1.15 * high * max(1, r["last"])
            ):
                r["said"] += said
                r["boxes"].append(box)
                r["at"], r["last"] = (m[4], m[5]), len(said)
                continue
        runs.append({"said": said, "slant": slant, "high": high, "boxes": [box], "at": (m[4], m[5]), "last": len(said)})
    out = []
    for r in runs:
        b = np.array(r["boxes"])
        middle = ((b[:, 0].min() + b[:, 2].max()) / 2, (b[:, 1].min() + b[:, 3].max()) / 2)
        out.append((r["said"].strip(), middle, r["slant"]))
    return out


# --- the page laid on the ground -------------------------------------------------


def _turn(a: float) -> np.ndarray:
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def _fit(page: np.ndarray, ground: np.ndarray, k: float) -> tuple[float, np.ndarray]:
    """The turn and shift that lay ``page`` points on ``ground`` at ``k`` ft a point."""
    p, g = page.mean(0), ground.mean(0)
    a, b = page - p, ground - g
    th = math.atan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())
    return th, g - k * (_turn(th) @ p)


def _near(points: np.ndarray, at: np.ndarray, r: float) -> list[np.ndarray]:
    order = np.argsort(points[:, 0])
    xs = points[order, 0]
    out = []
    for q in at:
        some = order[np.searchsorted(xs, q[0] - r):np.searchsorted(xs, q[0] + r)]
        out.append(some[((points[some] - q) ** 2).sum(1) <= r * r])
    return out


def _match(
    lines: np.ndarray, corners: np.ndarray, k: float, th: float, off: np.ndarray, reach: float, cell: float
) -> tuple[int, float, np.ndarray] | None:
    """The one small shift most ``corners`` have a line end at, taken: how many
    corners share it, and the turn and shift with it in."""
    at = k * (lines @ _turn(th).T) + off
    hits = [(i, j) for i, js in enumerate(_near(at, corners, reach)) for j in js[:6000]]
    if len(hits) < 8:
        return None
    i, j = np.array(hits).T
    gap = at[j] - corners[i]
    (gx, gy), _ = collections.Counter(map(tuple, np.floor(gap / cell).astype(int))).most_common(1)[0]
    same = np.hypot(*(gap - (np.array([gx, gy]) + 0.5) * cell).T) < 1.1 * cell
    return len(set(i[same])), *_fit(lines[j[same]], corners[i[same]], k)


def lay(path: Path, lots: dict[str, Any]) -> tuple[list[tuple[str, tuple[float, float], float]], float] | None:
    """The page's words on the ground, and its feet to a point. None: not laid."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(path))
    texts, ends = _objects(doc[len(doc) - 1])
    words = _words(texts)
    said = re.search(r"""1\s*(?:inch is equal to|"\s*=)\s*(\d+)\s*(?:feet|')""", " ".join(w[0] for w in words))
    numbers = collections.defaultdict(list)
    for word, at, _ in words:
        if re.fullmatch(r"\d{1,5}", word):
            numbers[int(word)].append(at)
    pairs = [
        (at, (c.x, c.y)) for tlid, shape in lots.items() for c in [shape.representative_point()]
        for at in numbers.get(int(re.sub(r"\D", "", tlid[-5:]) or 0), [])
    ]
    if len(pairs) < 8 or not ends:
        return None
    page, ground = (np.array([p[i] for p in pairs], float) for i in (0, 1))
    best: tuple[int, int, np.ndarray] | None = None
    for degrees in (range(-4, 5), range(-180, 180, 3)):
        for scale in [int(said[1])] if said else [100, 200, 50, 400, 20, 30, 40]:
            for d in degrees:
                shift = ground - (page @ _turn(math.radians(d)).T) * scale / 72
                votes = _near(shift, shift, 40)
                i = max(range(len(votes)), key=lambda i: len(votes[i]))
                if best is None or len(votes[i]) > best[0]:
                    best = (len(votes[i]), scale, votes[i])
        if best[0] >= max(3, 0.35 * len(lots)):
            break
    k, use = best[1] / 72, best[2]
    if len(use) < 3:
        return None
    th, off = _fit(page[use], ground[use], k)
    # The lot numbers put it within some feet; the lines' own ends put it on the outlines.
    lines = np.unique(np.array(ends).round(1), axis=0)
    corners = np.unique(np.vstack([
        np.array(g.exterior.coords) for s in lots.values() for g in getattr(s, "geoms", [s])
    ]).round(1), axis=0)
    some = corners[np.random.default_rng(0).choice(len(corners), min(len(corners), 250), replace=False)]
    seen, top = th, 0
    for turn in [0.0, *(b + math.radians(d / 2) for b in (0.0, seen) for d in range(-6, 7))]:
        shift = np.median(ground[use] - k * (page[use] @ _turn(turn).T), axis=0)
        if (got := _match(lines, some, k, turn, shift, 80, 1.5)) and got[0] > top:
            top, th, off = got
        if top > 0.6 * len(some):
            break
    for reach, cell in ((6, 1.5), (3, 0.8), (1.5, 0.8)):
        if (got := _match(lines, corners, k, th, off, reach, cell)) is None:
            return None
        _, th, off = got
    at = k * (lines @ _turn(th).T) + off
    if np.mean([len(x) > 0 for x in _near(at, corners, 1.0)]) < 0.45:
        return None
    return [(w, tuple(k * (_turn(th) @ np.array(c)) + off), a + math.degrees(th)) for w, c, a in words], k


# --- each side of a lot against what is printed beside it ---------------------------


def length(word: str) -> float | None:
    """A printed length: ``125.40``, ``80'``, ``(163')``. A bare ``18`` is a lot number."""
    m = re.fullmatch(r"\(?(\d{1,4}(?:\.\d+)?)('?)\)?(?:\s*(?:calc|m|r|d|c))?\.?", word.replace("’", "'").strip(), re.I)
    return float(m[1]) if m and (m[2] or "." in m[1]) and float(m[1]) > 3 else None


def _sides(shape: Any) -> list[tuple[Any, bool]]:
    """The outline cut at its corners: (line, whether it curves)."""
    from shapely.geometry import LineString

    c = list(shape.exterior.coords)[:-1]
    c = [v for i, v in enumerate(c) if math.dist(v, c[i - 1]) > 0.3]
    n = len(c)
    far = [math.dist(c[i], c[(i + 1) % n]) for i in range(n)]
    at = [math.degrees(math.atan2(c[(i + 1) % n][1] - c[i][1], c[(i + 1) % n][0] - c[i][0])) for i in range(n)]
    bend = [(at[i] - at[i - 1] + 180) % 360 - 180 for i in range(n)]
    corners = [i for i in range(n) if abs(bend[i]) > 8 or ((far[i - 1] < 14) != (far[i] < 14) and abs(bend[i]) > 1.2)]
    if len(corners) < 3:
        corners = list(range(n))
    return [
        (LineString([c[i % n] for i in range(a, z + 1)]), sum(abs(bend[i % n]) for i in range(a + 1, z)) > 12 and z - a > 2)
        for a, z in itertools.pairwise([*corners, corners[0] + n])
    ]


def _slant(line: Any) -> float:
    (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def _beside(line: Any, lengths: list[tuple], k: float) -> list[tuple[float, float]]:
    """(length, how far along) of the lengths printed along ``line``."""
    from shapely.geometry import Point

    out = []
    for value, at, slant in lengths:
        p = Point(at)
        t = line.project(p)
        if line.distance(p) > NEAR * k or not 0 < t < line.length:
            continue
        a, b = line.interpolate(max(0, t - 2)), line.interpolate(min(line.length, t + 2))
        if abs((slant - math.degrees(math.atan2(b.y - a.y, b.x - a.x)) + 90) % 180 - 90) <= SKEW:
            out.append((round(value, 2), t))
    return out


def _said(line: Any, curve: bool, lengths: list[tuple], k: float) -> tuple[float, bool] | None:
    """The printed length that agrees with ``line``, and whether it stands on the
    line itself (one length or several end to end) or on another line of its row."""
    far = line.length
    near = max(1.0, 0.012 * far)
    beside = _beside(line, lengths, k)
    if hit := [v for v, _ in beside if abs(v - far) <= near]:
        return min(hit, key=lambda v: abs(v - far)), True
    parts = sorted({x for x in beside if x[0] < far}, key=lambda x: x[1])[:9]
    for n in (2, 3, 4):
        for some in itertools.combinations(parts, n):
            total = sum(v for v, _ in some)
            starts = [sum(v for v, _ in some[:i]) for i in range(n)]
            if abs(total - far) <= near and all(
                abs(t - s - v / 2) < 0.3 * v + 6 for (v, t), s in zip(some, starts, strict=True)
            ):
                return total, True
    if far < 25 or curve:
        return None
    a = math.radians(_slant(line))
    middle, best = line.interpolate(far / 2), None
    for value, at, slant in lengths:
        dx, dy = at[0] - middle.x, at[1] - middle.y
        along, off = abs(dx * math.cos(a) + dy * math.sin(a)), abs(dy * math.cos(a) - dx * math.sin(a))
        if (
            abs(value - far) <= near and abs((slant - math.degrees(a) + 90) % 180 - 90) < 6 and off < 900
            and along < (0.33 if off < 250 else 0.12) * far and (best is None or off < best[1])
        ):
            best = (value, off)
    return (best[0], False) if best else None


def judge(shape: Any, words: list[tuple], k: float) -> tuple[str, float] | None:
    """``every side`` or ``every side but one`` and the area the printed sides make;
    None where that is not shown."""
    shape = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
    x0, y0, x1, y1 = shape.buffer(260).bounds
    lengths = [
        (v, at, slant) for word, at, slant in words
        if x0 < at[0] < x1 and y0 < at[1] < y1 and (v := length(word)) is not None
    ]
    box = list(shape.minimum_rotated_rectangle.exterior.coords)
    base = math.degrees(math.atan2(box[1][1] - box[0][1], box[1][0] - box[0][0]))
    ways: tuple[list, list] = ([], [])  # the sides that run along the lot's box, and across it
    for line, curve in _sides(shape):
        if line.length >= 12 and not curve:
            ways[abs((_slant(line) - base + 90) % 180 - 90) >= 45].append((line.length, _said(line, curve, lengths, k)))
    every = [s for way in ways for s in way]
    missing = sum(said is None for _, said in every)
    if len(every) < 3 or missing > (len(every) >= 4) or not all(any(s and s[1] for _, s in way) for way in ways if way):
        return None
    area = shape.area
    for way in ways:
        if known := [(said[0], far) for far, said in way if said]:
            area *= sum(v for v, _ in known) / sum(far for _, far in known)
    return ("every side but one" if missing else "every side"), area


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lots", required=True, help="a text file, one TLID a line")
    ap.add_argument("--maps", required=True, help="the folder the tax maps are kept in")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    pages = collections.defaultdict(list)
    for tlid in Path(args.lots).read_text(encoding="utf-8").splitlines():
        if tlid.strip():
            pages[page_of(tlid)].append(tlid.rstrip())
    folder, rows = Path(args.maps), []
    for page, tlids in sorted(pages.items()):
        path = folder / f"{page}.pdf"
        if not path.exists():
            data = _open(map_url(page))
            if not data.startswith(b"%PDF"):
                raise RuntimeError(f"{map_url(page)} is not a map")
            path.write_bytes(data)
            time.sleep(0.4)
        lots = outlines(page)
        laid = lay(path, lots)
        for tlid in tlids:
            got = judge(lots[tlid], *laid) if laid and tlid in lots else None
            if got:
                rows.append((tlid, round(got[1]), round(lots[tlid].area), got[0], page))
            else:
                print(f"read by eye: {tlid} on {map_url(page)}" + ("" if laid else " (page not laid)"), flush=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("tlid", "printed_sqft", "drawn_sqft", "how", "map"))
        out.writerows(rows)
    print(f"{len(rows):,} lots confirmed of {sum(map(len, pages.values())):,}")


if __name__ == "__main__":
    main()
