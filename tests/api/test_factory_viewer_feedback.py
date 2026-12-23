"""Notes sent from the 3D home viewer (Factory-Sim, DECISIONS O-viewer): who may send, what is
refused, how pictures are kept, and the key-only routes that read them.

The note is Factory-Sim's own sample (tests/fixtures/factory/viewer-note.json).
"""

from __future__ import annotations

import base64
import copy
import io
import json
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.config import settings
from app.factory import viewer_feedback, viewer_note
from app.models.factory import FactoryPlanFeedback
from tests.conftest import seed_org, set_client_auth

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
SAMPLE = json.loads((FIXTURES / "viewer-note.json").read_text(encoding="utf-8"))
KEY = SAMPLE["settings"]["design_key"]
PAGE = f"/flats/plans/{KEY}/3d"
SEND = f"{PAGE}/feedback"
READ = "/api/factory/feedback"


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr("app.config.settings.document_storage_path", str(tmp_path))
    return tmp_path / "plan_feedback"


def _files(folder: Path) -> list[Path]:
    return sorted(folder.iterdir()) if folder.exists() else []


def _picture(kind: str = "JPEG", size: tuple[int, int] = (40, 30), raw: bytes | None = None, **save) -> dict:
    if raw is None:
        out = io.BytesIO()
        Image.new("RGB", size, "teal").save(out, kind, **save)
        raw = out.getvalue()
    return {
        "type": f"image/{kind.lower()}", "width": size[0], "height": size[1], "bytes": len(raw),
        "data": base64.b64encode(raw).decode(), "settings": copy.deepcopy(SAMPLE["settings"]),
    }


def _note(*pictures: dict, **change) -> dict:
    return {**copy.deepcopy(SAMPLE), "pictures": list(pictures), **change}


async def _signed_in(client, session, *, editor: bool = True):
    _org, user = await seed_org(session)
    user.email = settings.factory_editor_email if editor else f"someone-{user.id.hex[:6]}@example.com"
    user.email_verified = True
    await session.commit()
    set_client_auth(client, user.id)
    return user


async def _count(session) -> int:
    return await session.scalar(select(func.count()).select_from(FactoryPlanFeedback))


# --- who may send ------------------------------------------------------------------------------


async def test_signed_out_cannot_send(client, session):
    r = await client.post(SEND, json=_note())
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert await _count(session) == 0


async def test_the_key_alone_cannot_send(client, session, api_key):
    r = await client.post(SEND, json=_note(), headers={"X-API-Key": api_key})
    assert r.status_code == 303 and await _count(session) == 0


async def test_another_account_is_refused(client, session, folder):
    await _signed_in(client, session, editor=False)
    r = await client.post(SEND, json=_note(_picture()))
    assert r.status_code == 403 and "editor" in r.json()["why"]
    assert await _count(session) == 0 and _files(folder) == []


@pytest.mark.parametrize("token", [None, "forged"])
async def test_a_missing_or_forged_token_is_refused(client, session, token):
    await _signed_in(client, session)
    del client.headers["X-CSRF-Token"]
    r = await client.post(SEND, json=_note(), headers={"X-CSRF-Token": token} if token else {})
    assert r.status_code == 403 and "Refresh" in r.json()["why"]
    assert await _count(session) == 0


async def test_only_the_editors_page_is_given_the_address_and_token(client, session, api_key, monkeypatch):
    from app.factory import viewer_store

    monkeypatch.setattr(viewer_store, "ASSETS", FIXTURES / "home-viewer")
    home = (FIXTURES / "viewer-home-small.json").read_bytes()
    r = await client.put(f"/api/factory/plans/{KEY}/viewer", content=home, headers={"X-API-Key": api_key})
    assert r.status_code == 200
    await _signed_in(client, session, editor=False)
    assert "data-hv-send" not in (await client.get(PAGE)).text
    await _signed_in(client, session)
    page = (await client.get(PAGE)).text
    assert f'data-hv-send="{SEND}"' in page
    assert f'data-hv-token="{client.headers["X-CSRF-Token"]}"' in page


# --- a note, kept and read --------------------------------------------------------------------------


