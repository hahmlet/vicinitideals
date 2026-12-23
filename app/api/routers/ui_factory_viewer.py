"""The 3D home viewer: a page of its own for a plan's home (Factory-Sim, DECISIONS O-viewer).

Opened by the big button on the Plans page. Near full screen: a thin bar with
the way back to Plans, and the viewer in all the rest. The viewer is
Factory-Sim's script, a file under ``/static/home-viewer/``; the home itself is
fetched from ``GET /api/factory/plans/{design_key}/viewer``, behind sign-in. The
page carries no inline script or style and says so in its security policy, so
nothing in the published data can run.

The editor account can send a note from the page: words, pictures of the screen
and the page's settings, as one JSON body (app/factory/viewer_note.py). Everything
in it is untrusted. A refusal carries ``why``, plain words the page shows.

Routes: /flats/plans/{design_key}/3d, /flats/plans/{design_key}/3d/feedback (POST)
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.csrf import CSRF_HEADER, validate_csrf_token
from app.api.deps import DBSession
from app.api.routers.ui_factory import _plan
from app.api.routers.ui_helpers import _get_user, templates
from app.factory import viewer_feedback, viewer_note, viewer_store
from app.factory.access import is_editor

logger = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)

#: The policy Factory-Sim tests the viewer with.
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


@router.get("/flats/plans/{design_key}/3d", response_class=HTMLResponse)
async def viewer_page(request: Request, session: DBSession, design_key: str) -> HTMLResponse:
    plan = _plan(design_key)
    user = await _get_user(session, request)
    published = bool(plan) and bool(await viewer_store.stored_sizes(session, design_key))
    return templates.TemplateResponse(
        request,
        "factory/viewer.html",
        {
            "plan": plan,
            "design_key": design_key,
            "published": published,
            "assets": viewer_store.assets() if published else None,
            "data_url": f"/api/factory/plans/{design_key}/viewer",
            "send_url": f"/flats/plans/{design_key}/3d/feedback" if is_editor(user) else None,
        },
        status_code=200 if plan else 404,
        headers={"Content-Security-Policy": POLICY},
    )


async def capped_body(request: Request, most: int) -> bytes | None:
    """The request's body, or None as soon as it passes ``most`` bytes."""
    got = bytearray()
    async for chunk in request.stream():
        if len(got) + len(chunk) > most:
            return None
        got += chunk
    return bytes(got)


def _refused(status: int, why: str) -> JSONResponse:
    return JSONResponse({"why": why}, status_code=status)


def _read_note(raw: bytes) -> tuple[dict | None, str]:
    try:
        note = json.loads(raw)
    except (ValueError, RecursionError):
        return None, "it is not JSON"
    faults = viewer_note.check(note)
    return (None, faults[0]) if faults else (note, "")


@router.post("/flats/plans/{design_key}/3d/feedback")
async def send_feedback(request: Request, session: DBSession, design_key: str) -> JSONResponse:
    user = await _get_user(session, request)
    if user is None or not is_editor(user):
        return _refused(403, "Only the editor's account can send a note from this page.")
    # the site checks the token on HTMX requests only, and this one is a plain fetch
    if not validate_csrf_token(request.headers.get(CSRF_HEADER), str(user.id)):
        return _refused(403, "This page is out of date. Refresh it, then send the note again.")
    if _plan(design_key) is None:
        return _refused(404, "There is no such plan.")
    raw = await capped_body(request, viewer_note.MAX_BODY)
    if raw is None:
        return _refused(413, "The note is too large. Take out a picture, then send it again.")
    note, fault = await run_in_threadpool(_read_note, raw)
    if note is not None and any(
        s["design_key"] != design_key for s in (note["settings"], *(p["settings"] for p in note["pictures"]))
    ):
        note, fault = None, "design_key: is another plan's"
    if note is None:
        logger.warning("plan feedback refused: %s", fault[:300])
        return _refused(422, "The site could not read this note, so it was not kept.")
    try:
        await viewer_feedback.keep(session, design_key, note, user.id, user.email or "")
    except viewer_feedback.BadPicture as e:
        return _refused(422, f"{e} The note was not kept.")
    return JSONResponse({"ok": True})
