"""A feedback note from the 3D home viewer: its written form in code, and the strict check on it.

One note is one POST body (JSON): the editor's words, every setting of the home on screen, and the
pictures taken, each with the settings it was taken at. ``check`` is format 1, a copy of
Factory-Sim's own ``viewer/note.py`` (the two repos do not import each other). Words may hold
``<``, ``>`` and ``&``: they are what a person typed, and are escaped wherever they are shown. The
limits are guards against a damaged or hostile body, not product numbers.
"""

from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime

from app.factory.store import DESIGN_KEY

FORMAT = 1
KIND = "home-viewer-note"
MAX_TEXT = 5000  # characters
MAX_PICTURES = 6
MAX_PICTURE_BYTES = 1_000_000  # one picture, as a file
MAX_SIDE = 1600  # a picture's longer side, px
MAX_BODY = 8_500_000  # the whole body; pictures travel as base64, a third larger than the file

ID = re.compile(r"[0-9a-f]{32}")
SIZE = re.compile(r"today|[0-9]{2,3}(\.[0-9]{1,4})?x[0-9]{2,3}(\.[0-9]{1,4})?")
COMMIT = re.compile(r"[0-9a-f]{7,40}(-changed)?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
NO_LINE = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")  # not in a one-line text
NO_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]")  # a person's words may have new lines
VIEWS = ("whole", "front", "back", "up", "down", "walk")
TYPES = {"image/jpeg": ("jpg", b"\xff\xd8\xff"), "image/png": ("png", b"\x89PNG\r\n\x1a\n")}
FAR = 1e6  # a place or a distance, inches


class Bad(ValueError):
    pass


def _no(where: str, why: str):
    raise Bad(f"{where}: {why}")


def _keys(v, where: str, *need: str) -> None:
    if not isinstance(v, dict):
        _no(where, "must be an object")
    missing, extra = [k for k in need if k not in v], [str(k)[:40] for k in v if k not in need]
    if missing or extra:
        _no(where, f"missing {missing}, not known {extra[:5]}")


def _num(v, where: str, lo: float = -FAR, hi: float = FAR) -> None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        _no(where, "must be a number")
    if not lo <= v <= hi:  # also what is not finite, or too long a number to be one
        _no(where, f"must be {lo:g} to {hi:g}")


def _whole(v, where: str, lo: int, hi: int) -> None:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        _no(where, f"must be a whole number, {lo} to {hi}")


def _bool(v, where: str) -> None:
    if not isinstance(v, bool):
        _no(where, "must be true or false")


def _text(v, where: str, most: int, least: int = 0, bad=NO_LINE) -> None:
    if not isinstance(v, str) or not least <= len(v) <= most:
        _no(where, f"must be text of {least} to {most} characters")
    if bad.search(v):
        _no(where, "has a character that is not allowed")


def _match(v, where: str, pattern: re.Pattern) -> None:
    if not isinstance(v, str) or not pattern.fullmatch(v):
        _no(where, "is not in the right form")


def _one_of(v, where: str, options) -> None:
    if not isinstance(v, str) or v not in options:
        _no(where, f"must be one of {', '.join(options)}")


def _nums(v, where: str, n: int, lo: float = -FAR, hi: float = FAR) -> None:
    if not isinstance(v, list) or len(v) != n:
        _no(where, f"must be {n} numbers")
    for x in v:
        _num(x, where, lo, hi)


def _time(v, where: str) -> None:
    _match(v, where, TIME)
    try:
        datetime.fromisoformat(v)
    except ValueError:
        _no(where, "is not a time")


def _part(p, at: str) -> None:
    _keys(p, at, "id", "row", "kind", "title", "at")
    _text(p["id"], f"{at}.id", 200)
    _whole(p["row"], f"{at}.row", 0, 20000)
    _match(p["kind"], f"{at}.kind", KEY)
    _text(p["title"], f"{at}.title", 600)
    if p["at"] is not None:
        _nums(p["at"], f"{at}.at", 3)


