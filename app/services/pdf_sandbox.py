"""Untrusted PDFs are read in a child process with a memory and time limit.

OMs arrive from outside, by email and by upload, and a crafted PDF can make a
PDF library use up all memory or spin for ever (Dependabot 188 is one such
bug). So no app code opens an outside PDF in its own process: it asks this
module, which starts ``python -m app.services.pdf_sandbox`` for the one job,
hands it the bytes on stdin, and takes back plain data (JSON) on stdout.

The child caps its own address space (``RLIMIT_AS``, Linux only: the workers
run in Linux containers; Windows dev runs without the cap) and the parent
kills it at the time limit. A child that dies, runs out of memory, runs out
of time or cannot parse the file raises :class:`PdfUnreadable` in the
parent, so that one document fails and the rest of the email goes on.

Only plain data crosses back (JSON, never pickle), so even a child taken
over by a hostile file cannot run code in the parent.

Operations (``_OPS``): ``count`` (pages), ``pages`` (every page's text with
character boxes, for the OM page check), ``render`` (one page as PNG),
``head`` (first pages + "N pages, file dated" for batch grouping), ``text``
(all text, county tax statements), ``plumber_pages`` (pdfplumber text of
chosen pages, pro forma import) and ``markdown`` (MarkItDown, pro forma
import). The PDFium work of the OM page check and of batches stays in
``om_pages`` and ``om_batch`` (their ``local_*`` functions, run only here, in
the child); the rest is below. Limits: ``pdf_read_*`` and ``pdf_markdown_*``
in ``app/config.py``.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

#: What Steph is told about a PDF that could not be read.
UNREADABLE = "the PDF could not be read safely: it is too large or damaged"

#: The folder holding the ``app`` package, so the child finds it.
_ROOT = Path(__file__).resolve().parents[2]

#: Defaults when settings cannot be loaded; the measurements behind them are
#: beside the settings in ``app/config.py``.
_MEMORY_MB, _TIMEOUT_S = 1024, 120.0
_MARKDOWN_MEMORY_MB, _MARKDOWN_TIMEOUT_S = 4096, 300.0
_MAX_OUTPUT_MB = 64


class PdfUnreadable(Exception):
    """A PDF that could not be read safely. ``why`` is for the debug log;
    :data:`UNREADABLE` is what a person is shown."""

    reason = UNREADABLE

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def _limits(op: str) -> tuple[int, float, int]:
    """(memory MB, seconds, output MB) for ``op``. MarkItDown loads a file-type
    model and keeps every page, so it gets its own, larger caps."""
    try:
        from app.config import settings  # noqa: PLC0415

        if op == "markdown":
            mem, secs = settings.pdf_markdown_memory_mb, settings.pdf_markdown_timeout_seconds
        else:
            mem, secs = settings.pdf_read_memory_mb, settings.pdf_read_timeout_seconds
        return int(mem), float(secs), int(settings.pdf_read_max_output_mb)
    except Exception:  # settings unavailable (a bare script): the defaults
        if op == "markdown":
            return _MARKDOWN_MEMORY_MB, _MARKDOWN_TIMEOUT_S, _MAX_OUTPUT_MB
        return _MEMORY_MB, _TIMEOUT_S, _MAX_OUTPUT_MB


def run(op: str, data: bytes, args: dict[str, Any] | None = None, *,
        memory_mb: int | None = None, timeout: float | None = None,
        max_output_mb: int | None = None) -> Any:
    """Run ``op`` on ``data`` in a child process; its result, as plain data.

    Raises :class:`PdfUnreadable` when the child fails in any way.
    """
    mem, secs, out_mb = _limits(op)
    mem = memory_mb if memory_mb is not None else mem
    secs = timeout if timeout is not None else secs
    out_mb = max_output_mb if max_output_mb is not None else out_mb
    header = json.dumps({"op": op, "args": args or {}, "memory_mb": mem,
                         "max_output_mb": out_mb}).encode()
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(_ROOT), env.get("PYTHONPATH", "")) if p)
    # Fewer threads and malloc arenas: each reserves address space, which
    # the memory cap counts.
    env.setdefault("MALLOC_ARENA_MAX", "2")
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        env.setdefault(var, "1")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "app.services.pdf_sandbox"],
            input=header + b"\n" + data, capture_output=True, timeout=secs,
            cwd=str(_ROOT), env=env, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PdfUnreadable(f"{op}: took longer than {secs:g} s") from exc
    except OSError as exc:
        raise PdfUnreadable(f"{op}: could not start the reader ({exc})") from exc
    try:
        reply = json.loads(proc.stdout)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        tail = proc.stderr.decode(errors="replace").strip()[-300:]
        raise PdfUnreadable(f"{op}: the reader stopped (exit {proc.returncode}) {tail}".strip())
    if not reply.get("ok"):
        raise PdfUnreadable(f"{op}: {reply.get('error') or 'failed'}")
    return reply.get("result")


# --- the child ----------------------------------------------------------------


def _b64(data: bytes | None) -> str | None:
    return base64.standard_b64encode(data).decode() if data is not None else None


def _op_count(data: bytes, args: dict[str, Any]) -> int:
    from app.services.om_pages import local_page_count  # noqa: PLC0415

    return local_page_count(data)


def _op_pages(data: bytes, args: dict[str, Any]) -> list[list[str]]:
    from app.services.om_pages import local_pages  # noqa: PLC0415

    return local_pages(data)


def _op_render(data: bytes, args: dict[str, Any]) -> str | None:
    from app.services.om_pages import local_render_png  # noqa: PLC0415

    return _b64(local_render_png(data, int(args["n"]), float(args["scale"])))


def _op_head(data: bytes, args: dict[str, Any]) -> dict[str, Any]:
    from app.services.om_batch import local_about_pdf, local_first_pages  # noqa: PLC0415

    head = local_first_pages(data, int(args["pages"])) if args.get("pages") else None
    about = local_about_pdf(data) if args.get("about") else ""
    return {"head": _b64(head), "about": about}


def _op_text(data: bytes, args: dict[str, Any]) -> str:
    """Every page's text, PDFium (county tax statements)."""
    import pypdfium2 as pdfium  # noqa: PLC0415

    doc = pdfium.PdfDocument(data)
    try:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))).replace("\r\n", "\n")
    finally:
        doc.close()


