"""Run the site on this computer only, to look at the 3D home viewer in private.

    python scripts/factory_viewer_local.py --postgres <folder with pg_ctl> --home today.json --home wide.json
    python scripts/factory_viewer_local.py --stop

It starts a new, empty Postgres of its own in a temporary folder, on a free port of 127.0.0.1, makes
the tables, adds the project's E2E test account (app/scripts/seed_e2e_user.py) as the factory pages'
editor, publishes the homes given through the site's own publish route, and serves the site at
http://127.0.0.1:8077. Ctrl+C, or ``--stop`` from another window, ends it and deletes the lot. A run
cut short is cleared away by the next start or by ``--stop``.

It cannot reach a real database, mailbox or service: it drops every setting it inherits, reads no
``.env``, builds its own database address, and refuses to go on if the app ended up with another.

Not the real site in three ways, none of which the viewer's pages touch: this Postgres has no
PostGIS, so map columns are made as text and the lots' map pages do not work; the tables come from
the models, not the migrations; and the start-up warm-up of the FLATS pages is left out, so the
first page of theirs that is opened is slow (the Plans page is opened once here for that reason).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = Path(tempfile.gettempdir()) / "factory-viewer-local"
STOP, PG_BIN, DATA = RUN / "stop", RUN / "postgres-bin.txt", RUN / "db"
HOST, PORT = "127.0.0.1", 8077
SITE = f"http://{HOST}:{PORT}"
STAND_IN = ROOT / "tests" / "fixtures" / "factory" / "home-viewer"
# What Windows and Python need to run at all; every other variable is dropped.
SYSTEM = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "LANG",
    "USERPROFILE", "USERNAME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "HOMEDRIVE", "HOMEPATH",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
}  # fmt: skip


def serving() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((HOST, PORT)) == 0


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def pg(folder: Path, name: str, *args: str) -> None:
    exe = folder / (f"{name}.exe" if os.name == "nt" else name)
    log = RUN / f"{name}.log"  # a file: the server keeps what it was started with open
    with log.open("ab") as out:
        done = subprocess.run([str(exe), *args], stdout=out, stderr=out, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise SystemExit(f"{name} failed:\n{log.read_text(errors='replace')[-1500:]}")


def clear() -> None:
    """Stop this script's own Postgres, if one is running, and delete everything of the run."""
    if (DATA / "postmaster.pid").exists() and PG_BIN.exists():
        try:
            pg(Path(PG_BIN.read_text(encoding="utf-8")), "pg_ctl", "stop", "-D", str(DATA), "-m", "immediate", "-w")
        except SystemExit:
            pass  # it had already died: only its files are left
    for _ in range(20):  # Windows lets go of a stopped server's files a moment later
        shutil.rmtree(RUN, ignore_errors=True)
        if not RUN.exists():
            return
        time.sleep(0.5)
    raise SystemExit(f"could not delete {RUN}; close whatever has it open and run --stop again")


def stop() -> None:
    if RUN.exists() and serving():
        STOP.touch()
        for _ in range(60):
            if not RUN.exists():
                break
            time.sleep(0.5)
    if RUN.exists():
        clear()
    print("Stopped, and its database deleted.")


def start_database(folder: Path) -> str:
    PG_BIN.write_text(str(folder), encoding="utf-8")
    port = free_port()
    print("Making an empty database...", flush=True)
    pg(folder, "initdb", "-D", str(DATA), "-U", "local", "-A", "trust", "-E", "UTF8", "--no-locale")
    with (DATA / "postgresql.conf").open("a", encoding="utf-8") as conf:
        conf.write(f"\nlisten_addresses = '{HOST}'\nport = {port}\nfsync = off\nunix_socket_directories = ''\n")
    pg(folder, "pg_ctl", "start", "-D", str(DATA), "-w", "-l", str(RUN / "server.log"))
    return f"postgresql+asyncpg://local@{HOST}:{port}/postgres"


def set_up(url: str) -> None:
    """The settings this run has: these, and the app's own defaults."""
    for name in list(os.environ):
        if name.upper() not in SYSTEM:
            del os.environ[name]
    os.environ.update(
        DATABASE_URL=url,
        REDIS_URL=f"redis://{HOST}:1/0", CELERY_BROKER_URL=f"redis://{HOST}:1/1", CELERY_RESULT_BACKEND=f"redis://{HOST}:1/2",
        SECRET_KEY=secrets.token_hex(32),
        ENVIRONMENT="local", SENTRY_DSN="", RESEND_API_KEY="",
        APP_BASE_URL=SITE,
        FACTORY_EDITOR_EMAIL="e2e@ketch.media",
        DOCUMENT_STORAGE_PATH=str(RUN / "documents"),
    )  # fmt: skip
    sys.path.insert(0, str(ROOT))
    os.chdir(RUN)  # the settings look for .env in the current folder, and there is none here
    from app.config import settings

    os.chdir(ROOT)  # the FLATS pages read their files from here
    if settings.database_url != url:
        raise SystemExit("the app did not take this run's database; nothing was started")