def check_settings(s, at: str) -> None:
    """Everything set on the page at one moment. Raises Bad on a fault."""
    _keys(s, at, "design_key", "source_commit", "data_date", "size", "outside", "framing", "home",
          "view", "lens", "camera", "walk", "look", "layers", "names", "theme", "part", "card",
          "measure", "window", "time")  # fmt: skip
    _match(s["design_key"], f"{at}.design_key", DESIGN_KEY)
    _match(s["source_commit"], f"{at}.source_commit", COMMIT)
    _match(s["data_date"], f"{at}.data_date", DATE)
    _match(s["size"], f"{at}.size", SIZE)
    _keys(s["outside"], f"{at}.outside", "homes", "width", "depth", "own")
    _whole(s["outside"]["homes"], f"{at}.outside.homes", 1, 20)
    for k in ("width", "depth", "own"):
        _num(s["outside"][k], f"{at}.outside.{k}", 1, 5000)
    _keys(s["framing"], f"{at}.framing", "width", "depth")
    for k in ("width", "depth"):
        _num(s["framing"][k], f"{at}.framing.{k}", 1, 5000)
    _one_of(s["home"], f"{at}.home", ("middle", "end"))
    _one_of(s["view"], f"{at}.view", VIEWS)
    _one_of(s["lens"], f"{at}.lens", ("depth", "flat"))
    c = s["camera"]
    _keys(c, f"{at}.camera", "at", "to", "direction", "distance", "tall", "angle")
    _nums(c["at"], f"{at}.camera.at", 3)
    _nums(c["to"], f"{at}.camera.to", 3)
    _nums(c["direction"], f"{at}.camera.direction", 3, -1.001, 1.001)
    _num(c["distance"], f"{at}.camera.distance", 0)
    _num(c["tall"], f"{at}.camera.tall", 0)
    _num(c["angle"], f"{at}.camera.angle", 1, 179)
    if (s["walk"] is None) == (s["view"] == "walk"):
        _no(f"{at}.walk", "is there when walking inside, and only then")
    if s["walk"] is not None:
        _keys(s["walk"], f"{at}.walk", "x", "y", "floor", "yaw", "pitch")
        for k, v in s["walk"].items():
            _num(v, f"{at}.walk.{k}")
    if s["look"] is not None:
        _match(s["look"], f"{at}.look", KEY)
    if not isinstance(s["layers"], dict) or not 1 <= len(s["layers"]) <= 30:
        _no(f"{at}.layers", "must be 1 to 30 layers")
    for k, v in s["layers"].items():
        _match(k, f"{at}.layers", KEY)
        _bool(v, f"{at}.layers.{k}")
    _bool(s["names"], f"{at}.names")
    _one_of(s["theme"], f"{at}.theme", ("light", "dark"))
    if s["part"] is not None:
        _part(s["part"], f"{at}.part")
    if s["card"] is not None:
        _text(s["card"], f"{at}.card", 600)
    m = s["measure"]
    _keys(m, f"{at}.measure", "on", "points")
    _bool(m["on"], f"{at}.measure.on")
    if not isinstance(m["points"], list) or len(m["points"]) > 2:
        _no(f"{at}.measure.points", "must be 0 to 2 points")
    for i, p in enumerate(m["points"]):
        w = f"{at}.measure.points[{i}]"
        _keys(p, w, "at", "normal", "to", "what")
        _nums(p["at"], f"{w}.at", 3)
        _nums(p["normal"], f"{w}.normal", 3, -1.001, 1.001)
        _one_of(p["to"], f"{w}.to", ("corner", "edge", "surface"))
        _text(p["what"], f"{w}.what", 600)
    w = s["window"]
    _keys(w, f"{at}.window", "width", "height", "stage_width", "stage_height", "pixel_ratio")
    for k in ("width", "height", "stage_width", "stage_height"):
        _num(w[k], f"{at}.window.{k}", 1, 20000)
    _num(w["pixel_ratio"], f"{at}.window.pixel_ratio", 0.1, 10)
    _time(s["time"], f"{at}.time")


def picture_bytes(p: dict) -> bytes:
    return base64.b64decode(p["data"], validate=True)


def _picture(p, at: str) -> None:
    _keys(p, at, "type", "width", "height", "bytes", "data", "settings")
    _one_of(p["type"], f"{at}.type", TYPES)
    _whole(p["width"], f"{at}.width", 1, MAX_SIDE)
    _whole(p["height"], f"{at}.height", 1, MAX_SIDE)
    _whole(p["bytes"], f"{at}.bytes", 1, MAX_PICTURE_BYTES)
    if not isinstance(p["data"], str) or len(p["data"]) > 4 * (MAX_PICTURE_BYTES // 3 + 1):
        _no(f"{at}.data", f"must be base64 text of at most {MAX_PICTURE_BYTES} bytes")
    try:
        raw = picture_bytes(p)
    except (binascii.Error, ValueError):
        _no(f"{at}.data", "is not base64 text")
    if len(raw) != p["bytes"]:
        _no(f"{at}.bytes", "is not the size of the picture")
    if not raw.startswith(TYPES[p["type"]][1]):
        _no(f"{at}.data", f"is not a {p['type']} picture")
    check_settings(p["settings"], f"{at}.settings")


def check(body) -> list[str]:
    """What is wrong with a note, the first fault found; empty when it is good."""
    try:
        _keys(body, "note", "format", "kind", "id", "text", "settings", "pictures")
        _whole(body["format"], "format", FORMAT, FORMAT)
        if body["kind"] != KIND:
            _no("kind", f"must be {KIND}")
        _match(body["id"], "id", ID)
        _text(body["text"], "text", MAX_TEXT, bad=NO_TEXT)
        check_settings(body["settings"], "settings")
        if not isinstance(body["pictures"], list) or len(body["pictures"]) > MAX_PICTURES:
            _no("pictures", f"must be a list of 0 to {MAX_PICTURES}")
        for i, p in enumerate(body["pictures"]):
            _picture(p, f"pictures[{i}]")
        if not body["text"].strip() and not body["pictures"]:
            _no("note", "has no words and no pictures")
    except Bad as e:
        return [str(e)]
    return []
