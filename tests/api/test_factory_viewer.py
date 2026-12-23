"""The 3D home viewer (Factory-Sim, DECISIONS O-viewer): publish, read, the page, the Plans button.

The published file is Factory-Sim's thinned sample (tests/fixtures/factory/viewer-home-small.json);
the viewer's own script is a stand-in (tests/fixtures/factory/home-viewer), since the site's side is
what is tested here.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.api.auth import COOKIE_NAME
from app.config import settings
from app.factory import viewer_data, viewer_store
from app.models.factory import FactoryViewerHome
from app.models.org import MembershipStatus
from tests.conftest import seed_org, set_client_auth

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
SAMPLE = json.loads((FIXTURES / "viewer-home-small.json").read_text(encoding="utf-8"))
KEY = SAMPLE["design_key"]
PAGE = f"/flats/plans/{KEY}/3d"
API = f"/api/factory/plans/{KEY}/viewer"


def _file(size: str = "today", sizes: tuple[str, ...] = ("today",)) -> dict:
    body = copy.deepcopy(SAMPLE)
    outside = body["sizes"][0]["outside"]
    body["sizes"] = [{"size": s, "outside": outside} for s in sizes]
    body["size"] = body["scene"]["size"] = size
    return body


async def _signed_in(client, session, *, editor: bool = False):
    _org, user = await seed_org(session)
    user.email = settings.factory_editor_email if editor else f"someone-{user.id.hex[:6]}@example.com"
    user.email_verified = True
    await session.commit()
    set_client_auth(client, user.id)
    return user


async def _publish(client, api_key, body: dict, url: str = API):
    return await client.put(url, json=body, headers={"X-API-Key": api_key})


@pytest.fixture
def stand_in(monkeypatch):
    monkeypatch.setattr(viewer_store, "ASSETS", FIXTURES / "home-viewer")


# --- who may read and publish -----------------------------------------------------------------


async def test_signed_out_is_refused(client, session, api_key):
    assert (await _publish(client, api_key, _file())).status_code == 200
    r = await client.get(API)
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/json")
    assert "parts" not in r.text
    r = await client.get(PAGE)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert (await client.put(API, json=_file())).status_code == 401


async def test_a_session_cannot_publish_not_even_the_editors(client, session):
    await _signed_in(client, session, editor=True)
    assert (await client.put(API, json=_file())).status_code == 403
    assert await session.scalar(select(func.count()).select_from(FactoryViewerHome)) == 0


async def test_an_account_not_let_in_yet_cannot_read(client, session, api_key):
    assert (await _publish(client, api_key, _file())).status_code == 200
    user = await _signed_in(client, session)
    user.membership_status = MembershipStatus.PENDING
    await session.commit()
    assert (await client.get(API)).status_code == 403


async def test_the_key_publishes_and_a_reader_gets_the_same_file(client, session, api_key):
    r = await _publish(client, api_key, _file())
    assert r.status_code == 200, r.text
    assert r.json()["stored_sizes"] == ["today"]
    await _signed_in(client, session)
    r = await client.get(API)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert r.content == viewer_data.as_bytes(SAMPLE)
    again = await client.get(API, headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and again.content == b""


# --- sizes -------------------------------------------------------------------------------------


async def test_each_size_is_kept_and_one_no_longer_listed_is_dropped(client, session, api_key):
    big, small = "238.25x356.9375", "200x300"
    three = ("today", big, small)
    # the first size listed has not arrived yet: the first that has stands in for it
    assert (await _publish(client, api_key, _file(big, three))).json()["stored_sizes"] == [big]
    await _signed_in(client, session)
    assert (await client.get(API)).json()["size"] == big
    for size in ("today", small):
        assert (await _publish(client, api_key, _file(size, three))).status_code == 200
    assert (await client.get(API)).json()["size"] == "today"
    assert (await client.get(API, params={"size": small})).json()["size"] == small
    assert (await client.get(API, params={"size": "300x300"})).status_code == 404

    r = await _publish(client, api_key, _file(small, (small, "today")))
    assert r.json()["stored_sizes"] == [small, "today"]
    assert (await client.get(API, params={"size": big})).status_code == 404
    assert (await client.get(API)).json()["size"] == small


async def test_another_version_of_the_plan_keeps_its_own(client, session, api_key):
    other = "pod80x25@2"
    assert (await _publish(client, api_key, _file())).status_code == 200
    await _signed_in(client, session)
    assert (await client.get(f"/api/factory/plans/{other}/viewer")).status_code == 404
    r = await client.get(f"/flats/plans/{other}/3d")
    assert r.status_code == 200 and "Nothing is published yet" in r.text


# --- what is refused ----------------------------------------------------------------------------


def _set(path: str, value):
    def change(body: dict) -> None:
        *way, last = [int(p) if p.isdigit() else p for p in path.split(".")]
        at = body
        for p in way:
            at = at[p]
        at[last] = value

    return change


BAD = {
    "newer format": _set("format", 2),
    "other kind": _set("kind", "materials"),
    "unknown field": _set("html", "x"),
    "markup in a text": _set("scene.strings.0", "<b>x</b>"),
    "control character": _set("scene.strings.0", "a\x00b"),
    "broken Unicode": _set("scene.strings.0", "\ud800"),
    "text too long": _set("scene.strings.0", "x" * 601),
    "number out of range": _set("scene.width", 5000),
    "number past any float": _set("scene.width", 10**400),
    "true as a number": _set("scene.width", True),
    "layer that is not there": _set("scene.parts.0.0", 30),
    "string that is not there": _set("scene.parts.0.3", 6000),
    "unknown shape": _set("scene.parts.0.11", [["z", 1, 2, 3]]),
    "size not listed": _set("size", "200x300"),
    "not a day": _set("date", "2026-02-30"),
    "outside disagrees": _set("sizes.0.outside.width", 900),
    "a preset's layer is a list": _set("common.presets.finished.layers", [[]]),
}


@pytest.mark.parametrize("change", BAD.values(), ids=BAD.keys())
def test_the_check_refuses(change):
    body = _file()
    change(body)
    faults = viewer_data.check(body)
    assert len(faults) == 1 and len(faults[0]) <= 500


def test_the_check_passes_the_sample():
    assert viewer_data.check(SAMPLE) == []


async def test_a_bad_file_is_422_and_leaves_the_published_one(client, session, api_key):
    assert (await _publish(client, api_key, _file())).status_code == 200
    key = {"X-API-Key": api_key}
    bad = _file()
    bad["scene"]["strings"][0] = "<script>"
    assert (await _publish(client, api_key, bad)).status_code == 422
    for raw in (b"", b"not json", b"[]", b"null", b"[" * 200_000, b'{"format": NaN}', b"\xff\xfe"):
        r = await client.put(API, content=raw, headers=key)
        assert r.status_code == 422, raw[:20]
    # a file for another plan, sent to this one
    r = await _publish(client, api_key, {**_file(), "design_key": "pod80x25@2"})
    assert r.status_code == 422 and "pod80x25@2" in r.text
    await _signed_in(client, session)
    assert (await client.get(API)).content == viewer_data.as_bytes(SAMPLE)


async def test_an_endless_number_and_a_half_character_are_refused_not_a_crash(client, session, api_key):
    key = {"X-API-Key": api_key}
    whole = json.dumps(_file())
    width = f'"width": {json.dumps(SAMPLE["scene"]["width"])}'
    assert width in whole
    half = _file()
    half["scene"]["strings"][0] = "half \ud800"
    named = _file()  # a refusal that quotes the name must still be sendable
    named["common"]["presets"]["\ud800"] = named["common"]["presets"]["finished"]
    for raw in (
        whole.replace(width, '"width": ' + "9" * 400),
        whole.replace(width, '"width": ' + "9" * 5000),
        whole.replace(width, '"width": 1e999'),
        json.dumps(half),
        json.dumps(named),
    ):
        r = await client.put(API, content=raw.encode(), headers=key)
        assert r.status_code == 422, r.text[:200]


async def test_an_oversized_file_is_422(client, session, api_key):
    raw = json.dumps(_file()).encode()
    padded = raw + b" " * (viewer_data.MAX_BYTES + 1 - len(raw))
    r = await client.put(API, content=padded, headers={"X-API-Key": api_key})
    assert r.status_code == 422 and "over 2000000 bytes" in r.text
    r = await client.put(API, content=padded[:-1], headers={"X-API-Key": api_key})
    assert r.status_code == 200


async def test_an_unknown_plan_is_404(client, session, api_key):
    r = await _publish(client, api_key, {**_file(), "design_key": "nosuch@1"}, "/api/factory/plans/nosuch@1/viewer")
    assert r.status_code == 404
    assert (await _publish(client, api_key, _file(), "/api/factory/plans/no%20such/viewer")).status_code == 400
    await _signed_in(client, session)
    r = await client.get("/flats/plans/nosuch@1/3d")
    assert r.status_code == 404 and "There is no plan called nosuch@1" in r.text
    r = await client.get("/flats/plans/%3Cscript%3Ex/3d")
    assert r.status_code == 404 and "<script>x" not in r.text


# --- the page and the button -----------------------------------------------------------------------


BUTTON = re.compile(r'id="plans-3d"[^>]*href="([^"]+)"[^>]*>Open the 3D home viewer</a>')


async def test_no_button_until_a_home_is_published_then_it_appears(client, session, api_key):
    await _signed_in(client, session)
    for url in ("/flats/plans", "/flats/plans/nosuch@1"):  # the second is the same page, as a 404
        r = await client.get(url)
        assert "plans-3d" not in r.text and "3D home viewer" not in r.text
    # a plan that has left the catalog since it was published brings no button
    session.add(FactoryViewerHome(
        design_key="gone@1", size="today", sizes=["today"], body="{}", sha256="0" * 64,
        source="0000000", published_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
    ))
    await session.commit()
    assert "plans-3d" not in (await client.get("/flats/plans")).text

    assert (await _publish(client, api_key, _file())).status_code == 200
    for url in ("/flats/plans", "/flats/plans/nosuch@1"):
        r = await client.get(url)
        m = BUTTON.search(r.text)
        assert m and m.group(1) == PAGE  # not the newer one that left the catalog
        assert "data-hv-data" not in r.text  # the viewer is a page of its own, never on this one


async def test_nothing_published_the_page_says_so(client, session, stand_in):
    await _signed_in(client, session)
    r = await client.get(PAGE)
    assert r.status_code == 200
    assert "Nothing is published yet" in r.text and 'href="/flats/plans"' in r.text
    assert "<script" not in r.text


async def test_the_button_leads_to_the_plan_published_last(client, session, api_key):
    other = "pod80x25@2"
    assert (await _publish(client, api_key, _file())).status_code == 200
    r = await _publish(client, api_key, {**_file(), "design_key": other}, f"/api/factory/plans/{other}/viewer")
    assert r.status_code == 200, r.text
    await _signed_in(client, session)
    assert f'href="/flats/plans/{other}/3d"' in (await client.get("/flats/plans")).text
    assert (await _publish(client, api_key, _file())).status_code == 200
    client.headers.pop("X-API-Key", None)
    assert f'href="{PAGE}"' in (await client.get("/flats/plans")).text


async def test_the_published_page_holds_the_viewer_and_no_inline_code(client, session, api_key, stand_in):
    assert (await _publish(client, api_key, _file())).status_code == 200
    await _signed_in(client, session)
    r = await client.get(PAGE)
    assert r.status_code == 200
    assert f'data-hv-data="{API}"' in r.text
    assert 'src="/static/home-viewer/home-viewer.stand-in.js"' in r.text
    assert 'href="/static/home-viewer/home-viewer.stand-in.css"' in r.text
    assert 'href="/flats/plans"' in r.text
    policy = r.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "unsafe" not in policy and "http" not in policy
    assert re.findall(r"<script(?![^>]*\ssrc=)", r.text) == [] and "style=" not in r.text
    assert "https://" not in r.text and "http://" not in r.text


async def test_published_but_no_viewer_files_says_so(client, session, api_key, monkeypatch, tmp_path):
    monkeypatch.setattr(viewer_store, "ASSETS", tmp_path)
    assert (await _publish(client, api_key, _file())).status_code == 200
    await _signed_in(client, session)
    r = await client.get(PAGE)
    assert r.status_code == 200 and "cannot be shown yet" in r.text and "<script" not in r.text


def test_the_file_list_is_not_trusted_blindly(monkeypatch, tmp_path):
    monkeypatch.setattr(viewer_store, "ASSETS", tmp_path)
    (tmp_path / "a.js").write_text("")
    (tmp_path / "a.css").write_text("")
    good = {"kind": "home-viewer", "format": 1, "script": "a.js", "style": "a.css"}

    def look(listing) -> dict | None:
        (tmp_path / "home-viewer.json").write_text(json.dumps(listing))
        return viewer_store.assets()

    assert look(good) == {"script": "/static/home-viewer/a.js", "style": "/static/home-viewer/a.css"}
    for wrong in ({"format": 2}, {"script": "gone.js"}, {"script": "../a.js"}, {"style": None}):
        assert look({**good, **wrong}) is None
    assert look([]) is None


async def test_a_forged_cookie_is_signed_out(client, session, api_key):
    assert (await _publish(client, api_key, _file())).status_code == 200
    client.cookies.set(COOKIE_NAME, "forged")
    assert (await client.get(API)).status_code == 401