def make_tables(url: str) -> None:
    from geoalchemy2 import Geometry
    from sqlalchemy import create_engine, text
    from sqlalchemy.ext.compiler import compiles

    from app.models import Base

    @compiles(Geometry, "postgresql")
    def _as_text(element, compiler, **kw):  # no PostGIS here
        return "TEXT"

    for table in Base.metadata.tables.values():
        for index in [i for i in table.indexes if i.dialect_options["postgresql"]["using"] == "gist"]:
            table.indexes.discard(index)  # a map index, which text cannot have
    engine = create_engine(url.replace("+asyncpg", "+psycopg2"))
    with engine.begin() as conn:
        for schema in ("flats", "factory"):
            conn.execute(text(f"CREATE SCHEMA {schema}"))
        Base.metadata.create_all(conn)
    engine.dispose()


async def serve(homes: list[dict], viewer: Path) -> None:
    import httpx
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from starlette.routing import Mount

    from app.api.main import create_app
    from app.config import settings
    from app.factory import viewer_store
    from app.scripts import seed_e2e_user as seed

    email, password = "e2e@ketch.media", "e2e-test-password-2026"  # that script's own defaults
    await seed.seed_user(email, password)

    app = create_app()
    app.router.on_startup.clear()
    if viewer != viewer_store.ASSETS:
        viewer_store.ASSETS = viewer
        app.router.routes.insert(0, Mount("/static/home-viewer", StaticFiles(directory=str(viewer))))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=SITE, timeout=None) as client:
        key = {"X-API-Key": settings.vicinitideals_api_key}
        for home in homes:
            r = await client.put(f"/api/factory/plans/{home['design_key']}/viewer", json=home, headers=key)
            if r.status_code != 200:
                raise SystemExit(f"size {home['size']} was refused: {r.status_code} {r.text[:600]}")
            print(f"Published {home['design_key']}, size {home['size']}.", flush=True)
        print("Opening the Plans page once, so it is quick for you...", flush=True)
        r = await client.post("/login", data={"email": email, "password": password})
        r = await client.get("/flats/plans", headers={"Cookie": r.headers.get("set-cookie", "").split(";")[0]})
        if r.status_code != 200 or "plans-3d" not in r.text:
            raise SystemExit(f"the Plans page did not come up with its button: {r.status_code}")

    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))

    async def watch() -> None:
        while not STOP.exists():
            await asyncio.sleep(0.5)
        server.should_exit = True

    watching = asyncio.create_task(watch())
    print(
        f"\nReady. Open {SITE}/flats/plans on this computer.\n"
        f"Sign in with the project's test account: {email}   {password}\n"
        "It is a throwaway copy: nothing here touches the real site. Ctrl+C here ends it.\n",
        flush=True,
    )
    try:
        await server.serve()
    finally:
        watching.cancel()


def read_homes(files: list[Path]) -> list[dict]:
    """The files as published here: each one's list of sizes cut to those given."""
    homes = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    here = {h["size"] for h in homes}
    for h in homes:
        h["sizes"] = [s for s in h["sizes"] if s["size"] in here]
    return homes


def main() -> None:
    parser = argparse.ArgumentParser(description="The 3D home viewer's pages on this computer only.")
    parser.add_argument("--postgres", type=Path, help="folder holding initdb and pg_ctl")
    parser.add_argument("--home", type=Path, action="append", default=[], help="a home's data file; one per size")
    parser.add_argument("--viewer", type=Path, help="the viewer's built files (default: the site's own, or the stand-in)")
    parser.add_argument("--stop", action="store_true", help="end a run and delete its database")
    args = parser.parse_args()
    if args.stop:
        return stop()
    if not args.postgres or not args.home:
        parser.error("--postgres and at least one --home are needed")
    homes, folder = read_homes(args.home), args.postgres.resolve()
    viewer = (args.viewer or ROOT / "app" / "static" / "home-viewer").resolve()
    if not (viewer / "home-viewer.json").is_file():
        if args.viewer:
            parser.error(f"no home-viewer.json in {viewer}")
        viewer = STAND_IN
        print("The viewer is not on the site yet: the plain-text stand-in is shown in its place.")
    if serving():
        raise SystemExit(f"{SITE} is already in use. If it is an earlier run, end it with --stop.")
    if RUN.exists():
        clear()
    RUN.mkdir(parents=True)
    try:
        url = start_database(folder)
        set_up(url)
        make_tables(url)
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # what asyncpg needs
        asyncio.run(serve(homes, viewer))
    except KeyboardInterrupt:
        pass
    finally:
        os.chdir(ROOT)
        clear()
        print("Stopped, and its database deleted.", flush=True)


if __name__ == "__main__":
    main()