async def test_a_note_is_kept_and_read_with_the_key(client, session, api_key, folder):
    user = await _signed_in(client, session)
    words = "<script>alert(1)</script> & a\nnew line"
    r = await client.post(SEND, json=_note(_picture(), _picture("PNG", (20, 50)), text=words))
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    assert (await client.get(READ)).status_code == 403  # a session, even the editor's, does not read them

    key = {"X-API-Key": api_key}
    r = await client.get(READ, headers=key)
    assert r.headers["content-type"].startswith("application/json")
    (got,), more = r.json()["notes"], r.json()["more"]
    assert more is False and got["account"] == user.email and got["read_at"] is None
    note = got["note"]
    assert note["text"] == words and note["settings"] == SAMPLE["settings"] and note["id"] == SAMPLE["id"]
    assert [p["file"] for p in note["pictures"]] == ["picture-1.jpg", "picture-2.jpg"]
    kept = json.loads((FIXTURES / "viewer-note.json").read_text(encoding="utf-8"))
    assert set(note) == {*kept, "received"}  # the form Factory-Sim's inbox keeps

    for i, (url, size) in enumerate(zip(got["pictures"], [(40, 30), (20, 50)], strict=True)):
        r = await client.get(url, headers=key)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]
        img = Image.open(io.BytesIO(r.content))
        assert img.format == "JPEG" and img.size == size
        # with its file put back, the note passes the same check it was sent through
        p = note["pictures"][i]
        assert p.pop("file") and p["bytes"] == len(r.content)
        p["data"] = base64.b64encode(r.content).decode()
    del note["received"]
    assert viewer_note.check(note) == []
    names = [f.name for f in _files(folder)]
    assert len(names) == 2 and all(len(n) == 36 and SAMPLE["id"] not in n for n in names)


async def test_marking_read_is_its_own_call_and_takes_the_key(client, session, api_key):
    await _signed_in(client, session)
    for i in range(3):
        assert (await client.post(SEND, json=_note(id=f"{i:032x}", text=f"note {i}"))).status_code == 200
    key = {"X-API-Key": api_key}
    r = (await client.get(READ, params={"unread": True, "limit": 2}, headers=key)).json()
    assert [n["note"]["text"] for n in r["notes"]] == ["note 0", "note 1"] and r["more"] is True
    first = r["notes"][0]["id"]
    assert (await client.post(f"{READ}/{first}/read")).status_code == 403
    at = (await client.post(f"{READ}/{first}/read", headers=key)).json()["read_at"]
    assert at and (await client.post(f"{READ}/{first}/read", headers=key)).json()["read_at"] == at
    r = (await client.get(READ, params={"unread": True}, headers=key)).json()
    assert [n["note"]["text"] for n in r["notes"]] == ["note 1", "note 2"] and r["more"] is False
    assert len((await client.get(READ, headers=key)).json()["notes"]) == 3
    assert (await client.get(READ, params={"design_key": "pod80x25@2"}, headers=key)).json()["notes"] == []
    assert (await client.post(f"{READ}/{'0' * 32}/read", headers=key)).status_code == 404


async def test_a_picture_opens_for_the_editor_or_the_key_only(client, session, api_key):
    await _signed_in(client, session)
    assert (await client.post(SEND, json=_note(_picture()))).status_code == 200
    key = {"X-API-Key": api_key}
    url = (await client.get(READ, headers=key)).json()["notes"][0]["pictures"][0]
    assert (await client.get(url)).status_code == 200
    for wrong in ("0", "2", "-1"):
        assert (await client.get(url[:-1] + wrong)).status_code == 404
    assert (await client.get(url, headers=key)).status_code == 200
    client.cookies.clear()
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=key)).status_code == 200  # the key alone, no session
    client.headers.pop("X-API-Key", None)
    await _signed_in(client, session, editor=False)
    r = await client.get(url)
    assert r.status_code == 403 and r.headers["content-type"].startswith("application/json")


async def test_the_same_note_sent_again_is_kept_once(client, session, folder):
    await _signed_in(client, session)
    for _ in range(2):
        r = await client.post(SEND, json=_note(_picture()))
        assert r.status_code == 200 and r.json() == {"ok": True}
    assert await _count(session) == 1 and len(_files(folder)) == 1


async def test_the_same_note_twice_at_once_leaves_no_stray_picture(client, session, folder, monkeypatch):
    """The second request looked before the first had stored its row: the database refuses it."""
    await _signed_in(client, session)
    assert (await client.post(SEND, json=_note(_picture()))).status_code == 200
    real, seen = viewer_feedback._have, []

    async def late(*args):
        seen.append(1)
        return False if len(seen) == 1 else await real(*args)

    monkeypatch.setattr(viewer_feedback, "_have", late)
    r = await client.post(SEND, json=_note(_picture()))
    assert r.status_code == 200 and len(seen) == 2
    assert await _count(session) == 1 and len(_files(folder)) == 1


async def test_pictures_are_removed_when_the_row_fails(client, session, folder, monkeypatch):
    await _signed_in(client, session)
    wrote = []

    async def broken():
        wrote.extend(_files(folder))
        raise RuntimeError("the database went away")

    monkeypatch.setattr(session, "commit", broken)
    with pytest.raises(RuntimeError):
        await client.post(SEND, json=_note(_picture(), _picture()))
    assert len(wrote) == 2 and _files(folder) == []


# --- what is refused --------------------------------------------------------------------------------


def _png_header_only(width: int, height: int) -> bytes:
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + head
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))


