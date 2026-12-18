"""Document-room UI router — per-project file upload / download / view.

Phase 1 of the document-room module: a project-scoped "document view" (an
Explorer-style list) with multi-file upload, single + bulk download (zipped),
inline view of PDFs/images, archive + recover, and hard delete.

Mounted without an ``/api`` prefix (like the other ``ui_*`` routers). The
full-page route lives under ``/projects/...`` (added to ``_UI_PATH_PREFIXES`` in
``app/api/main.py`` so it bypasses the API-key gate but still requires a
session); HTMX partials + file streams live under ``/ui/...``.

Org isolation: ``projects`` has no ``org_id`` of its own — it is resolved
through Scenario→Deal. Each :class:`Document` denormalizes ``org_id`` so
document-level routes can scope directly. All access funnels through
``_require_project`` / ``_require_document`` which 404 on any cross-org attempt.
"""

from __future__ import annotations

import html
import io
import os
import secrets
import zipfile
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy import func, select

from app.api.deps import DBSession, require_own_deal
from app.api.routers.ui_helpers import (
    _base_ctx,
    _get_counts,
    _get_user,
    templates,
)
from app.config import settings
from app.models.deal import Deal, Scenario
from app.models.document import (
    DealShare,
    Document,
    DocumentPreviewStatus,
    DocumentShare,
    DocumentStage,
    DocumentStatus,
    DocumentTask,
    DocumentTaskStatus,
)
from app.models.milestone import Milestone
from app.models.project import Project
from app.storage.documents import (
    build_storage_key,
    delete_document,
    open_document,
    save_document,
)

router = APIRouter(include_in_schema=False, dependencies=[Depends(require_own_deal)])

# Extensions the browser can render inline without conversion.
_INLINE_MEDIA: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}

# Office formats that get a server-side PDF preview (Phase 1b conversion).
_PREVIEW_EXTS = {".doc", ".docx", ".xls", ".xlsx"}

