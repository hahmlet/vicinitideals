"""FastAPI app entrypoint for the re-modeling CRUD and compute API."""

from __future__ import annotations

import functools
import ipaddress
import logging
import re
import time
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException as FastAPIHTTPException, RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

import app as _pkg
from app.api.routers import ROUTERS

_PROCESS_STARTED_AT = __import__("time").time()
from app.config import settings
from app.observability import (
    PROCESS_TIME_HEADER,
    TRACE_HEADER,
    begin_observation,
    elapsed_ms,
    log_observation,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths that don't require an API key (UI pages, static assets, health)
# ---------------------------------------------------------------------------
_UI_PATH_PREFIXES = (
    "/static/",
    "/favicon.ico",
    "/deals",
    "/models/",
    "/projects/",
    "/opportunities",
    "/listings",
    "/portfolios",
    "/brokers",
    "/dedup",
    "/flats",
    "/settings",
    "/ui/",
    "/ui/panel/",
    "/health",
    # /api/ skips validate_api_key_header because browser HTMX/fetch calls
    # carry a session cookie, not an API key. It is NOT public: the
    # require_auth_for_ui gate demands a signed session OR a valid X-API-Key.
    "/api/",
    "/tools/",
    "/login",
    "/logout",
    "/register",
    "/profile",
    "/forgot-password",
    "/reset-password",
    "/verify-email",
    "/resend-verification",
    "/mock/",
    "/onboarding",
    "/pending-approval",
    "/share/",
    "/d/",
)

# Paths that don't require an authenticated session (public)
_AUTH_EXEMPT_PATHS = (
    "/static/",
    "/favicon.ico",
    "/health",
    "/login",
    "/logout",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/verify-email",
    "/share/",  # guest project document-room access, gated by random share slug
    "/d/",  # guest deal-wide document access, gated by random deal-share slug
)

# Exact /api/ paths reachable with neither a session nor an API key. Each one
# must carry its own proof of origin; keep this list as short as possible.
_API_ANONYMOUS_PATHS = frozenset({
    # Resend inbound-email webhook. Resend cannot send a session or our API
    # key; the route verifies the Svix HMAC signature and fails closed (403)
    # when RESEND_WEBHOOK_SECRET is unset.
    "/api/email-ingest",
    # FLATS nightly staleness (FOLLOWUPS 268): read-only; returns only job
    # timestamps, run ids and an ok flag -- nothing about any lot, user or
    # deal -- so scripts and session-start hooks need no key. Do not add
    # fields to it that are not of that kind.
    "/api/flats/nightly-status",
})

# Paths an authenticated-but-unverified user may still access so they
# can complete verification, finish onboarding, or sign out. Anything
# outside this list (and not already in _AUTH_EXEMPT_PATHS) is gated.
_EMAIL_VERIFICATION_EXEMPT_PATHS = (
    "/verify-email",
    "/verify-email-required",
    "/resend-verification",
    "/profile",
    "/logout",
    "/onboarding",
    "/pending-approval",
    "/invites/",
)

STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_error",
    429: "too_many_requests",
    500: "internal_server_error",
}


def _payload(code: str, message: str, detail: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "detail": detail}


def _resolve_client_ip(request: Request) -> str | None:
    cf_ip = request.headers.get("CF-Connecting-IP")
    if cf_ip:
        return cf_ip.strip()
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()
    if request.client is not None:
        return request.client.host
    return None


@functools.lru_cache(maxsize=8)
def _blocked_networks(raw: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    nets = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))
    return tuple(nets)


def _ip_in_networks(ip: str, networks: tuple) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def _has_valid_api_key(request: Request) -> bool:
    """Constant-time check of the X-API-Key header against the configured key."""
    import hmac

    presented = request.headers.get("X-API-Key")
    expected = settings.vicinitideals_api_key
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented.encode(), expected.encode())