def _op_plumber_pages(data: bytes, args: dict[str, Any]) -> str:
    """The text of chosen (0-based) pages, pdfplumber (pro forma import)."""
    import io  # noqa: PLC0415

    import pdfplumber  # type: ignore  # noqa: PLC0415

    pages = [int(p) for p in args["pages"]]
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        total = len(pdf.pages)
        texts = [pdf.pages[i].extract_text() or "" for i in pages if 0 <= i < total]
    return "\n\n".join(t for t in texts if t)


def _op_markdown(data: bytes, args: dict[str, Any]) -> str:
    """The file as markdown, MarkItDown (pro forma import). Path-based API,
    so the bytes go to a temp file first."""
    import tempfile  # noqa: PLC0415

    from markitdown import MarkItDown  # type: ignore  # noqa: PLC0415

    ext = os.path.splitext(str(args.get("filename") or ""))[1] or ".bin"
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        result = MarkItDown().convert(tmp_path)
        return (getattr(result, "text_content", "") or "").strip()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


_OPS = {
    "count": _op_count, "pages": _op_pages, "render": _op_render, "head": _op_head,
    "text": _op_text, "plumber_pages": _op_plumber_pages, "markdown": _op_markdown,
    # Test only: the limits must hold against a file that eats memory or time.
    "_eat_memory": lambda data, args: len(bytearray(int(args["mb"]) * 1024 * 1024)),
    "_sleep": lambda data, args: __import__("time").sleep(float(args["seconds"])),
}


def _cap_memory(mb: int) -> None:
    try:
        import resource  # noqa: PLC0415  (Linux only)
    except ImportError:  # Windows dev: no cap, the time limit still holds
        return
    limit = mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _child_main() -> int:
    out = sys.stdout.buffer
    sys.stdout = sys.stderr  # a library's print cannot spoil the reply
    stdin = sys.stdin.buffer
    header = json.loads(stdin.readline())
    _cap_memory(int(header["memory_mb"]))
    try:
        data = stdin.read()
        op = _OPS[header["op"]]
        reply: dict[str, Any] = {"ok": True, "result": op(data, header.get("args") or {})}
    except MemoryError:
        reply = {"ok": False, "error": "ran out of memory"}
    except Exception as exc:
        reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}
    try:
        body = json.dumps(reply).encode()
    except MemoryError:
        body = json.dumps({"ok": False, "error": "ran out of memory"}).encode()
    if len(body) > int(header["max_output_mb"]) * 1024 * 1024:
        body = json.dumps({"ok": False, "error": "the text read out was too large"}).encode()
    out.write(body)
    out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(_child_main())