_EXT_ICONS: dict[str, str] = {
    ".pdf": "📕",
    ".doc": "📘", ".docx": "📘",
    ".xls": "📗", ".xlsx": "📗",
    ".jpg": "🖼️", ".jpeg": "🖼️", ".png": "🖼️",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ext(filename: str) -> str:
    return os.path.splitext(filename or "")[1].lower()


def _safe_header_filename(name: str) -> str:
    """Sanitize a filename for use in a Content-Disposition header."""
    cleaned = (name or "file").replace("\r", "").replace("\n", "").replace('"', "")
    return cleaned[:255] or "file"


def _sanitize_filename(name: str) -> str:
    """Normalize an uploaded filename before persisting (defense-in-depth).

    Strips path components and any HTML/quote/control characters so a stored
    name can never carry markup into a rendered page or break headers/zip
    entries — independent of any client-side escaping at display time.
    """
    # Drop any directory parts a client may send (e.g. "../etc", "C:\\x\\y").
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    # Remove control chars and characters that enable markup/quote injection.
    base = "".join(c for c in base if c.isprintable() and c not in '<>:"\'`')
    base = base.strip(". ")  # no leading/trailing dots or spaces
    return base[:255]


# ── Enforced naming scheme ───────────────────────────────────────────────────
# Displayed/downloaded name = "Project - Task - Label - Stage - MM-DD-YYYY.ext".
# The stored `filename` keeps the original upload name (audit); the scheme name
# is computed at render time so toggling stage or moving tasks renames for free.

_WIN_FORBIDDEN = set('<>:"/\\|?*')
_STAGE_LABEL = {DocumentStage.draft: "Draft", DocumentStage.final: "Final"}


def _safe_component(s: str) -> str:
    """Make one filename segment legal on iOS + Windows.

    Drops path separators, the Windows-reserved characters (``<>:"/\\|?*``) and
    control chars, collapses whitespace, and trims leading/trailing dots/spaces
    (Windows rejects trailing dot/space).
    """
    cleaned = "".join(
        " " if (c in _WIN_FORBIDDEN or ord(c) < 32) else c for c in (s or "")
    )
    cleaned = " ".join(cleaned.split()).strip(" .")
    return cleaned[:80]


def _doc_stage(doc: Document) -> DocumentStage:
    v = doc.stage
    return v if isinstance(v, DocumentStage) else DocumentStage(str(v))


def _scheme_name(
    project_name: str, task_title: str, name_label: str,
    stage: DocumentStage, when, ext: str,
) -> str:
    parts = [
        _safe_component(project_name) or "Project",
        _safe_component(task_title) or "Misc.",
        _safe_component(name_label) or "Document",
        _STAGE_LABEL.get(stage, "Draft"),
        f"{when:%m-%d-%Y}" if when else "",
    ]
    base = " - ".join(p for p in parts if p)[:240]
    return f"{base}{ext}"


def _doc_display_name(doc: Document, project_name: str, task_title: str) -> str:
    return _scheme_name(
        project_name, task_title, doc.name_label or "",
        _doc_stage(doc), doc.created_at, _ext(doc.filename),
    )


def _fmt_date(d) -> str:
    """Portable 'Mon D, YYYY' (no platform-specific %-d)."""
    return f"{d:%b} {d.day}, {d.year}"


def _fmt_datetime(dt) -> str:
    """Portable 'Mon D, YYYY H:MM AM/PM' (no platform-specific %-d/%-I)."""
    hour = ((dt.hour - 1) % 12) + 1
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{dt:%b} {dt.day}, {dt.year} {hour}:{dt.minute:02d} {ampm}"


def _human_size(num: int) -> str:
    size = float(num or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _doc_vm(doc: Document, project_name: str = "", task_title: str = "") -> dict:
    ext = _ext(doc.filename)
    stage = _doc_stage(doc)
    return {
        "id": str(doc.id),
        "filename": doc.filename,  # original upload name (audit)
        "display_name": _doc_display_name(doc, project_name, task_title),
        "name_label": doc.name_label or "",
        "stage": stage.value,
        "task_id": str(doc.task_id) if doc.task_id else "",
        "ext": ext,
        "icon": _EXT_ICONS.get(ext, "📄"),
        "size_human": _human_size(doc.size_bytes),
        "created_fmt": _fmt_datetime(doc.created_at) if doc.created_at else "—",
        "viewable": ext in _INLINE_MEDIA or doc.preview_status == DocumentPreviewStatus.ready,
        "status": doc.status.value if hasattr(doc.status, "value") else doc.status,
    }


async def _task_title_map(
    session: DBSession, org_id: UUID, project_id: UUID
) -> dict[UUID, str]:
    rows = (
        await session.execute(
            select(DocumentTask.id, DocumentTask.title).where(
                DocumentTask.org_id == org_id, DocumentTask.project_id == project_id
            )
        )
    ).all()
    return {r[0]: r[1] for r in rows}


async def _doc_vms(
    session: DBSession, org_id: UUID, project, docs: list[Document]
) -> list[dict]:
    """Build doc view-models with their scheme display names resolved."""
    tmap = await _task_title_map(session, org_id, project.id)
    return [_doc_vm(d, project.name, tmap.get(d.task_id, "Misc.")) for d in docs]


async def _doc_download_name(session: DBSession, doc: Document) -> str:
    """The scheme name used for downloads / zip entries (project · task · …)."""
    project = await session.get(Project, doc.project_id)
    pname = project.name if project else "Project"
    title = "Misc."
    if doc.task_id:
        task = await session.get(DocumentTask, doc.task_id)
        if task:
            title = task.title
    return _doc_display_name(doc, pname, title)


def _zip_add(zf: zipfile.ZipFile, seen: dict[str, int], path: str, data: bytes) -> None:
    """Write ``data`` at ``path``, de-colliding duplicate names in the archive."""
    if path in seen:
        seen[path] += 1
        stem, ext = os.path.splitext(path)
        path = f"{stem} ({seen[path]}){ext}"
    else:
        seen[path] = 0
    zf.writestr(path, data)


async def _write_project_docs_to_zip(
    zf: zipfile.ZipFile, seen: dict[str, int],
    session: DBSession, org_id: UUID, project, *, prefix: str = "",
) -> int:
    """Write a project's active docs into ``zf`` under ``{prefix}{Task}/{name}``.

    Returns the number of files written. Names use the enforced scheme.
    """
    docs = await _load_docs(session, org_id, project.id, "active")
    tmap = await _task_title_map(session, org_id, project.id)
    written = 0
    for d in docs:
        task_title = tmap.get(d.task_id, "Misc.")
        folder = f"{prefix}{_safe_component(task_title) or 'Misc.'}/"
        name = _doc_display_name(d, project.name, task_title)
        try:
            _zip_add(zf, seen, folder + name, open_document(d.storage_key))
            written += 1
        except FileNotFoundError:
            continue
    # A notes.txt per task that has notes (formatting flattened to plain text).
    for task in await _load_tasks(session, org_id, project.id, "all"):
        text = _notes_html_to_text(task.notes)
        if not text:
            continue
        folder = f"{prefix}{_safe_component(task.title) or 'Misc.'}/"
        body = text.replace("\n", "\r\n").encode("utf-8")
        _zip_add(zf, seen, folder + "notes.txt", body)
    return written


def _zip_streaming_response(buf: io.BytesIO, filename: str) -> StreamingResponse:
    buf.seek(0)
    safe = _safe_header_filename(filename) or "documents.zip"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


async def _build_deal_zip(
    session: DBSession, org_id: UUID, deal_name: str, projects: list
) -> StreamingResponse:
    """Whole-deal archive, foldered Deal → Project → Task → file."""
    buf = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in projects:
            await _write_project_docs_to_zip(
                zf, seen, session, org_id, p,
                prefix=f"{_safe_component(p.name) or 'Project'}/",
            )
    safe_deal = (_safe_component(deal_name) or "deal").replace(" ", "_")
    return _zip_streaming_response(buf, f"{safe_deal}.zip")


async def _task_options(
    session: DBSession, org_id: UUID, project_id: UUID
) -> list[dict]:
    """Task picker options for the upload modal + per-row move control."""
    rows = (
        await session.execute(
            select(DocumentTask.id, DocumentTask.title)
            .where(DocumentTask.org_id == org_id, DocumentTask.project_id == project_id)
            .order_by(func.lower(DocumentTask.title).asc())
        )
    ).all()
    return [{"id": str(r[0]), "title": r[1]} for r in rows]


async def _get_or_create_misc_task(
    session: DBSession, org_id: UUID, project_id: UUID
) -> DocumentTask:
    """Every document must live in a task; the catch-all is 'Misc.'."""
    existing = (
        await session.execute(
            select(DocumentTask).where(
                DocumentTask.org_id == org_id,
                DocumentTask.project_id == project_id,
                func.lower(DocumentTask.title) == "misc.",
            )
        )
    ).scalars().first()
    if existing is not None:
        return existing
    task = DocumentTask(org_id=org_id, project_id=project_id, title="Misc.")
    session.add(task)
    await session.flush()
    return task


async def _resolve_task_choice(
    session: DBSession, org_id: UUID, project_id: UUID,
    choice: str, new_title: str, new_cache: dict[str, UUID],
) -> UUID:
    """Map an upload row's task choice to a task id.

    ``__new__`` creates (or reuses) a task named ``new_title``; a UUID selects an
    existing task (validated against the project); anything else → 'Misc.'.
    """
    choice = (choice or "").strip()
    if choice == "__new__":
        title = _safe_component(new_title) or "Untitled"
        key = title.lower()
        if key in new_cache:
            return new_cache[key]
        existing = (
            await session.execute(
                select(DocumentTask).where(
                    DocumentTask.org_id == org_id,
                    DocumentTask.project_id == project_id,
                    func.lower(DocumentTask.title) == key,
                )
            )
        ).scalars().first()
        if existing is not None:
            new_cache[key] = existing.id
            return existing.id
        task = DocumentTask(org_id=org_id, project_id=project_id, title=title)
        session.add(task)
        await session.flush()
        new_cache[key] = task.id
        return task.id
    if choice and choice != "__misc__":
        try:
            tid = UUID(choice)
        except ValueError:
            tid = None
        if tid is not None:
            task = await session.get(DocumentTask, tid)
            if task and task.org_id == org_id and task.project_id == project_id:
                return task.id
    misc = await _get_or_create_misc_task(session, org_id, project_id)
    return misc.id


async def _project_org_id(session: DBSession, project_id: UUID) -> UUID | None:
    """Resolve a project's owning org via Scenario→Deal."""
    stmt = (
        select(Deal.org_id)
        .join(Scenario, Scenario.deal_id == Deal.id)
        .join(Project, Project.scenario_id == Scenario.id)
        .where(Project.id == project_id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _require_project(session: DBSession, request: Request, project_id: UUID):
    """Return (user, org_id, project) or raise 404 (also for cross-org access)."""
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    user = await _get_user(session, request)
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Not found")
    org_id = await _project_org_id(session, project_id)
    if settings.org_isolation_enabled:
        user_org = getattr(user, "org_id", None)
        if user_org is None or org_id is None or org_id != user_org:
            raise HTTPException(status_code=404, detail="Not found")
    return user, org_id, project


async def _require_document(session: DBSession, request: Request, document_id: UUID):
    """Return (user, document) or raise 404 (also for cross-org access)."""
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    user = await _get_user(session, request)
    doc = await session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Not found")
    if settings.org_isolation_enabled:
        user_org = getattr(user, "org_id", None)
        if user_org is None or doc.org_id != user_org:
            raise HTTPException(status_code=404, detail="Not found")
    return user, doc


def _label_default(filename: str) -> str:
    """Default name component = upload stem (extension stripped)."""
    return os.path.splitext(filename or "")[0]


async def _save_uploads(
    session: DBSession,
    org_id: UUID,
    project_id: UUID,
    files: list[UploadFile],
    user_id: UUID | None,
    *,
    labels: list[str] | None = None,
    stages: list[str] | None = None,
    task_choices: list[str] | None = None,
    new_titles: list[str] | None = None,
    forced_task_id: UUID | None = None,
) -> tuple[list[str], list[Document]]:
    """Validate + persist uploaded files; return (errors, docs-needing-preview).

    Per-file metadata arrays (``labels``/``stages``/``task_choices``/
    ``new_titles``) align by index with ``files``. When ``forced_task_id`` is
    set (task-view upload) the task choice is ignored and every file lands there.
    Files that fail validation still consume their index so later files stay
    aligned with their metadata. Does NOT commit.
    """
    allowed = settings.document_allowed_extensions_set
    max_bytes = settings.document_max_size_bytes
    labels = labels or []
    stages = stages or []
    task_choices = task_choices or []
    new_titles = new_titles or []
    errors: list[str] = []
    created_for_preview: list[Document] = []
    new_cache: dict[str, UUID] = {}

    def _at(arr: list[str], i: int) -> str:
        return arr[i] if i < len(arr) else ""

    for i, up in enumerate(files):
        name = _sanitize_filename(up.filename or "")
        if not name:
            continue
        ext = _ext(name)
        if ext not in allowed:
            errors.append(f"{name}: file type not allowed")
            continue
        content = await up.read()
        if not content:
            errors.append(f"{name}: empty file skipped")
            continue
        if len(content) > max_bytes:
            errors.append(f"{name}: exceeds {max_bytes // (1024 * 1024)} MB limit")
            continue

        # Resolve target task.
        if forced_task_id is not None:
            task_id = forced_task_id
        else:
            task_id = await _resolve_task_choice(
                session, org_id, project_id,
                _at(task_choices, i), _at(new_titles, i), new_cache,
            )

        label = _safe_component(_at(labels, i)) or _label_default(name) or "Document"
        stage_raw = (_at(stages, i) or "").strip().lower()
        stage = DocumentStage.final if stage_raw == "final" else DocumentStage.draft

        key = build_storage_key(org_id, project_id, name)
        sha = save_document(key, content)
        needs_preview = ext in _PREVIEW_EXTS
        doc = Document(
            org_id=org_id,
            project_id=project_id,
            task_id=task_id,
            filename=name[:512],
            name_label=label[:512],
            stage=stage,
            content_type=(up.content_type or None),
            size_bytes=len(content),
            sha256=sha,
            storage_key=key,
            status=DocumentStatus.active,
            preview_status=(
                DocumentPreviewStatus.pending if needs_preview else DocumentPreviewStatus.none
            ),
            uploaded_by_user_id=user_id,
        )
        session.add(doc)
        if needs_preview:
            created_for_preview.append(doc)
    return errors, created_for_preview


def _enqueue_previews(docs: list[Document]) -> None:
    """Queue Office→PDF conversion for newly uploaded docs (best-effort).

    A broker outage must never fail the upload itself — the original file is
    already saved and downloadable; the preview is a bonus.
    """
    if not docs:
        return
    try:
        from app.tasks.document_preview import convert_document_preview

        for d in docs:
            convert_document_preview.delay(str(d.id))
    except Exception:
        pass


_SORT_FIELDS = {"name", "size", "date"}


def _parse_iso_date(s: str | None):
    if not s:
        return None
    try:
        return date.fromisoformat(s.strip())
    except (ValueError, AttributeError):
        return None


def _doc_query(
    *, sort: str = "date", direction: str = "desc",
    ext: str = "", date_from: str = "", date_to: str = "",
) -> dict:
    """Normalize the doc list view-state (sort + filters) into a context dict
    that templates echo back into links / hx-vals so swaps preserve state."""
    sort = sort if sort in _SORT_FIELDS else "date"
    direction = "asc" if direction == "asc" else "desc"
    e = (ext or "").strip().lower().lstrip(".")
    return {
        "sort": sort,
        "direction": direction,
        "ext": f".{e}" if e else "",
        "date_from": (date_from or "").strip(),
        "date_to": (date_to or "").strip(),
    }


async def _distinct_exts(session: DBSession, org_id: UUID, project_id: UUID) -> list[str]:
    """Extensions (with dot, lowercased) present across a project's documents —
    drives the filter dropdown. Spans both active + archived so the option list
    is stable when toggling tabs."""
    rows = (
        await session.execute(
            select(Document.filename).where(
                Document.org_id == org_id, Document.project_id == project_id
            )
        )
    ).scalars().all()
    return sorted({_ext(f) for f in rows if _ext(f)})


async def _load_docs(
    session: DBSession,
    org_id: UUID,
    project_id: UUID,
    show: str,
    q: dict | None = None,
):
    q = q or _doc_query()
    status = DocumentStatus.archived if show == "archived" else DocumentStatus.active
    stmt = select(Document).where(
        Document.org_id == org_id,
        Document.project_id == project_id,
        Document.status == status,
    )
    # Extension filter (filename ends with the chosen ".ext").
    if q.get("ext"):
        stmt = stmt.where(func.lower(Document.filename).like(f"%{q['ext']}"))
    # Upload date range (inclusive on both ends, by calendar day, UTC).
    df = _parse_iso_date(q.get("date_from"))
    if df is not None:
        stmt = stmt.where(
            Document.created_at >= datetime(df.year, df.month, df.day, tzinfo=timezone.utc)
        )
    dt = _parse_iso_date(q.get("date_to"))
    if dt is not None:
        end = datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc) + timedelta(days=1)
        stmt = stmt.where(Document.created_at < end)
    # Sort.
    if q.get("sort") == "name":
        col = func.lower(Document.filename)
    elif q.get("sort") == "size":
        col = Document.size_bytes
    else:
        col = Document.created_at
    stmt = stmt.order_by(col.asc() if q.get("direction") == "asc" else col.desc())
    return list((await session.execute(stmt)).scalars().all())


async def _deal_for_project(session: DBSession, project: Project) -> Deal | None:
    stmt = (
        select(Deal)
        .join(Scenario, Scenario.deal_id == Deal.id)
        .where(Scenario.id == project.scenario_id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _panel_response(
    request: Request,
    session: DBSession,
    org_id: UUID,
    project,
    docs: list[Document],
    show: str,
    q: dict,
    available_exts: list[str],
    errors: list[str] | None = None,
):
    """Render the full document panel (toolbar + filters + sortable table).
    Used as the single swap region for tab/sort/filter/upload/bulk changes."""
    return templates.TemplateResponse(
        request,
        "partials/document_panel.html",
        {
            "project_id": str(project.id),
            "project_name": project.name,
            "documents": await _doc_vms(session, org_id, project, docs),
            "task_options": await _task_options(session, org_id, project.id),
            "show": show,
            "q": q,
            "available_exts": available_exts,
            "upload_errors": errors or [],
            "allowed_ext": ",".join(sorted(settings.document_allowed_extensions_set)),
            "max_size_mb": settings.document_max_size_bytes // (1024 * 1024),
        },
    )


# ---------------------------------------------------------------------------
# Full page
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/documents", response_class=HTMLResponse)
async def documents_page(
    request: Request,
    project_id: UUID,
    session: DBSession,
    show: str = Query(default="active"),
    view: str = Query(default="documents"),
    status: str = Query(default="all"),
    sort: str = Query(default="date"),
    direction: str = Query(default="desc"),
    ext: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    dedup_count, conflicts_count = await _get_counts(session)
    deal = await _deal_for_project(session, project)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    docs = await _load_docs(session, org_id, project_id, show, q)
    available_exts = await _distinct_exts(session, org_id, project_id)

    task_vms: list[dict] = []
    milestone_options: list[dict] = []
    if view == "tasks":
        mm = await _milestone_map(session, project_id)
        milestone_options = _milestone_options(mm)
        task_vms = await _build_task_vms(session, org_id, project_id, status, mm)

    return templates.TemplateResponse(
        request,
        "documents.html",
        {
            **_base_ctx(user, dedup_count, active_nav="deals", conflicts_count=conflicts_count),
            "project": project,
            "project_id": str(project_id),
            "project_name": project.name,
            "deal_id": str(deal.id) if deal else None,
            "deal_name": deal.name if deal else "Deal",
            "documents": await _doc_vms(session, org_id, project, docs),
            "show": show,
            "view": view,
            "status": status,
            "q": q,
            "available_exts": available_exts,
            "tasks": task_vms,
            "task_options": await _task_options(session, org_id, project_id),
            "milestone_options": milestone_options,
            "max_size_mb": settings.document_max_size_bytes // (1024 * 1024),
            "allowed_ext": ",".join(sorted(settings.document_allowed_extensions_set)),
        },
    )


# ---------------------------------------------------------------------------
# HTMX partials
# ---------------------------------------------------------------------------

@router.get("/ui/projects/{project_id}/documents/rows", response_class=HTMLResponse)
async def documents_rows(
    request: Request,
    project_id: UUID,
    session: DBSession,
    show: str = Query(default="active"),
    sort: str = Query(default="date"),
    direction: str = Query(default="desc"),
    ext: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    docs = await _load_docs(session, org_id, project_id, show, q)
    available_exts = await _distinct_exts(session, org_id, project_id)
    return await _panel_response(request, session, org_id, project, docs, show, q, available_exts)


@router.post("/ui/projects/{project_id}/documents/upload", response_class=HTMLResponse)
async def documents_upload(
    request: Request,
    project_id: UUID,
    session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
    task_choice: list[str] = Form(default=[]),
    new_task: list[str] = Form(default=[]),
    show: str = Form(default="active"),
    sort: str = Form(default="date"),
    direction: str = Form(default="desc"),
    ext: str = Form(default=""),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    errors, created_for_preview = await _save_uploads(
        session, org_id, project_id, files, getattr(user, "id", None),
        labels=name_label, stages=stage, task_choices=task_choice, new_titles=new_task,
    )
    await session.commit()
    _enqueue_previews(created_for_preview)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    docs = await _load_docs(session, org_id, project_id, show, q)
    available_exts = await _distinct_exts(session, org_id, project_id)
    return await _panel_response(
        request, session, org_id, project, docs, show, q, available_exts, errors
    )


@router.post("/ui/projects/{project_id}/documents/bulk", response_class=HTMLResponse)
async def documents_bulk(
    request: Request,
    project_id: UUID,
    session: DBSession,
    action: str = Form(...),
    ids: list[UUID] = Form(default=[]),
    task_choice: str = Form(default=""),
    new_task: str = Form(default=""),
    view: str = Form(default="documents"),
    status: str = Form(default="all"),
    show: str = Form(default="active"),
    sort: str = Form(default="date"),
    direction: str = Form(default="desc"),
    ext: str = Form(default=""),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
) -> HTMLResponse:
    """Bulk archive / recover / delete / move the selected documents.

    Re-renders the document panel (``view='documents'``) or the task list
    (``view='tasks'``) so the same action works from either tab. Bulk *download*
    is a separate GET (``/documents/zip``) so the browser handles the file save
    instead of HTMX trying to swap a binary body.
    """
    user, org_id, project = await _require_project(session, request, project_id)
    selected: list[Document] = []
    if ids:
        stmt = select(Document).where(
            Document.id.in_(ids),
            Document.org_id == org_id,
            Document.project_id == project_id,
        )
        selected = list((await session.execute(stmt)).scalars().all())

    now = datetime.now(timezone.utc)
    if action == "archive":
        for d in selected:
            d.status = DocumentStatus.archived
            d.archived_at = now
    elif action == "recover":
        for d in selected:
            d.status = DocumentStatus.active
            d.archived_at = None
    elif action == "delete":
        for d in selected:
            delete_document(d.storage_key)
            if d.preview_key:
                delete_document(d.preview_key)
            await session.delete(d)
    elif action == "move":
        # One shared cache so a "create new task" choice yields a single task.
        new_cache: dict[str, UUID] = {}
        target_task = await _resolve_task_choice(
            session, org_id, project_id, task_choice, new_task, new_cache
        )
        for d in selected:
            d.task_id = target_task
    else:
        raise HTTPException(status_code=400, detail="Unknown bulk action")

    await session.commit()
    if view == "tasks":
        return await _tasks_list_response(request, session, org_id, project_id, status)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    docs = await _load_docs(session, org_id, project_id, show, q)
    available_exts = await _distinct_exts(session, org_id, project_id)
    return await _panel_response(request, session, org_id, project, docs, show, q, available_exts)


async def _panel_after_doc_change(
    request, session, org_id, project, *,
    show, sort, direction, ext, date_from, date_to,
):
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    docs = await _load_docs(session, org_id, project.id, show, q)
    available_exts = await _distinct_exts(session, org_id, project.id)
    return await _panel_response(request, session, org_id, project, docs, show, q, available_exts)


@router.post("/ui/documents/{document_id}/stage", response_class=HTMLResponse)
async def document_set_stage(
    request: Request,
    document_id: UUID,
    session: DBSession,
    stage: str = Form(...),
    show: str = Form(default="active"),
    sort: str = Form(default="date"),
    direction: str = Form(default="desc"),
    ext: str = Form(default=""),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
) -> HTMLResponse:
    """Toggle a document's Draft/Final stage — no re-upload, renames for free."""
    user, doc = await _require_document(session, request, document_id)
    doc.stage = DocumentStage.final if stage.strip().lower() == "final" else DocumentStage.draft
    await session.commit()
    project = await session.get(Project, doc.project_id)
    return await _panel_after_doc_change(
        request, session, doc.org_id, project,
        show=show, sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to,
    )


@router.post("/ui/documents/{document_id}/move", response_class=HTMLResponse)
async def document_move(
    request: Request,
    document_id: UUID,
    session: DBSession,
    task_choice: str = Form(...),
    new_task: str = Form(default=""),
    show: str = Form(default="active"),
    sort: str = Form(default="date"),
    direction: str = Form(default="desc"),
    ext: str = Form(default=""),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
) -> HTMLResponse:
    """Move a document to another task (or 'Misc.'). Stage is retained; the
    displayed name updates to the new task automatically."""
    user, doc = await _require_document(session, request, document_id)
    doc.task_id = await _resolve_task_choice(
        session, doc.org_id, doc.project_id, task_choice, new_task, {}
    )
    await session.commit()
    project = await session.get(Project, doc.project_id)
    return await _panel_after_doc_change(
        request, session, doc.org_id, project,
        show=show, sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to,
    )


# ---------------------------------------------------------------------------
# File streams (download / view / zip)
# ---------------------------------------------------------------------------

def _read_or_404(storage_key: str) -> bytes:
    """Read a stored file; a metadata row whose file is gone is a 404, not a 500."""
    try:
        return open_document(storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="File missing")


@router.get("/ui/documents/{document_id}/download")
async def document_download(
    request: Request, document_id: UUID, session: DBSession
) -> StreamingResponse:
    user, doc = await _require_document(session, request, document_id)
    content = _read_or_404(doc.storage_key)
    dl_name = await _doc_download_name(session, doc)
    return StreamingResponse(
        iter([content]),
        media_type=doc.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{_safe_header_filename(dl_name)}"'
        },
    )


@router.get("/ui/documents/{document_id}/view")
async def document_view(request: Request, document_id: UUID, session: DBSession):
    user, doc = await _require_document(session, request, document_id)
    # Converted Office preview (Phase 1b) takes precedence when ready.
    if doc.preview_status == DocumentPreviewStatus.ready and doc.preview_key:
        content = _read_or_404(doc.preview_key)
        return StreamingResponse(
            iter([content]),
            media_type="application/pdf",
            headers={"Content-Disposition": 'inline; filename="preview.pdf"'},
        )
    ext = _ext(doc.filename)
    if ext in _INLINE_MEDIA:
        content = _read_or_404(doc.storage_key)
        return StreamingResponse(
            iter([content]),
            media_type=_INLINE_MEDIA[ext],
            headers={
                "Content-Disposition": f'inline; filename="{_safe_header_filename(doc.filename)}"'
            },
        )
    # No native preview (Office formats before Phase 1b conversion lands).
    return HTMLResponse(
        "<div style='padding:32px;font-family:system-ui,sans-serif;color:#374151'>"
        "<p style='font-size:15px'>In-browser preview isn't available for this file type yet.</p>"
        f"<p><a href='/ui/documents/{document_id}/download' "
        "style='color:#2563EB'>⬇ Download the file instead</a></p></div>"
    )


@router.get("/ui/projects/{project_id}/documents/zip")
async def documents_zip(
    request: Request,
    project_id: UUID,
    session: DBSession,
    ids: list[UUID] = Query(default=[]),
) -> StreamingResponse:
    """Zip the selected documents and stream the archive back to the browser."""
    user, org_id, project = await _require_project(session, request, project_id)
    if not ids:
        raise HTTPException(status_code=400, detail="No documents selected")
    stmt = select(Document).where(
        Document.id.in_(ids),
        Document.org_id == org_id,
        Document.project_id == project_id,
    )
    docs = list((await session.execute(stmt)).scalars().all())
    if not docs:
        raise HTTPException(status_code=404, detail="Not found")

    tmap = await _task_title_map(session, org_id, project_id)
    buf = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in docs:
            task_title = tmap.get(d.task_id, "Misc.")
            name = _doc_display_name(d, project.name, task_title)
            try:
                _zip_add(zf, seen, name, open_document(d.storage_key))
            except FileNotFoundError:
                continue
    return _zip_streaming_response(buf, "documents.zip")


@router.get("/ui/deals/{deal_id}/documents/zip")
async def deal_documents_zip(
    request: Request, deal_id: UUID, session: DBSession
) -> StreamingResponse:
    """Whole-deal download — every project's docs, foldered Project/Task/file."""
    user, deal = await _require_deal(session, request, deal_id)
    projects = await _deal_projects(session, deal.id)
    return await _build_deal_zip(session, deal.org_id, deal.name, projects)


# ---------------------------------------------------------------------------
# Task view (Phase 2)
# ---------------------------------------------------------------------------

_TASK_STATUSES = ("pending", "in_progress", "complete")


async def _milestone_map(session: DBSession, project_id: UUID) -> dict:
    ms = (
        await session.execute(select(Milestone).where(Milestone.project_id == project_id))
    ).scalars().all()
    return {m.id: m for m in ms}


def _milestone_options(milestone_map: dict) -> list[dict]:
    opts = []
    for m in milestone_map.values():
        mtype = m.milestone_type.value if hasattr(m.milestone_type, "value") else m.milestone_type
        opts.append({"id": str(m.id), "label": m.label or str(mtype).replace("_", " ").title()})
    return opts


async def _task_docs(session: DBSession, org_id: UUID, project_id: UUID, task_id: UUID):
    stmt = (
        select(Document)
        .where(
            Document.org_id == org_id,
            Document.project_id == project_id,
            Document.task_id == task_id,
            Document.status == DocumentStatus.active,
        )
        .order_by(Document.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# Task notes: a tiny rich-text subset (bold/italic/strike/lists). Stored as
# sanitized HTML; converted to indented plain text for .txt downloads.
# ---------------------------------------------------------------------------

# Inbound tag → canonical tag. Everything else is dropped (its text is kept).
_NOTES_TAG_MAP = {
    "b": "strong", "strong": "strong", "i": "em", "em": "em",
    "s": "s", "strike": "s", "del": "s", "u": "u",
    "ul": "ul", "ol": "ol", "li": "li", "p": "p", "div": "div", "br": "br",
}
_NOTES_DROP_CONTENT = {"script", "style"}
_NOTES_MAX_LEN = 20_000


class _NotesSanitizer(HTMLParser):
    """Allow-list sanitizer: keeps only formatting/list tags, strips every
    attribute, balances tags. Defends against stored-XSS in task notes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.drop_depth = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in _NOTES_DROP_CONTENT:
            self.drop_depth += 1
            return
        canon = _NOTES_TAG_MAP.get(tag)
        if canon is None:
            return
        if canon == "br":
            self.out.append("<br>")
            return
        self.out.append(f"<{canon}>")
        self.stack.append(canon)

    def handle_startendtag(self, tag: str, attrs: object) -> None:
        if _NOTES_TAG_MAP.get(tag) == "br":
            self.out.append("<br>")

    def handle_endtag(self, tag: str) -> None:
        if tag in _NOTES_DROP_CONTENT:
            self.drop_depth = max(0, self.drop_depth - 1)
            return
        canon = _NOTES_TAG_MAP.get(tag)
        if canon is None or canon == "br":
            return
        if canon in self.stack:
            while self.stack:
                t = self.stack.pop()
                self.out.append(f"</{t}>")
                if t == canon:
                    break

    def handle_data(self, data: str) -> None:
        if self.drop_depth == 0:
            self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


def _sanitize_notes_html(raw: str | None) -> str:
    """Return safe notes HTML, or '' when empty after stripping tags."""
    if not raw or not raw.strip():
        return ""
    parser = _NotesSanitizer()
    parser.feed(raw[:_NOTES_MAX_LEN])
    parser.close()
    cleaned = parser.result().strip()
    # Empty shell (e.g. "<p></p>" / "<br>") → treat as no notes.
    if not html.unescape(_strip_tags(cleaned)).strip():
        return ""
    return cleaned[:_NOTES_MAX_LEN]


def _strip_tags(s: str) -> str:
    out, depth = [], 0
    for ch in s:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


class _NotesToText(HTMLParser):
    """Flatten notes HTML to readable plain text: bullets become '- ', ordered
    items number per level, nesting indents 4 spaces. Inline formatting drops."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = [""]
        self.lists: list[list] = []  # each: [kind, counter]

    def _newline(self) -> None:
        self.lines.append("")

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        elif tag == "li":
            if self.lines[-1].strip():
                self._newline()
            indent = "    " * max(0, len(self.lists) - 1)
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                marker = f"{self.lists[-1][1]}. "
            else:
                marker = "- "
            self.lines[-1] = indent + marker
        elif tag in ("br", "p", "div"):
            if self.lines[-1].strip():
                self._newline()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()

    def handle_data(self, data: str) -> None:
        self.lines[-1] += data.replace("\r", "").replace("\n", " ")

    def text(self) -> str:
        lines = [ln.rstrip() for ln in self.lines]
        return "\n".join(lines).strip()


def _notes_html_to_text(raw: str | None) -> str:
    if not raw or not raw.strip():
        return ""
    parser = _NotesToText()
    parser.feed(raw)
    parser.close()
    return parser.text()


def _task_vm(
    task: DocumentTask, docs: list[Document], milestone_map: dict, project_name: str = ""
) -> dict:
    due = task.computed_due_date(milestone_map)
    status = task.status.value if hasattr(task.status, "value") else task.status
    return {
        "id": str(task.id),
        "title": task.title,
        "status": status,
        "status_label": str(status).replace("_", " ").title(),
        "notes": task.notes or "",
        "notes_html": _sanitize_notes_html(task.notes),
        "has_notes": bool(_sanitize_notes_html(task.notes)),
        "due_fmt": _fmt_date(due) if due else "—",
        "due_is_relative": task.due_milestone_id is not None,
        "due_date_val": task.due_date.isoformat() if task.due_date else "",
        "due_milestone_id": str(task.due_milestone_id) if task.due_milestone_id else "",
        "due_offset_days": task.due_offset_days or 0,
        "doc_count": len(docs),
        "documents": [_doc_vm(d, project_name, task.title) for d in docs],
    }


async def _load_tasks(session: DBSession, org_id: UUID, project_id: UUID, status: str | None):
    stmt = select(DocumentTask).where(
        DocumentTask.org_id == org_id, DocumentTask.project_id == project_id
    )
    if status in _TASK_STATUSES:
        stmt = stmt.where(DocumentTask.status == status)
    stmt = stmt.order_by(DocumentTask.created_at.asc())
    return list((await session.execute(stmt)).scalars().all())


async def _build_task_vms(
    session: DBSession, org_id: UUID, project_id: UUID, status: str, milestone_map: dict
) -> list[dict]:
    tasks = await _load_tasks(session, org_id, project_id, status)
    project = await session.get(Project, project_id)
    pname = project.name if project else ""
    vms = []
    for t in tasks:
        docs = await _task_docs(session, org_id, project_id, t.id)
        vms.append(_task_vm(t, docs, milestone_map, pname))
    return vms


async def _require_task(session: DBSession, request: Request, task_id: UUID):
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    user = await _get_user(session, request)
    task = await session.get(DocumentTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Not found")
    if settings.org_isolation_enabled:
        user_org = getattr(user, "org_id", None)
        if user_org is None or task.org_id != user_org:
            raise HTTPException(status_code=404, detail="Not found")
    return user, task


def _parse_due_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


async def _tasks_list_response(
    request: Request, session: DBSession, org_id: UUID, project_id: UUID, status: str
):
    mm = await _milestone_map(session, project_id)
    vms = await _build_task_vms(session, org_id, project_id, status, mm)
    return templates.TemplateResponse(
        request,
        "partials/task_rows.html",
        {"project_id": str(project_id), "tasks": vms, "status": status or "all"},
    )


async def _task_card_response(
    request: Request, session: DBSession, org_id: UUID, project_id: UUID, task: DocumentTask,
    errors: list[str] | None = None,
):
    mm = await _milestone_map(session, project_id)
    docs = await _task_docs(session, org_id, project_id, task.id)
    project = await session.get(Project, project_id)
    pname = project.name if project else ""
    return templates.TemplateResponse(
        request,
        "partials/task_card.html",
        {
            "project_id": str(project_id),
            "t": _task_vm(task, docs, mm, pname),
            "upload_errors": errors or [],
        },
    )


@router.get("/ui/projects/{project_id}/tasks", response_class=HTMLResponse)
async def tasks_list(
    request: Request,
    project_id: UUID,
    session: DBSession,
    status: str = Query(default="all"),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    return await _tasks_list_response(request, session, org_id, project_id, status)


@router.post("/ui/projects/{project_id}/tasks", response_class=HTMLResponse)
async def task_create(
    request: Request,
    project_id: UUID,
    session: DBSession,
    title: str = Form(...),
    status: str = Form(default="all"),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    title = (title or "").strip()
    if title:
        session.add(
            DocumentTask(
                org_id=org_id,
                project_id=project_id,
                title=title[:512],
                status=DocumentTaskStatus.pending,
            )
        )
        await session.commit()
    return await _tasks_list_response(request, session, org_id, project_id, status)


@router.get("/ui/tasks/{task_id}/edit", response_class=HTMLResponse)
async def task_edit_drawer(
    request: Request, task_id: UUID, session: DBSession
) -> HTMLResponse:
    user, task = await _require_task(session, request, task_id)
    mm = await _milestone_map(session, task.project_id)
    docs = await _task_docs(session, task.org_id, task.project_id, task.id)
    project = await session.get(Project, task.project_id)
    pname = project.name if project else ""
    return templates.TemplateResponse(
        request,
        "partials/task_drawer.html",
        {
            "project_id": str(task.project_id),
            "t": _task_vm(task, docs, mm, pname),
            "milestone_options": _milestone_options(mm),
        },
    )


@router.post("/ui/tasks/{task_id}", response_class=HTMLResponse)
async def task_update(
    request: Request,
    task_id: UUID,
    session: DBSession,
    title: str | None = Form(default=None),
    status: str | None = Form(default=None),
    notes: str | None = Form(default=None),
    due_kind: str | None = Form(default=None),
    due_date: str | None = Form(default=None),
    due_milestone_id: str | None = Form(default=None),
    due_offset_days: int = Form(default=0),
) -> HTMLResponse:
    user, task = await _require_task(session, request, task_id)
    if title is not None and title.strip():
        task.title = title.strip()[:512]
    if status in _TASK_STATUSES:
        task.status = DocumentTaskStatus(status)
    if notes is not None:
        task.notes = _sanitize_notes_html(notes) or None
    # Due date: explicit kind switch (hard-coded vs relative-to-milestone).
    if due_kind == "milestone" and due_milestone_id:
        try:
            ms_id = UUID(due_milestone_id)
        except ValueError:
            ms_id = None
        # Only a milestone of this task's own project may anchor its due date;
        # an unknown id would break the foreign key, another project's would
        # silently never resolve.
        ms = await session.get(Milestone, ms_id) if ms_id else None
        if ms is not None and ms.project_id == task.project_id:
            task.due_milestone_id = ms.id
            task.due_offset_days = int(due_offset_days or 0)
            task.due_date = None
    elif due_kind == "date":
        task.due_date = _parse_due_date(due_date)
        task.due_milestone_id = None
        task.due_offset_days = 0
    elif due_kind == "none":
        task.due_date = None
        task.due_milestone_id = None
        task.due_offset_days = 0
    await session.commit()
    return await _task_card_response(request, session, task.org_id, task.project_id, task)


@router.post("/ui/tasks/{task_id}/notes", response_class=HTMLResponse)
async def task_set_notes(
    request: Request,
    task_id: UUID,
    session: DBSession,
    notes_html: str = Form(default=""),
) -> HTMLResponse:
    """Save a task's rich-text notes (sanitized) and re-render its card."""
    user, task = await _require_task(session, request, task_id)
    task.notes = _sanitize_notes_html(notes_html) or None
    await session.commit()
    return await _task_card_response(request, session, task.org_id, task.project_id, task)


@router.post("/ui/tasks/{task_id}/delete", response_class=HTMLResponse)
async def task_delete(
    request: Request,
    task_id: UUID,
    session: DBSession,
    status: str = Form(default="all"),
) -> HTMLResponse:
    user, task = await _require_task(session, request, task_id)
    org_id, project_id = task.org_id, task.project_id
    # Keep the files but re-file them into 'Misc.' (every doc lives in a task);
    # then delete the task. Skip when deleting Misc. itself to avoid a self-ref.
    docs = (
        await session.execute(select(Document).where(Document.task_id == task_id))
    ).scalars().all()
    if docs and task.title.strip().lower() != "misc.":
        misc = await _get_or_create_misc_task(session, org_id, project_id)
        for d in docs:
            d.task_id = misc.id
    else:
        for d in docs:
            d.task_id = None
    await session.delete(task)
    await session.commit()
    return await _tasks_list_response(request, session, org_id, project_id, status)


@router.post("/ui/tasks/{task_id}/upload", response_class=HTMLResponse)
async def task_upload(
    request: Request,
    task_id: UUID,
    session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
) -> HTMLResponse:
    user, task = await _require_task(session, request, task_id)
    # Task-view upload is hard-locked to this task — no task choice offered.
    errors, created_for_preview = await _save_uploads(
        session, task.org_id, task.project_id, files, getattr(user, "id", None),
        labels=name_label, stages=stage, forced_task_id=task.id,
    )
    await session.commit()
    _enqueue_previews(created_for_preview)
    return await _task_card_response(
        request, session, task.org_id, task.project_id, task, errors
    )


@router.get("/ui/tasks/{task_id}/download")
async def task_zip(request: Request, task_id: UUID, session: DBSession) -> StreamingResponse:
    """Zip all of a task's active documents plus a notes.txt of task metadata."""
    user, task = await _require_task(session, request, task_id)
    docs = await _task_docs(session, task.org_id, task.project_id, task.id)
    project = await session.get(Project, task.project_id)
    pname = project.name if project else "Project"
    mm = await _milestone_map(session, task.project_id)
    due = task.computed_due_date(mm)
    status = task.status.value if hasattr(task.status, "value") else task.status

    notes_txt = (
        f"Task: {task.title}\r\n"
        f"Status: {str(status).replace('_', ' ').title()}\r\n"
        f"Due: {due.strftime('%Y-%m-%d') if due else 'not set'}\r\n"
        f"Documents: {len(docs)}\r\n"
        f"\r\nNotes:\r\n{(_notes_html_to_text(task.notes) or '(none)').replace(chr(10), chr(13) + chr(10))}\r\n"
    )

    buf = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("notes.txt", notes_txt)
        for d in docs:
            name = _doc_display_name(d, pname, task.title)
            try:
                _zip_add(zf, seen, name, open_document(d.storage_key))
            except FileNotFoundError:
                continue
    safe = (_safe_component(task.title) or "task").replace(" ", "_")
    return _zip_streaming_response(buf, f"{safe}.zip")


# ---------------------------------------------------------------------------
# External sharing (Phase 3)
# ---------------------------------------------------------------------------

# Base58 alphabet — digits + letters minus the ambiguous 0 O I l. A 10-char
# code from this set is 58**10 ≈ 4.3e17 possibilities: unguessable in practice.
_SLUG_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_SLUG_LEN = 10


def _generate_share_slug() -> str:
    return "".join(secrets.choice(_SLUG_ALPHABET) for _ in range(_SLUG_LEN))


async def _unique_share_slug(session: DBSession) -> str:
    """A fresh slug not already present (collision odds are negligible, but the
    unique index makes a clash a hard error — so retry a few times)."""
    for _ in range(6):
        slug = _generate_share_slug()
        exists = (
            await session.execute(
                select(DocumentShare.id).where(DocumentShare.slug == slug)
            )
        ).first()
        if exists is None:
            return slug
    raise HTTPException(status_code=500, detail="Could not allocate a share link.")


def _share_url(request: Request, slug: str) -> str:
    return f"{str(request.base_url).rstrip('/')}/share/{slug}"


def _share_vm(share: DocumentShare, request: Request) -> dict:
    return {
        "id": str(share.id),
        "label": share.label or "",
        "url": _share_url(request, share.slug),
        "revoked": share.revoked,
    }


async def _load_shares(session: DBSession, org_id: UUID, project_id: UUID):
    stmt = (
        select(DocumentShare)
        .where(
            DocumentShare.org_id == org_id,
            DocumentShare.project_id == project_id,
            DocumentShare.revoked.is_(False),
        )
        .order_by(DocumentShare.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def _share_panel_response(
    request: Request, session: DBSession, org_id: UUID, project_id: UUID
):
    shares = await _load_shares(session, org_id, project_id)
    return templates.TemplateResponse(
        request,
        "partials/share_panel.html",
        {"project_id": str(project_id), "shares": [_share_vm(s, request) for s in shares]},
    )


@router.get("/ui/projects/{project_id}/shares", response_class=HTMLResponse)
async def shares_list(
    request: Request, project_id: UUID, session: DBSession
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    return await _share_panel_response(request, session, org_id, project_id)


@router.post("/ui/projects/{project_id}/shares", response_class=HTMLResponse)
async def share_create(
    request: Request,
    project_id: UUID,
    session: DBSession,
    label: str = Form(default=""),
) -> HTMLResponse:
    user, org_id, project = await _require_project(session, request, project_id)
    session.add(
        DocumentShare(
            org_id=org_id,
            project_id=project_id,
            slug=await _unique_share_slug(session),
            label=(label.strip() or None),
            created_by_user_id=getattr(user, "id", None),
        )
    )
    await session.commit()
    return await _share_panel_response(request, session, org_id, project_id)


@router.post("/ui/shares/{share_id}/revoke", response_class=HTMLResponse)
async def share_revoke(
    request: Request, share_id: UUID, session: DBSession
) -> HTMLResponse:
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    share = await session.get(DocumentShare, share_id)
    if share is None:
        raise HTTPException(status_code=404, detail="Not found")
    # Authorize via the share's project — identical ownership path as create,
    # so cross-project (and cross-org) revoke is rejected with 404.
    await _require_project(session, request, share.project_id)
    share.revoked = True
    share.revoked_at = datetime.now(timezone.utc)
    await session.commit()
    return await _share_panel_response(request, session, share.org_id, share.project_id)


# ── Deal-wide share management (authed; surfaced on the Underwriting tab) ─────

async def _require_deal(session: DBSession, request: Request, deal_id: UUID):
    """Return (user, deal) or raise 404 (also for cross-org access)."""
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    user = await _get_user(session, request)
    deal = await session.get(Deal, deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="Not found")
    if settings.org_isolation_enabled:
        user_org = getattr(user, "org_id", None)
        if user_org is None or deal.org_id is None or deal.org_id != user_org:
            raise HTTPException(status_code=404, detail="Not found")
    return user, deal


def _deal_share_vm(share: DealShare, request: Request) -> dict:
    return {
        "id": str(share.id),
        "label": share.label or "",
        "url": f"{str(request.base_url).rstrip('/')}/d/{share.slug}",
        "revoked": share.revoked,
    }


async def _load_deal_shares(session: DBSession, org_id: UUID, deal_id: UUID):
    stmt = (
        select(DealShare)
        .where(DealShare.org_id == org_id, DealShare.deal_id == deal_id, DealShare.revoked.is_(False))
        .order_by(DealShare.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def _unique_deal_share_slug(session: DBSession) -> str:
    for _ in range(6):
        slug = _generate_share_slug()
        exists = (
            await session.execute(select(DealShare.id).where(DealShare.slug == slug))
        ).first()
        if exists is None:
            return slug
    raise HTTPException(status_code=500, detail="Could not allocate a share link.")


async def _deal_share_panel_response(request, session, org_id, deal_id):
    shares = await _load_deal_shares(session, org_id, deal_id)
    return templates.TemplateResponse(
        request,
        "partials/deal_share_panel.html",
        {"deal_id": str(deal_id), "shares": [_deal_share_vm(s, request) for s in shares]},
    )


@router.get("/ui/deals/{deal_id}/deal-shares", response_class=HTMLResponse)
async def deal_shares_list(
    request: Request, deal_id: UUID, session: DBSession
) -> HTMLResponse:
    user, deal = await _require_deal(session, request, deal_id)
    return await _deal_share_panel_response(request, session, deal.org_id, deal_id)


@router.post("/ui/deals/{deal_id}/deal-shares", response_class=HTMLResponse)
async def deal_share_create(
    request: Request, deal_id: UUID, session: DBSession, label: str = Form(default="")
) -> HTMLResponse:
    user, deal = await _require_deal(session, request, deal_id)
    session.add(
        DealShare(
            org_id=deal.org_id,
            deal_id=deal_id,
            slug=await _unique_deal_share_slug(session),
            label=(label.strip() or None),
            created_by_user_id=getattr(user, "id", None),
        )
    )
    await session.commit()
    return await _deal_share_panel_response(request, session, deal.org_id, deal_id)


@router.post("/ui/deal-shares/{share_id}/revoke", response_class=HTMLResponse)
async def deal_share_revoke(
    request: Request, share_id: UUID, session: DBSession
) -> HTMLResponse:
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    share = await session.get(DealShare, share_id)
    if share is None:
        raise HTTPException(status_code=404, detail="Not found")
    # Authorize via the share's deal — same ownership path as create.
    await _require_deal(session, request, share.deal_id)
    share.revoked = True
    share.revoked_at = datetime.now(timezone.utc)
    await session.commit()
    return await _deal_share_panel_response(request, session, share.org_id, share.deal_id)


# ── Guest access (token-gated, no session) ─────────────────────────────────

def _share_age_ok(created_at) -> bool:
    """True if the share is within the configured max-age window."""
    max_age = settings.doc_share_token_max_age_seconds
    if not max_age or created_at is None:
        return True
    return datetime.now(timezone.utc) - created_at <= timedelta(seconds=max_age)


async def _resolve_share(session: DBSession, token: str) -> tuple[DocumentShare, Project]:
    """Resolve a project share slug to (share, project). 404 if invalid/revoked/
    expired/gone. Validity is fully DB-backed; the slug is just a lookup key."""
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    share = (
        await session.execute(select(DocumentShare).where(DocumentShare.slug == token))
    ).scalar_one_or_none()
    if share is None or share.revoked or not _share_age_ok(share.created_at):
        raise HTTPException(status_code=404, detail="This link is invalid, expired, or turned off.")
    project = await session.get(Project, share.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Not found")
    return share, project


async def _resolve_deal_share(session: DBSession, slug: str) -> DealShare:
    """Resolve a deal share slug to the DealShare row. 404 if invalid/revoked/expired."""
    if not settings.documents_module_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    ds = (
        await session.execute(select(DealShare).where(DealShare.slug == slug))
    ).scalar_one_or_none()
    if ds is None or ds.revoked or not _share_age_ok(ds.created_at):
        raise HTTPException(status_code=404, detail="This link is invalid, expired, or turned off.")
    return ds


async def _resolve_deal_project(
    session: DBSession, slug: str, project_id: UUID
) -> tuple[DealShare, Project]:
    """Resolve (deal slug, project_id) → (deal_share, project), enforcing that
    the project actually belongs to the shared deal."""
    ds = await _resolve_deal_share(session, slug)
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Not found")
    scenario = await session.get(Scenario, project.scenario_id)
    if scenario is None or scenario.deal_id != ds.deal_id:
        raise HTTPException(status_code=404, detail="Not found")
    return ds, project


async def _deal_projects(session: DBSession, deal_id: UUID) -> list[Project]:
    """All projects under a deal (across its scenarios), with doc counts."""
    stmt = (
        select(Project)
        .join(Scenario, Scenario.id == Project.scenario_id)
        .where(Scenario.deal_id == deal_id)
        .order_by(Project.name.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def _guest_require_document(
    session: DBSession, org_id: UUID, project_id: UUID, document_id: UUID
) -> Document:
    doc = await session.get(Document, document_id)
    if (
        doc is None
        or doc.project_id != project_id
        or doc.org_id != org_id
        or doc.status != DocumentStatus.active
    ):
        raise HTTPException(status_code=404, detail="Not found")
    return doc


def _guest_rows_response(
    request: Request, base: str, vms: list[dict], q: dict,
    available_exts: list[str], errors: list[str] | None = None,
):
    return templates.TemplateResponse(
        request,
        "partials/share_doc_rows.html",
        {
            "base": base,
            "documents": vms,
            "q": q,
            "available_exts": available_exts,
            "errors": errors or [],
        },
    )


# ── Shared guest renderers (project share vs deal share differ only in `base`
#    and how the (org, project) context is resolved). ───────────────────────────

async def _render_guest_page(
    request, session, org_id, project, base, *,
    view, status, q, deal_home_url=None,
):
    docs = await _load_docs(session, org_id, project.id, "active", q)
    available_exts = await _distinct_exts(session, org_id, project.id)
    task_vms: list[dict] = []
    if view == "tasks":
        mm = await _milestone_map(session, project.id)
        task_vms = await _build_task_vms(session, org_id, project.id, status, mm)
    return templates.TemplateResponse(
        request,
        "share_documents.html",
        {
            "base": base,
            "deal_home_url": deal_home_url,
            "project_name": project.name,
            "documents": await _doc_vms(session, org_id, project, docs),
            "task_options": await _task_options(session, org_id, project.id),
            "q": q,
            "available_exts": available_exts,
            "view": view,
            "status": status,
            "tasks": task_vms,
            "max_size_mb": settings.document_max_size_bytes // (1024 * 1024),
            "allowed_ext": ",".join(sorted(settings.document_allowed_extensions_set)),
        },
    )


async def _render_guest_rows(request, session, org_id, project, base, q):
    docs = await _load_docs(session, org_id, project.id, "active", q)
    available_exts = await _distinct_exts(session, org_id, project.id)
    vms = await _doc_vms(session, org_id, project, docs)
    return _guest_rows_response(request, base, vms, q, available_exts)


async def _do_guest_upload(
    request, session, org_id, project, base, files, q,
    *, labels=None, stages=None, task_choices=None, new_titles=None,
):
    errors, created_for_preview = await _save_uploads(
        session, org_id, project.id, files, None,
        labels=labels, stages=stages, task_choices=task_choices, new_titles=new_titles,
    )
    await session.commit()
    _enqueue_previews(created_for_preview)
    docs = await _load_docs(session, org_id, project.id, "active", q)
    available_exts = await _distinct_exts(session, org_id, project.id)
    vms = await _doc_vms(session, org_id, project, docs)
    return _guest_rows_response(request, base, vms, q, available_exts, errors)


async def _stream_guest_download(session, org_id, project, document_id):
    doc = await _guest_require_document(session, org_id, project.id, document_id)
    try:
        data = open_document(doc.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="File missing")
    dl_name = await _doc_download_name(session, doc)
    return StreamingResponse(
        iter([data]),
        media_type=doc.content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{_safe_header_filename(dl_name)}"'},
    )


async def _stream_guest_view(session, org_id, project, document_id):
    doc = await _guest_require_document(session, org_id, project.id, document_id)
    ext = _ext(doc.filename)
    if ext in _INLINE_MEDIA:
        key, media = doc.storage_key, _INLINE_MEDIA[ext]
    elif doc.preview_status == DocumentPreviewStatus.ready and doc.preview_key:
        key, media = doc.preview_key, "application/pdf"
    else:
        raise HTTPException(status_code=404, detail="No preview available")
    try:
        data = open_document(key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="File missing")
    return StreamingResponse(
        iter([data]),
        media_type=media,
        headers={"Content-Disposition": f'inline; filename="{_safe_header_filename(doc.filename)}"'},
    )


async def _stream_guest_zip(session, org_id, project):
    buf = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        await _write_project_docs_to_zip(zf, seen, session, org_id, project)
    return _zip_streaming_response(buf, "documents.zip")


async def _render_guest_tasks(request, session, org_id, project, base, status):
    mm = await _milestone_map(session, project.id)
    vms = await _build_task_vms(session, org_id, project.id, status, mm)
    return templates.TemplateResponse(
        request,
        "partials/share_task_rows.html",
        {"base": base, "tasks": vms, "status": status or "all"},
    )


async def _do_guest_task_upload(
    request, session, org_id, project, base, task_id, files,
    *, labels=None, stages=None,
):
    task = await session.get(DocumentTask, task_id)
    if task is None or task.project_id != project.id or task.org_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    errors, created_for_preview = await _save_uploads(
        session, org_id, project.id, files, None,
        labels=labels, stages=stages, forced_task_id=task.id,
    )
    await session.commit()
    _enqueue_previews(created_for_preview)
    mm = await _milestone_map(session, project.id)
    docs = await _task_docs(session, org_id, project.id, task.id)
    return templates.TemplateResponse(
        request,
        "partials/share_task_card.html",
        {"base": base, "t": _task_vm(task, docs, mm, project.name), "upload_errors": errors},
    )


async def _stream_guest_task_zip(session, org_id, project, task_id):
    task = await session.get(DocumentTask, task_id)
    if task is None or task.project_id != project.id or task.org_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    docs = await _task_docs(session, org_id, project.id, task.id)
    mm = await _milestone_map(session, project.id)
    due = task.computed_due_date(mm)
    status = task.status.value if hasattr(task.status, "value") else task.status
    notes_txt = (
        f"Task: {task.title}\r\n"
        f"Status: {str(status).replace('_', ' ').title()}\r\n"
        f"Due: {due.strftime('%Y-%m-%d') if due else 'not set'}\r\n"
        f"Documents: {len(docs)}\r\n"
        f"\r\nNotes:\r\n{(_notes_html_to_text(task.notes) or '(none)').replace(chr(10), chr(13) + chr(10))}\r\n"
    )
    buf = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("notes.txt", notes_txt)
        for d in docs:
            name = _doc_display_name(d, project.name, task.title)
            try:
                _zip_add(zf, seen, name, open_document(d.storage_key))
            except FileNotFoundError:
                continue
    safe = (_safe_component(task.title) or "task").replace(" ", "_")
    return _zip_streaming_response(buf, f"{safe}.zip")


# ── Project guest routes (base = /share/{slug}) ──────────────────────────────

@router.get("/share/{token}", response_class=HTMLResponse)
async def guest_documents_page(
    request: Request, token: str, session: DBSession,
    view: str = Query(default="documents"), status: str = Query(default="all"),
    sort: str = Query(default="date"), direction: str = Query(default="desc"),
    ext: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
) -> HTMLResponse:
    share, project = await _resolve_share(session, token)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _render_guest_page(
        request, session, share.org_id, project, f"/share/{token}",
        view=view, status=status, q=q,
    )


@router.get("/share/{token}/rows", response_class=HTMLResponse)
async def guest_rows(
    request: Request, token: str, session: DBSession,
    sort: str = Query(default="date"), direction: str = Query(default="desc"),
    ext: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
) -> HTMLResponse:
    share, project = await _resolve_share(session, token)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _render_guest_rows(request, session, share.org_id, project, f"/share/{token}", q)


@router.post("/share/{token}/upload", response_class=HTMLResponse)
async def guest_upload(
    request: Request, token: str, session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
    task_choice: list[str] = Form(default=[]),
    new_task: list[str] = Form(default=[]),
    sort: str = Form(default="date"), direction: str = Form(default="desc"),
    ext: str = Form(default=""), date_from: str = Form(default=""), date_to: str = Form(default=""),
) -> HTMLResponse:
    share, project = await _resolve_share(session, token)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _do_guest_upload(
        request, session, share.org_id, project, f"/share/{token}", files, q,
        labels=name_label, stages=stage, task_choices=task_choice, new_titles=new_task,
    )


@router.get("/share/{token}/documents/{document_id}/download")
async def guest_download(
    request: Request, token: str, document_id: UUID, session: DBSession
) -> StreamingResponse:
    share, project = await _resolve_share(session, token)
    return await _stream_guest_download(session, share.org_id, project, document_id)


@router.get("/share/{token}/documents/{document_id}/view")
async def guest_view(
    request: Request, token: str, document_id: UUID, session: DBSession
) -> StreamingResponse:
    share, project = await _resolve_share(session, token)
    return await _stream_guest_view(session, share.org_id, project, document_id)


@router.get("/share/{token}/zip")
async def guest_zip(request: Request, token: str, session: DBSession) -> StreamingResponse:
    share, project = await _resolve_share(session, token)
    return await _stream_guest_zip(session, share.org_id, project)


@router.get("/share/{token}/tasks", response_class=HTMLResponse)
async def guest_tasks(
    request: Request, token: str, session: DBSession, status: str = Query(default="all")
) -> HTMLResponse:
    share, project = await _resolve_share(session, token)
    return await _render_guest_tasks(request, session, share.org_id, project, f"/share/{token}", status)


@router.post("/share/{token}/tasks/{task_id}/upload", response_class=HTMLResponse)
async def guest_task_upload(
    request: Request, token: str, task_id: UUID, session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
) -> HTMLResponse:
    share, project = await _resolve_share(session, token)
    return await _do_guest_task_upload(
        request, session, share.org_id, project, f"/share/{token}", task_id, files,
        labels=name_label, stages=stage,
    )


@router.get("/share/{token}/tasks/{task_id}/download")
async def guest_task_zip(
    request: Request, token: str, task_id: UUID, session: DBSession
) -> StreamingResponse:
    share, project = await _resolve_share(session, token)
    return await _stream_guest_task_zip(session, share.org_id, project, task_id)


# ── Deal guest routes (one link → pick a project → base = /d/{slug}/p/{pid}) ──

@router.get("/d/{slug}", response_class=HTMLResponse)
async def deal_share_landing(
    request: Request, slug: str, session: DBSession
) -> HTMLResponse:
    ds = await _resolve_deal_share(session, slug)
    deal = await session.get(Deal, ds.deal_id)
    projects = await _deal_projects(session, ds.deal_id)
    cards = []
    for p in projects:
        n_docs = (
            await session.execute(
                select(func.count(Document.id)).where(
                    Document.project_id == p.id,
                    Document.org_id == ds.org_id,
                    Document.status == DocumentStatus.active,
                )
            )
        ).scalar_one()
        cards.append({"name": p.name, "doc_count": n_docs, "url": f"/d/{slug}/p/{p.id}"})
    return templates.TemplateResponse(
        request,
        "share_deal_home.html",
        {
            "deal_name": deal.name if deal else "Deal",
            "projects": cards,
            "zip_url": f"/d/{slug}/zip",
        },
    )


@router.get("/d/{slug}/zip")
async def deal_share_zip(
    request: Request, slug: str, session: DBSession
) -> StreamingResponse:
    """Whole-deal guest download — Project/Task/file, every project in the deal."""
    ds = await _resolve_deal_share(session, slug)
    deal = await session.get(Deal, ds.deal_id)
    projects = await _deal_projects(session, ds.deal_id)
    return await _build_deal_zip(
        session, ds.org_id, deal.name if deal else "deal", projects
    )


@router.get("/d/{slug}/p/{project_id}", response_class=HTMLResponse)
async def deal_guest_page(
    request: Request, slug: str, project_id: UUID, session: DBSession,
    view: str = Query(default="documents"), status: str = Query(default="all"),
    sort: str = Query(default="date"), direction: str = Query(default="desc"),
    ext: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
) -> HTMLResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _render_guest_page(
        request, session, ds.org_id, project, f"/d/{slug}/p/{project_id}",
        view=view, status=status, q=q, deal_home_url=f"/d/{slug}",
    )


@router.get("/d/{slug}/p/{project_id}/rows", response_class=HTMLResponse)
async def deal_guest_rows(
    request: Request, slug: str, project_id: UUID, session: DBSession,
    sort: str = Query(default="date"), direction: str = Query(default="desc"),
    ext: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
) -> HTMLResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _render_guest_rows(
        request, session, ds.org_id, project, f"/d/{slug}/p/{project_id}", q
    )


@router.post("/d/{slug}/p/{project_id}/upload", response_class=HTMLResponse)
async def deal_guest_upload(
    request: Request, slug: str, project_id: UUID, session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
    task_choice: list[str] = Form(default=[]),
    new_task: list[str] = Form(default=[]),
    sort: str = Form(default="date"), direction: str = Form(default="desc"),
    ext: str = Form(default=""), date_from: str = Form(default=""), date_to: str = Form(default=""),
) -> HTMLResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    q = _doc_query(sort=sort, direction=direction, ext=ext, date_from=date_from, date_to=date_to)
    return await _do_guest_upload(
        request, session, ds.org_id, project, f"/d/{slug}/p/{project_id}", files, q,
        labels=name_label, stages=stage, task_choices=task_choice, new_titles=new_task,
    )


@router.get("/d/{slug}/p/{project_id}/documents/{document_id}/download")
async def deal_guest_download(
    request: Request, slug: str, project_id: UUID, document_id: UUID, session: DBSession
) -> StreamingResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _stream_guest_download(session, ds.org_id, project, document_id)


@router.get("/d/{slug}/p/{project_id}/documents/{document_id}/view")
async def deal_guest_view(
    request: Request, slug: str, project_id: UUID, document_id: UUID, session: DBSession
) -> StreamingResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _stream_guest_view(session, ds.org_id, project, document_id)


@router.get("/d/{slug}/p/{project_id}/zip")
async def deal_guest_zip(
    request: Request, slug: str, project_id: UUID, session: DBSession
) -> StreamingResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _stream_guest_zip(session, ds.org_id, project)


@router.get("/d/{slug}/p/{project_id}/tasks", response_class=HTMLResponse)
async def deal_guest_tasks(
    request: Request, slug: str, project_id: UUID, session: DBSession,
    status: str = Query(default="all"),
) -> HTMLResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _render_guest_tasks(
        request, session, ds.org_id, project, f"/d/{slug}/p/{project_id}", status
    )


@router.post("/d/{slug}/p/{project_id}/tasks/{task_id}/upload", response_class=HTMLResponse)
async def deal_guest_task_upload(
    request: Request, slug: str, project_id: UUID, task_id: UUID, session: DBSession,
    files: list[UploadFile] = File(default=[]),
    name_label: list[str] = Form(default=[]),
    stage: list[str] = Form(default=[]),
) -> HTMLResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _do_guest_task_upload(
        request, session, ds.org_id, project, f"/d/{slug}/p/{project_id}", task_id, files,
        labels=name_label, stages=stage,
    )


@router.get("/d/{slug}/p/{project_id}/tasks/{task_id}/download")
async def deal_guest_task_zip(
    request: Request, slug: str, project_id: UUID, task_id: UUID, session: DBSession
) -> StreamingResponse:
    ds, project = await _resolve_deal_project(session, slug, project_id)
    return await _stream_guest_task_zip(session, ds.org_id, project, task_id)