#: All that the Factory key opens: the Materials page of a plan, to read and to
#: change as the editor does, and that page's list, documents and notes under
#: /api/factory (Steph 2027-01-01). Nothing else on the site.
_FACTORY_KEY_OPENS = {
    "GET": re.compile(
        r"/api/factory/plans/[^/]+/materials/(list|db|order)|/flats/plans/[^/]+/materials(/ws|\.csv)?"
    ),
    "POST": re.compile(r"/flats/plans/[^/]+/materials/ws"),
    "PUT": re.compile(r"/api/factory/plans/[^/]+/materials/(list|notes(/[^/]+)?)"),
}


def _has_factory_key(request: Request) -> bool:
    """The X-API-Key is the Factory key and this request is one it opens."""
    import hmac

    presented = request.headers.get("X-API-Key")
    expected = settings.factory_api_key
    opens = _FACTORY_KEY_OPENS.get(request.method)
    if not presented or len(expected) < 32 or opens is None or not opens.fullmatch(request.url.path):
        return False
    return hmac.compare_digest(presented.encode(), expected.encode())


def _is_ui_path(path: str) -> bool:
    """Return True if the path should be served without an API key."""
    return path == "/" or any(path.startswith(p) for p in _UI_PATH_PREFIXES)


class _NoCacheHTMLMiddleware:
    """ASGI middleware: add Cache-Control: no-store to all HTML page responses.

    Prevents browsers from serving stale authenticated page content from cache
    after logout (back-button attack).  Intercepts at the raw ASGI
    http.response.start event so the header is reliably injected before any
    bytes reach the client, regardless of how many BaseHTTPMiddleware layers
    surround this middleware.

    HTMX fragment requests are exempt — they are ephemeral partials, not
    full-page snapshots that a browser would cache and replay.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        is_htmx = any(
            name.lower() == b"hx-request" and value == b"true"
            for name, value in scope.get("headers", [])
        )

        if is_htmx:
            await self.app(scope, receive, send)
            return

        async def send_with_no_cache(message: Any) -> None:
            if message["type"] == "http.response.start":
                raw_headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                content_type = next(
                    (v.decode() for n, v in raw_headers if n.lower() == b"content-type"),
                    "",
                )
                if "text/html" in content_type:
                    raw_headers = [
                        (n, v) for n, v in raw_headers
                        if n.lower() not in (b"cache-control", b"pragma")
                    ]
                    raw_headers.append((b"cache-control", b"no-store"))
                    raw_headers.append((b"pragma", b"no-cache"))
                    message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, send_with_no_cache)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    from app.sentry_setup import init_sentry
    init_sentry()

    _static_dir = Path(_pkg.__file__).parent / "static"

    app = FastAPI(
        title="re-modeling API",
        version="0.1.0",
        summary="CRUD and compute endpoints for real estate deal modeling.",
    )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error on %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_payload(
                "internal_server_error",
                "An unexpected server error occurred.",
                None,
            ),
        )

    # Redis / the Celery broker is down: a plain sentence, not a stack trace.
    # Registered per class so Starlette's MRO lookup picks it over Exception.
    from app.api.queue_errors import (
        BROKER_ERRORS,
        log_queue_unavailable,
        queue_unavailable_response,
    )

    async def handle_queue_unavailable(request: Request, exc: Exception) -> Response:
        log_queue_unavailable(request, exc)
        return queue_unavailable_response(request)

    for _broker_exc in BROKER_ERRORS:
        app.add_exception_handler(_broker_exc, handle_queue_unavailable)

    @app.exception_handler(FastAPIHTTPException)
    async def handle_http_exception(request: Request, exc: FastAPIHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code)
        if code is None:
            code = "client_error" if exc.status_code < 500 else "server_error"

        message = exc.detail if isinstance(exc.detail, str) else str(exc.status_code)
        detail = exc.detail if not isinstance(exc.detail, str) else None
        return JSONResponse(status_code=exc.status_code, content=_payload(code, message, detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(loc) for loc in err["loc"][1:]),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_payload("validation_error", "Request validation failed", errors),
        )

    @app.middleware("http")
    async def validate_user_id_header(request: Request, call_next):
        if not _has_valid_api_key(request):
            return await call_next(request)
        if _is_ui_path(request.url.path):
            return await call_next(request)
        # MCP transport requests don't carry X-User-ID — identity is injected
        # server-side into each tool call via FastApiMCP's http_client.
        if request.url.path.startswith("/mcp"):
            return await call_next(request)

        header_value = request.headers.get("X-User-ID")
        if not header_value:
            return JSONResponse(
                status_code=400,
                content=_payload("bad_request", "Missing X-User-ID header", None),
            )

        try:
            request.state.user_id = str(UUID(header_value))
        except ValueError:
            return JSONResponse(
                status_code=400,
                content=_payload("bad_request", "Invalid X-User-ID header", None),
            )

        return await call_next(request)

    @app.middleware("http")
    async def validate_api_key_header(request: Request, call_next):
        if _is_ui_path(request.url.path):
            return await call_next(request)
        if not _has_valid_api_key(request):
            return JSONResponse(
                status_code=403,
                content=_payload("forbidden", "Invalid API key", None),
            )
        return await call_next(request)

    @app.middleware("http")
    async def attach_observability_headers(request: Request, call_next):
        trace_id, _, started_at_monotonic = begin_observation(request.headers.get(TRACE_HEADER))
        request.state.trace_id = trace_id
        client_ip = _resolve_client_ip(request)
        user_id = request.headers.get("X-User-ID")

        log_observation(
            logger,
            "api_request_started",
            trace_id=trace_id,
            method=request.method,
            path=request.url.path,
            client_ip=client_ip,
            user_id=user_id,
        )

        response = await call_next(request)

        duration_ms = elapsed_ms(started_at_monotonic)
        response.headers[TRACE_HEADER] = trace_id
        response.headers[PROCESS_TIME_HEADER] = str(duration_ms)
        log_observation(
            logger,
            "api_request_completed",
            trace_id=trace_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
            client_ip=client_ip,
            user_id=getattr(request.state, "user_id", None) or user_id,
        )
        return response

    @app.get("/health")
    async def healthcheck() -> dict[str, Any]:
        return _payload("ok", "re-modeling API is healthy", {
            "status": "ok",
            "started_at": _PROCESS_STARTED_AT,
            "version": _pkg.__version__ if hasattr(_pkg, "__version__") else "0.1.0",
        })

    @app.middleware("http")
    async def require_auth_for_ui(request: Request, call_next):
        """Gate every non-public path on a signed session (or, for /api/ and
        /mcp, a valid X-API-Key), and pin the caller's identity.

        Identity rules (read by ``app.api.deps.get_current_user_id``):
        - Valid X-API-Key (MCP, scripts, smoke checks): ``request.state.auth_via``
          is ``"api_key"`` and the X-User-ID header is trusted.
        - The Factory key, on the few paths it opens: ``"factory_key"``; it
          names no user.
        - Signed session cookie: ``request.state.user_id`` is the session's
          user. Any X-User-ID header is ignored, so a browser cannot act as
          another user by sending one.
        - Nothing else identifies a caller. The old unsigned ``vd_user_id``
          cookie is not accepted anywhere (it let any value through).

        Public: auth pages, static assets, /health, guest share links
        (/share/, /d/) and the exact paths in ``_API_ANONYMOUS_PATHS``.

        HTMX fragment requests are NOT exempt from the session check — the
        hx-request header is attacker-settable, and a blanket bypass left
        every /ui mutation route reachable unauthenticated (found 2026-07-08
        by wizard-route tests). Unauthenticated HTMX requests get 401 with an
        HX-Redirect header instead of a 303, so the client does a full-page
        redirect to /login rather than swapping the login page into a
        fragment. htmx processes HX-Redirect before status handling, so the
        401 status is safe. Unauthenticated non-HTMX /api/ calls get a 401
        JSON body.
        """
        path = request.url.path
        is_api = path.startswith("/api/")
        is_htmx = request.headers.get("hx-request") == "true"

        from fastapi.responses import RedirectResponse as _RR, Response as _Resp

        # API-key callers (MCP transport, the MCP server's internal client,
        # scripts, smoke checks) have no session cookie. The key only opens
        # /api/ and /mcp; UI pages still require a session. The Factory key
        # opens the few paths it names, the Materials page among them.
        if (is_api or path.startswith("/mcp")) and _has_valid_api_key(request):
            request.state.auth_via = "api_key"
            return await call_next(request)
        if _has_factory_key(request):
            request.state.auth_via = "factory_key"
            return await call_next(request)

        from app.api.auth import COOKIE_NAME, decode_session_email_verified, decode_session_token
        token = request.cookies.get(COOKIE_NAME)
        session_user_id = decode_session_token(token) if token else None
        if session_user_id is not None:
            # The session, not a header, says who this is.
            request.state.user_id = str(session_user_id)
            request.state.auth_via = "session"

        is_exempt = (
            any(path.startswith(p) for p in _AUTH_EXEMPT_PATHS)
            or path == "/"
            or path in _API_ANONYMOUS_PATHS
        )
        if is_exempt:
            return await call_next(request)

        if session_user_id is not None:
            # Hard email-verification gate. Legacy UUID-only tokens have no
            # claim → bypass (back-compat). Modern signed sessions with
            # ev=False are bounced to the recovery page unless the path is
            # in the verification-exempt list.
            email_verified_claim = decode_session_email_verified(token)
            if email_verified_claim is False and not any(
                path.startswith(p) for p in _EMAIL_VERIFICATION_EXEMPT_PATHS
            ):
                from urllib.parse import quote

                requested_path = request.url.path
                if request.url.query:
                    requested_path = f"{requested_path}?{request.url.query}"
                next_url = quote(requested_path, safe="")
                if is_htmx:
                    return _Resp(
                        status_code=401,
                        headers={"HX-Redirect": f"/verify-email-required?next={next_url}"},
                    )
                if is_api:
                    return JSONResponse(
                        status_code=403,
                        content=_payload("forbidden", "Email verification required", None),
                    )
                return _RR(
                    url=f"/verify-email-required?next={next_url}",
                    status_code=303,
                )
            return await call_next(request)

        if is_htmx:
            return _Resp(
                status_code=401,
                headers={"HX-Redirect": f"/login?next={request.url.path}"},
            )
        if is_api:
            return JSONResponse(
                status_code=401,
                content=_payload("unauthorized", "Authentication required", None),
            )
        return _RR(url=f"/login?next={request.url.path}", status_code=303)

    app.add_middleware(_NoCacheHTMLMiddleware)

    # -----------------------------------------------------------------------
    # Onboarding guard — redirect authenticated users who haven't finished
    # org setup or are pending approval to the appropriate page.
    # -----------------------------------------------------------------------
    _ONBOARDING_GUARD_EXEMPT = (
        "/static/",
        "/favicon.ico",
        "/health",
        "/login",
        "/logout",
        "/register",
        "/forgot-password",
        "/reset-password",
        "/verify-email",
        "/resend-verification",
        "/onboarding",
        "/pending-approval",
        "/api/",
        "/ui/onboarding",
        "/share/",
        "/d/",
    )

    @app.middleware("http")
    async def onboarding_guard(request: Request, call_next):
        path = request.url.path
        is_exempt = any(path.startswith(p) for p in _ONBOARDING_GUARD_EXEMPT) or path == "/"
        is_htmx = request.headers.get("hx-request") == "true"
        if is_exempt:
            return await call_next(request)

        from app.api.auth import decode_session_token, COOKIE_NAME
        from fastapi.responses import RedirectResponse as _RR

        token = request.cookies.get(COOKIE_NAME)
        if not token:
            return await call_next(request)
        user_id = decode_session_token(token)
        if user_id is None:
            return await call_next(request)

        from app.db import AsyncSessionLocal
        from app.models.org import MembershipStatus, User as _User
        async with AsyncSessionLocal() as db:
            user = await db.get(_User, user_id)

        if user is None or not user.is_active:
            return await call_next(request)
        if user.org_id is None:
            if is_htmx:
                return Response(status_code=403, headers={"HX-Redirect": "/onboarding"})
            return _RR(url="/onboarding", status_code=303)
        if user.membership_status == MembershipStatus.PENDING:
            if is_htmx:
                return Response(status_code=403, headers={"HX-Redirect": "/pending-approval"})
            return _RR(url="/pending-approval", status_code=303)

        return await call_next(request)

    # -----------------------------------------------------------------------
    # CSRF protection — validates X-CSRF-Token on all state-mutating requests
    # except auth-flow paths (login, register, forgot-password, etc.).
    # Sets request.state.csrf_token so templates can inject the token into
    # HTMX's hx-headers attribute on the <body> tag.
    # NOTE: intentionally does NOT exempt /api/ — HTMX routes under /api/ are
    # the primary surface this protection covers.
    # -----------------------------------------------------------------------
    _CSRF_EXEMPT_PATHS = (
        "/static/",
        "/favicon.ico",
        "/health",
        "/login",
        "/logout",
        "/register",
        "/forgot-password",
        "/reset-password",
        "/verify-email",
        "/resend-verification",
    )
    _MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    @app.middleware("http")
    async def csrf_protection(request: Request, call_next):
        from app.api.auth import decode_session_token, COOKIE_NAME
        from app.api.csrf import make_csrf_token, validate_csrf_token, CSRF_HEADER

        # Resolve the authenticated user ID (if any) from the signed session cookie.
        token = request.cookies.get(COOKIE_NAME)
        user_id = decode_session_token(token) if token else None
        user_id_str = str(user_id) if user_id else None

        # Always expose the token to templates (empty string when unauthenticated).
        request.state.csrf_token = make_csrf_token(user_id_str) if user_id_str else ""

        # Validate CSRF token on HTMX-initiated mutating requests only.
        # Plain form POSTs and vanilla fetch calls from non-HTMX code are
        # protected by SameSite=Lax session cookies (cross-site POSTs can't
        # carry the session cookie).  HTMX requests carry hx-request:true,
        # a custom header that cross-site attackers cannot set (blocked by
        # CORS preflight), giving us a second CSRF signal.
        is_htmx = request.headers.get("hx-request") == "true"
        path = request.url.path
        is_exempt = any(path.startswith(p) for p in _CSRF_EXEMPT_PATHS) or path == "/"
        if is_htmx and request.method in _MUTATING and not is_exempt:
            if user_id_str is None:
                # Unauthenticated mutating request — let downstream auth handle it.
                return await call_next(request)
            presented = request.headers.get(CSRF_HEADER)
            if not validate_csrf_token(presented, user_id_str):
                return JSONResponse(
                    status_code=403,
                    content=_payload("forbidden", "CSRF token invalid or missing", None),
                )

        return await call_next(request)

    # -----------------------------------------------------------------------
    # Write rate limiting — caps POST/PUT/PATCH/DELETE per user (or IP when
    # unauthenticated) to prevent automated abuse.
    #   Authenticated:   200 writes / minute per user
    #   Unauthenticated: 30 writes / minute per IP
    # -----------------------------------------------------------------------
    @app.middleware("http")
    async def write_rate_limit(request: Request, call_next):
        if request.method not in _MUTATING:
            return await call_next(request)

        from app.api.auth import decode_session_token, COOKIE_NAME
        from app.api.rate_limit import check_rate_limit

        token = request.cookies.get(COOKIE_NAME)
        user_id = decode_session_token(token) if token else None

        if user_id:
            rl_key = f"write_rl:user:{user_id}"
            allowed = await check_rate_limit(rl_key, max_count=200, window_seconds=60)
        else:
            client_ip = _resolve_client_ip(request) or "unknown"
            rl_key = f"write_rl:ip:{client_ip}"
            allowed = await check_rate_limit(rl_key, max_count=30, window_seconds=60)

        if not allowed:
            return JSONResponse(
                status_code=429,
                content=_payload("too_many_requests", "Too many requests — slow down and try again.", None),
                headers={"Retry-After": "60"},
            )

        return await call_next(request)

    # -----------------------------------------------------------------------
    # Network blocklist — refuses clients whose Cloudflare-reported IP falls in
    # settings.blocked_client_networks. Registered after the rate limiter so it
    # runs before it (Starlette runs the last-registered middleware first).
    # -----------------------------------------------------------------------
    @app.middleware("http")
    async def network_blocklist(request: Request, call_next):
        networks = _blocked_networks(settings.blocked_client_networks)
        if networks:
            client_ip = _resolve_client_ip(request)
            if client_ip and _ip_in_networks(client_ip, networks):
                return PlainTextResponse("Forbidden", status_code=403)
        return await call_next(request)

    for router in ROUTERS:
        app.include_router(router, prefix="/api")

    # Auth router — login, logout, register, profile
    from app.api.routers.auth_routes import router as auth_router
    app.include_router(auth_router)

    # UI router — HTML pages, no API key required
    from app.api.routers.ui_model_builder import router as ui_model_builder_router
    app.include_router(ui_model_builder_router)

    # Settings/billing/vehicle sub-router (Phase 2a split)
    from app.api.routers.ui_settings import router as ui_settings_router
    app.include_router(ui_settings_router)

    # Listings/brokers/dedup sub-router (Phase 2a split)
    from app.api.routers.ui_data_intel import router as ui_data_intel_router
    app.include_router(ui_data_intel_router)

    # Portfolios + saved-filters sub-router (Phase 2a split)
    from app.api.routers.ui_portfolios import router as ui_portfolios_router
    app.include_router(ui_portfolios_router)

    # Deals pipeline + opportunities sub-router (Phase 2a split)
    from app.api.routers.ui_deals_pipeline import router as ui_deals_pipeline_router
    app.include_router(ui_deals_pipeline_router)

    # Model outputs sub-router (Phase 2a split)
    from app.api.routers.ui_model_outputs import router as ui_model_outputs_router
    app.include_router(ui_model_outputs_router)

    # Wizards sub-router (Phase 2a split)
    from app.api.routers.ui_wizards import router as ui_wizards_router
    app.include_router(ui_wizards_router)

    # Document-room sub-router (per-project file upload/download/view)
    from app.api.routers.ui_documents import router as ui_documents_router
    app.include_router(ui_documents_router)

    # Email ingest UI router — inbox and review pages, no /api prefix
    from app.api.routers.email_ingest import ui_router as email_ingest_ui_router
    app.include_router(email_ingest_ui_router)

    # Factory pages (Factory-Sim, DECISIONS O-pages): the Materials view under
    # each plan and its API. Ahead of ui_flats, whose catch-all
    # /flats/{layer_id:path} would otherwise take /flats/plans/{key}/materials.
    from app.api.routers.ui_factory import router as ui_factory_router
    from app.api.routers.factory_api import router as factory_api_router
    from app.api.routers.ui_factory_costs import router as ui_factory_costs_router
    app.include_router(ui_factory_router)
    app.include_router(factory_api_router)
    # The Factory tab (running costs), /flats/factory -- also ahead of the catch-all.
    app.include_router(ui_factory_costs_router)

    # FLATS page check — numbers against the printed page. Ahead of ui_flats,
    # whose catch-all /flats/{layer_id:path} would otherwise take /flats/check.
    from app.api.routers.ui_flats_check import router as ui_flats_check_router
    app.include_router(ui_flats_check_router)

    # Warm the FLATS pages' caches off the event loop, so the first opening
    # after a deploy is not a cold start; startup and the health check do not
    # wait for it. One thread, the page people open first at the front: four
    # threads took turns on the one interpreter, so none was ready for over a
    # minute, and each read the whole rule set for itself (FOLLOWUPS 581).
    # Every worker process runs this for its own memory.
    def _warm_flats_check() -> None:
        import threading

        from app.api.routers.ui_flats import warm_reading
        from app.api.routers.ui_flats_check import warm, warm_cities
        from app.api.routers.ui_flats_code import warm as warm_code
        from flats.provenance import spelling
        from flats.provenance.store import freeze

        # Before any thread asks the store anything.
        freeze()

        def in_order() -> None:
            for name, step in (
                ("check", warm), ("cities", warm_cities), ("code", warm_code), ("reading", warm_reading),
                ("spelling", spelling.warm),
            ):
                started = time.monotonic()
                try:
                    step()
                except Exception:  # noqa: BLE001 -- warming is best effort; the page then does the work itself
                    logger.warning("FLATS start-up warming: %s failed", name, exc_info=True)
                else:
                    logger.info("FLATS start-up warming: %s ready in %.1f s", name, time.monotonic() - started)

        threading.Thread(target=in_order, name="flats-warm", daemon=True).start()

    app.router.add_event_handler("startup", _warm_flats_check)

    # FLATS unknowns — approve each kind of flag's numbers and the colour rule.
    # Ahead of ui_flats for the same catch-all reason.
    from app.api.routers.ui_flats_flags import router as ui_flats_flags_router
    app.include_router(ui_flats_flags_router)

    # FLATS code library — the stored ordinances as readable text. Ahead of
    # ui_flats for the same catch-all reason.
    from app.api.routers.ui_flats_code import router as ui_flats_code_router
    app.include_router(ui_flats_code_router)

    # FLATS rule review — read-only pages over the encoded zoning standards
    from app.api.routers.ui_flats import router as ui_flats_router
    app.include_router(ui_flats_router)

    # FLATS property lookup for agents — JSON, in the schema, so the MCP server below exposes it.
    from app.api.routers.flats_api import router as flats_api_router
    app.include_router(flats_api_router)

    # Static files (CSS, etc.) — must be mounted after routes
    if _static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

    # MCP server — exposes JSON API routes as tools for agent workflows.
    # UI routers are excluded automatically (include_in_schema=False on all ui_* routers).
    # "ingest" excluded: it only triggers scrapers, not useful for agent queries.
    # /mcp is NOT in _UI_PATH_PREFIXES so validate_api_key_header middleware runs.
    # User identity is injected server-side via http_client so MCP clients cannot
    # spoof X-User-ID (headers=[] prevents any client header from being forwarded).
    if settings.mcp_user_id:
        import httpx as _httpx
        from fastapi_mcp import FastApiMCP
        # ASGI transport: calls FastAPI directly (no HTTP round-trip).
        # base_url is required by httpx but arbitrary since ASGI bypasses DNS.
        # X-User-ID injected here so MCP clients cannot supply their own identity.
        _mcp_client = _httpx.AsyncClient(
            transport=_httpx.ASGITransport(app=app),
            base_url="http://localhost",
            # The API key authenticates these internal calls to /api/; without
            # it the /api/ gate answers 401.
            headers={
                "X-User-ID": settings.mcp_user_id,
                "X-API-Key": settings.vicinitideals_api_key,
            },
        )
        FastApiMCP(
            app,
            name="VicinitiDeals",
            description="Real estate deal underwriting and financial modeling platform",
            exclude_tags=["ingest"],
            http_client=_mcp_client,
            headers=[],
        ).mount_http()

    return app


app = create_app()

__all__ = ["app", "create_app"]