async def _refused(client, session, folder, body, status: int = 422) -> str:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    r = await client.post(SEND, content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == status, r.text[:200]
    assert r.json()["why"]
    assert await _count(session) == 0 and _files(folder) == []
    return r.json()["why"]


async def test_fake_and_dishonest_pictures_are_refused(client, session, folder):
    await _signed_in(client, session)
    html = b"\xff\xd8\xff<html><script>alert(1)</script></html>"
    lying = _picture()
    lying["width"] = 41
    svg = _picture(raw=b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>")
    for bad in (
        _picture(raw=html),                                        # starts like a JPEG, is a page
        lying,                                                     # not the size it says
        _picture("PNG", (100, 100), _png_header_only(50_000, 50_000)),  # unpacks to gigabytes
        _picture("PNG", (100, 100), _png_header_only(100, 100)),   # cut short
        {**_picture(), "type": "image/png"},                       # a JPEG called a PNG
        svg,
        {**svg, "type": "image/svg+xml"},
    ):
        await _refused(client, session, folder, _note(_picture(), bad))


async def test_only_the_picture_survives(client, session, api_key):
    await _signed_in(client, session)
    hidden = b"<script>alert(1)</script>"
    p = _picture(comment=hidden)
    p["data"] = base64.b64encode(raw := base64.b64decode(p["data"]) + hidden).decode()
    p["bytes"] = len(raw)
    assert raw.count(hidden) == 2
    assert (await client.post(SEND, json=_note(p))).status_code == 200
    key = {"X-API-Key": api_key}
    url = (await client.get(READ, headers=key)).json()["notes"][0]["pictures"][0]
    assert b"script" not in (await client.get(url, headers=key)).content


async def test_too_many_pictures_are_refused(client, session, folder):
    """The page sends 6 at most; the ninth (the agreed ceiling) and already the seventh are refused."""
    await _signed_in(client, session)
    for n in (7, 9):
        await _refused(client, session, folder, _note(*[_picture()] * n))
    r = await client.post(SEND, json=_note(*[_picture()] * 6))
    assert r.status_code == 200 and len(_files(folder)) == 6


async def test_a_body_over_the_limit_is_refused_and_one_at_it_is_read(client, session, folder):
    await _signed_in(client, session)
    raw = json.dumps(_note()).encode()
    full = raw + b" " * (viewer_note.MAX_BODY - len(raw))
    assert len(full) == 8_500_000
    assert "too large" in await _refused(client, session, folder, full + b" ", 413)
    r = await client.post(SEND, content=full, headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and await _count(session) == 1


async def test_damaged_notes_are_refused_not_a_crash(client, session, folder):
    await _signed_in(client, session)
    whole = json.dumps(_note())
    angle = '"angle": 38'
    assert whole.count(angle) == 1
    half = _note(text="half \ud800")
    named = _note()
    named["settings"]["layers"]["\ud800"] = True
    extra = _note(**{"\ud800": 1})
    other = _note()
    other["settings"]["design_key"] = "pod80x25@2"
    others_picture = _picture()
    others_picture["settings"]["design_key"] = "pod80x25@2"
    for bad in (
        b"", b"not json", b"[]", b"null", b"[" * 200_000, b"\xff\xfe",
        whole.replace(angle, '"angle": ' + "9" * 400).encode(),
        whole.replace(angle, '"angle": ' + "9" * 5000).encode(),
        whole.replace(angle, '"angle": 1e999').encode(),
        whole.replace(angle, '"angle": NaN').encode(),
        half, named, extra, other, _note(others_picture),
        _note(text=" \n "), _note(text="a\x00b"), _note(text="x" * 5001), _note(id="../../etc/passwd"),
    ):
        await _refused(client, session, folder, bad)


async def test_an_unknown_plan_is_404(client, session):
    await _signed_in(client, session)
    r = await client.post("/flats/plans/nosuch@1/3d/feedback", json=_note())
    assert r.status_code == 404 and r.json()["why"]


def test_the_hardest_picture_that_may_be_sent_is_still_kept_under_the_limit():
    """Pure noise, squeezed to just under the limit: saved again at the usual quality it is far over."""
    noise = Image.effect_noise((1600, 1600), 90).convert("RGB")
    for quality in range(40, 0, -2):
        out = io.BytesIO()
        noise.save(out, "JPEG", quality=quality)
        if out.tell() <= viewer_note.MAX_PICTURE_BYTES:
            break
    raw = out.getvalue()
    assert 0.8 * viewer_note.MAX_PICTURE_BYTES < len(raw) <= viewer_note.MAX_PICTURE_BYTES
    clean = viewer_feedback.resave(raw, "image/jpeg", 1600, 1600)
    assert len(clean) <= viewer_note.MAX_PICTURE_BYTES
