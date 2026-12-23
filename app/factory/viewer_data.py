"""The 3D home viewer's published data, one home size a file, and the strict check on it.

Factory-Sim builds the file (``PUT /api/factory/plans/{design_key}/viewer``); the site stores it
and hands it back unchanged to the viewer page. Text and numbers only: no HTML, no script, no
prices. ``check`` is the written format, version 1, in code. It is a copy of Factory-Sim's own
``viewer/data_file.py``: the two repos do not import each other, so a change of format is made in
both and raises ``FORMAT``. The limits are guards against a damaged file with room to spare over
the real homes, not product numbers.
"""

from __future__ import annotations

import json
import re
from datetime import date as Date

from app.factory.store import DESIGN_KEY

FORMAT = 1  # raise it when a page that reads the old form could not show the new one
KIND = "home-viewer"
MAX_BYTES = 2_000_000  # the site refuses a body over 2 MB

LIMITS = {
    "sizes": 20, "layers": 30, "dots": 6, "presets": 8, "strings": 6000, "parts": 5000,
    "surfaces": 1000, "rooms": 40, "doors": 6, "shapes": 100, "cuts": 60, "corners": 60,
    "path": 200, "label": 60, "text": 600, "id": 200,
}  # fmt: skip
PLACE = (-100, 1000)  # a coordinate, inches
LENGTH = (0, 1000)  # a length, inches (a cut-out can have no width: it cuts nothing)
KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
SIZE = re.compile(r"today|[0-9]{2,3}(\.[0-9]{1,4})?x[0-9]{2,3}(\.[0-9]{1,4})?")
COMMIT = re.compile(r"[0-9a-f]{7,40}(-changed)?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# nothing that could be markup, no control characters, no half characters (they cannot be sent)
NO_TEXT = re.compile(r"[<>\x00-\x1f\x7f\ud800-\udfff]")
TEXT_AT = (2, 3, 4, 5, 6, 7, 8, 10, 12, 13)  # columns of a row that point into "strings"
HOMES = ("middle", "end")
OUTSIDE = {"homes": (1, 20), "width": (100, 5000), "depth": (100, 1000), "share": (100, 1000)}
#: what an end home may have otherwise, besides its outside size and its parts
SWAPS = ("width", "depth", "skin", "clip_above", "heights", "rooms", "doors")


class Bad(ValueError):
    pass


def _no(where: str, why: str):
    raise Bad(f"{where}: {why}")


def _keys(v, where: str, need, may=()) -> None:
    if not isinstance(v, dict):
        _no(where, "must be an object")
    missing, extra = [k for k in need if k not in v], [k for k in v if k not in (*need, *may)]
    if missing or extra:
        _no(where, f"missing {missing}, not known {extra}")


def _num(v, where: str, lo: float, hi: float) -> None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        _no(where, "must be a number")
    # compared, never converted or printed: a whole number can be too long for either. NaN fails too
    if not lo <= v <= hi:
        _no(where, f"is outside {lo} to {hi}")


def _int(v, where: str, lo: int, hi: int) -> None:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        _no(where, f"must be a whole number, {lo} to {hi}")


def _bool(v, where: str) -> None:
    if not isinstance(v, bool):
        _no(where, "must be true or false")


def _list(v, where: str, lo: int, hi: int) -> list:
    if not isinstance(v, list) or not lo <= len(v) <= hi:
        _no(where, f"must be a list of {lo} to {hi}")
    return v


def _text(v, where: str, most: int, least: int = 0) -> None:
    if not isinstance(v, str) or not least <= len(v) <= most or NO_TEXT.search(v):
        _no(where, f"must be plain text, {least} to {most} characters, without < or >")


def _match(v, where: str, form: re.Pattern) -> None:
    if not isinstance(v, str) or not form.fullmatch(v):
        _no(where, f"does not have the form {form.pattern}")


def _nums(v, where: str, n: int, lo: float, hi: float) -> None:
    for x in _list(v, where, n, n):
        _num(x, where, lo, hi)


def _common(c, where="common") -> int:
    _keys(c, where, ("max_out", "eye_in", "layers", "presets", "homes"))
    _num(c["max_out"], f"{where}.max_out", 100, 10_000)
    _num(c["eye_in"], f"{where}.eye_in", 1, 120)
    keys = []
    for i, row in enumerate(_list(c["layers"], f"{where}.layers", 1, LIMITS["layers"])):
        at = f"{where}.layers[{i}]"
        _keys(row, at, ("key", "label", "dots"))
        _match(row["key"], f"{at}.key", KEY)
        _text(row["label"], f"{at}.label", LIMITS["label"], 1)
        for t in _list(row["dots"], f"{at}.dots", 0, LIMITS["dots"]):
            _match(t, f"{at}.dots", KEY)
        keys.append(row["key"])
    if len(set(keys)) != len(keys):
        _no(f"{where}.layers", "a key is there twice")
    _keys(c["presets"], f"{where}.presets", ("finished",), c["presets"])
    if len(c["presets"]) > LIMITS["presets"]:
        _no(f"{where}.presets", f"more than {LIMITS['presets']}")
    for k, p in c["presets"].items():
        at = f"{where}.presets.{k}"
        _match(k, at, KEY)
        _keys(p, at, ("label", "layers"))
        _text(p["label"], f"{at}.label", LIMITS["label"], 1)
        if any(not isinstance(x, str) or x not in keys for x in _list(p["layers"], f"{at}.layers", 0, LIMITS["layers"])):
            _no(f"{at}.layers", "names a layer that is not in the list")
    for i, h in enumerate(_list(c["homes"], f"{where}.homes", 2, 2)):
        _keys(h, f"{where}.homes[{i}]", ("key", "label"))
        if h["key"] != HOMES[i]:
            _no(f"{where}.homes[{i}].key", f"must be {HOMES[i]}")
        _text(h["label"], f"{where}.homes[{i}].label", LIMITS["label"], 1)
    return len(keys)


def _outside(o, where: str, own: bool) -> None:
    _keys(o, where, (*OUTSIDE, "own") if own else tuple(OUTSIDE))
    _int(o["homes"], f"{where}.homes", *OUTSIDE["homes"])
    for k in o:
        _num(o[k], f"{where}.{k}", *OUTSIDE.get(k, OUTSIDE["share"]))


def _box(v, where: str) -> None:
    for i, x in enumerate(v):
        _num(x, where, *(PLACE if i < 3 else LENGTH))


def _shape(s, where: str) -> None:
    kind = s[0] if isinstance(s, list) and s else None
    want = {"b": 7, "c": 8, "x": 4, "y": 4, "t": 3}.get(kind) if isinstance(kind, str) else None
    if want is None or len(s) != want:
        _no(where, "is not a shape the page can draw")
    if kind in "bc":
        _box(s[1:7], where)
        if kind == "c":
            for cut in _list(s[7], f"{where} cuts", 1, LIMITS["cuts"]):
                _box(_list(cut, f"{where} cut", 6, 6), f"{where} cut")
    elif kind in "xy":
        _num(s[1], where, *PLACE)
        _num(s[2], where, *PLACE)
        for p in _list(s[3], f"{where} corners", 3, LIMITS["corners"]):
            _nums(p, f"{where} corner", 2, *PLACE)
    else:
        _num(s[1], f"{where} width", 0.01, 60)
        for p in _list(s[2], f"{where} path", 2, LIMITS["path"]):
            _nums(p, f"{where} path", 3, *PLACE)


def _rows(rows, where: str, least: int, most: int, layers: int, strings: int) -> None:
    for i, r in enumerate(_list(rows, where, least, most)):
        at = f"{where}[{i}]"
        _list(r, at, 14, 14)
        _int(r[0], f"{at}[0] layer", 0, layers - 1)
        _int(r[1], f"{at}[1] level", 0, 3)
        for k in TEXT_AT:
            _int(r[k], f"{at}[{k}] text", 0, strings - 1)
        _text(r[9], f"{at}[9] id", LIMITS["id"])
        for j, s in enumerate(_list(r[11], f"{at}[11] shapes", 1, LIMITS["shapes"])):
            _shape(s, f"{at}[11][{j}]")


def _rooms(rooms, where: str) -> None:
    for i, r in enumerate(_list(rooms, where, 1, LIMITS["rooms"])):
        at = f"{where}[{i}]"
        _keys(r, at, ("name", "source", "level", "x", "y", "at", "about"))
        _text(r["name"], f"{at}.name", LIMITS["label"], 1)
        _text(r["source"], f"{at}.source", LIMITS["text"])
        if isinstance(r["level"], bool) or r["level"] not in (0, 2):
            _no(f"{at}.level", "must be 0 or 2")
        for k in ("x", "y", "at"):
            _nums(r[k], f"{at}.{k}", 2, *PLACE)
        _bool(r["about"], f"{at}.about")


def _doors(doors, where: str) -> None:
    for i, d in enumerate(_list(doors, where, 0, LIMITS["doors"])):
        at = f"{where}[{i}]"
        _keys(d, at, ("label", "id", "front", "at", "stand"))
        _text(d["label"], f"{at}.label", LIMITS["label"], 1)
        _text(d["id"], f"{at}.id", LIMITS["id"], 1)
        _bool(d["front"], f"{at}.front")
        _nums(d["at"], f"{at}.at", 3, *PLACE)
        _nums(d["stand"], f"{at}.stand", 2, *PLACE)


def _swaps(s: dict, where: str) -> None:
    for k, lo, hi in (("width", 50, 1000), ("depth", 50, 1000), ("skin", 0, 24),
                      ("clip_above", 0, 24)):  # fmt: skip
        if k in s:
            _num(s[k], f"{where}.{k}", lo, hi)
    if "heights" in s:
        names = ("floor_2", "walls_1", "walls_2")
        _keys(s["heights"], f"{where}.heights", names)
        for k in names:
            _num(s["heights"][k], f"{where}.heights.{k}", 1, 1000)
    if "rooms" in s:
        _rooms(s["rooms"], f"{where}.rooms")
    if "doors" in s:
        _doors(s["doors"], f"{where}.doors")


def _scene(s, layers: int, where="scene") -> None:
    _keys(s, where, ("size", "outside", *SWAPS, "strings", "parts", "surfaces", "end"))
    _outside(s["outside"], f"{where}.outside", own=True)
    _swaps(s, where)
    for i, t in enumerate(_list(s["strings"], f"{where}.strings", 1, LIMITS["strings"])):
        _text(t, f"{where}.strings[{i}]", LIMITS["text"])
    n, end = len(s["strings"]), s["end"]
    _keys(end, f"{where}.end",
          ("outside", "drop_parts", "parts", "drop_surfaces", "surfaces"), SWAPS)  # fmt: skip
    _outside(end["outside"], f"{where}.end.outside", own=True)
    _swaps(end, f"{where}.end")
    for rows, least in (("parts", 1), ("surfaces", 0)):
        _rows(s[rows], f"{where}.{rows}", least, LIMITS[rows], layers, n)
        _rows(end[rows], f"{where}.end.{rows}", 0, LIMITS[rows], layers, n)
        gone = _list(end[f"drop_{rows}"], f"{where}.end.drop_{rows}", 0, len(s[rows]))
        for i in gone:
            _int(i, f"{where}.end.drop_{rows}", 0, len(s[rows]) - 1)
        if any(b <= a for a, b in zip(gone, gone[1:], strict=False)):
            _no(f"{where}.end.drop_{rows}", "must rise, each once")


def _top(b) -> None:
    _keys(b, "file", ("format", "kind", "design_key", "source_commit", "date", "common", "sizes",
                      "size", "scene"))  # fmt: skip
    _int(b["format"], "format", FORMAT, FORMAT)
    if b["kind"] != KIND:
        _no("kind", f"must be {KIND}")
    _match(b["design_key"], "design_key", DESIGN_KEY)
    _match(b["source_commit"], "source_commit", COMMIT)
    _match(b["date"], "date", DATE)
    try:
        Date.fromisoformat(b["date"])
    except ValueError:
        _no("date", "is not a day")
    names = []
    for i, row in enumerate(_list(b["sizes"], "sizes", 1, LIMITS["sizes"])):
        _keys(row, f"sizes[{i}]", ("size", "outside"))
        _match(row["size"], f"sizes[{i}].size", SIZE)
        _outside(row["outside"], f"sizes[{i}].outside", own=False)
        names.append(row["size"])
    if len(set(names)) != len(names):
        _no("sizes", "a size is there twice")
    if b["size"] not in names:
        _no("size", "is not in the list of sizes")
    layers = _common(b["common"])
    _scene(b["scene"], layers)
    if b["scene"]["size"] != b["size"]:
        _no("scene.size", "must be the file's size")
    listed = b["sizes"][names.index(b["size"])]["outside"]
    if any(b["scene"]["outside"][k] != v for k, v in listed.items()):
        _no("scene.outside", "does not agree with the list of sizes")


def check(body) -> list[str]:
    """What is wrong with a file, first fault first; empty when it is good."""
    try:
        _top(body)
    except Bad as e:
        # a fault can quote a name from the file: short, and never a half character
        return [str(e)[:500].encode("ascii", "backslashreplace").decode()]
    n = len(as_bytes(body))
    return [] if n <= MAX_BYTES else [f"file: {n} bytes, over {MAX_BYTES}"]


def as_bytes(body: dict) -> bytes:
    """The file in its one compact form: what is stored, and what the page is given."""
    return json.dumps(body, separators=(",", ":"), allow_nan=False, ensure_ascii=False).encode()
