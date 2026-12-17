"""compute.ketch.media: the FLATS compute pool at a glance (FOLLOWUPS 65).

Runs on 137 (the pool's head) as the systemd unit ``flats-compute-dash``, with
the system Python and nothing but the standard library. Every ``REFRESH``
seconds a background thread gathers:

- each machine of ``machines.json`` (``name`` shown, ``host`` -- its hostname, as
  the pool's records name it -- ``address``, ``specs``): reachable or not,
  load, memory, CPUs lent to the pool and screening slots busy -- 137 itself is
  probed locally, every other machine over SSH with the pool key;
- every bridge running on 137 (``python -m flats.ingest.quadfit``): its run,
  chunks and lots done of the totals its log announces, whether it screens
  every lot (full) or a list of them (scoped) and, for a list that
  ``python -m flats.ingest.reach scope`` wrote, its ``scope.json`` (why the lots
  are in), chunks per machine
  (``parts/pool.jsonl``), the pace over the last hour and the time left at
  that pace, and the stage lines (``== ...``) of its run log;
- the scans planned next (``planned.json``, kept by whoever schedules scans).

Only what runs on the pool is shown: the steps of a run that 137 does alone are left out.

``/`` serves that as one page that reloads itself; ``/status.json`` the same
as data. Reading only: nothing here starts, stops or changes a run. The page
is reached through NGINX Proxy Manager (LXC 109) at compute.ketch.media, which
admits the home network only (docs/ops/compute-pool.md).
"""

from __future__ import annotations

import html
import json
import os
import re
import shlex
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

POOL_DIR = Path(os.environ.get("POOL_DASH_DIR", "/root/pool"))
MACHINES = Path(os.environ.get("POOL_DASH_MACHINES", str(POOL_DIR / "machines.json")))
PLANNED = Path(os.environ.get("POOL_DASH_PLANNED", str(POOL_DIR / "planned.json")))
SSH_KEY = Path(os.environ.get("POOL_DASH_KEY", "/root/.ssh/flats_pool"))
RAY = os.environ.get("POOL_DASH_RAY", "/root/code/vicinitideals/.venv/bin/ray")
BIND = os.environ.get("POOL_DASH_BIND", "0.0.0.0")
PORT = int(os.environ.get("POOL_DASH_PORT", "8766"))
REFRESH = 15
PACE_WINDOW = 3600.0

# A screener is busy when it used at least a quarter of a CPU over two seconds. Its process title is
# no guide: the memory meter's calls reset "ray::_Screener.screen" to "ray::_Screener" mid-batch, and
# the page then showed 0 busy on machines at full load (2026-12-17).
_TICKS = ("t() { for p in $(pgrep -f '^ray::_Screener'); do "
          "awk -v p=$p '{print p, $14+$15}' /proc/$p/stat 2>/dev/null; done; }; ")
_BUSY = ("a=$(t); sleep 2; b=$(t); printf '%s\\n--\\n%s\\n' \"$a\" \"$b\" | "
         "awk '$1==\"--\"{n=1;next} !n{x[$1]=$2;next} ($1 in x)&&$2-x[$1]>=50{c++} END{print c+0}'; ")

# One shell line per machine: load, threads, memory, screening slots, the pool service, CPUs lent, uptime.
PROBE = (
    _TICKS +
    "cat /proc/loadavg; nproc; free -m | awk 'NR==2{print $2, $7}'; "
    "ps -eo args | grep -c '^ray::_Screener'; "
    + _BUSY +
    "systemctl is-active flats-pool 2>/dev/null | head -1; "
    "(grep -s '^CPUS=' /etc/flats-pool.env | cut -d= -f2) || true; echo; cut -d' ' -f1 /proc/uptime"
)


# ---------------------------------------------------------------- machines


def parse_probe(text: str) -> dict[str, Any]:
    """The probe's output as numbers; a field it could not read is None."""
    lines = [ln.strip() for ln in text.splitlines()]
    while len(lines) < 9:
        lines.append("")

    def num(s: str, kind: type = float) -> Any:
        try:
            return kind(s)
        except ValueError:
            return None

    load = lines[0].split()
    mem = lines[2].split()
    return {
        "load1": num(load[0]) if load else None,
        "load5": num(load[1]) if len(load) > 1 else None,
        "threads": num(lines[1], int),
        "mem_total_mb": num(mem[0], int) if mem else None,
        "mem_avail_mb": num(mem[1], int) if len(mem) > 1 else None,
        "slots": num(lines[3], int),
        "busy": num(lines[4], int),
        "service": lines[5] or None,
        "lent": num(lines[6], int),
        "uptime_s": num(lines[8]) if lines[8] else num(lines[7]),
    }


def probe(machine: dict[str, Any]) -> dict[str, Any]:
    address = str(machine.get("address", "local"))
    if address == "local":
        cmd = ["bash", "-c", PROBE]
    else:
        cmd = ["ssh", "-i", str(SSH_KEY), "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
               "-o", "StrictHostKeyChecking=accept-new", f"root@{address}", PROBE]
    out: dict[str, Any] = {**machine, "online": False}
    try:
        got = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
    except (subprocess.TimeoutExpired, OSError) as exc:
        out["error"] = type(exc).__name__
        return out
    if got.returncode != 0 and not got.stdout.strip():
        out["error"] = (got.stderr.strip().splitlines() or ["no answer"])[-1][:120]
        return out
    out.update(parse_probe(got.stdout), online=True)
    return out


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def ray_nodes() -> int | None:
    """How many machines Ray counts as in the pool (None if it does not answer)."""
    try:
        got = subprocess.run([RAY, "status"], capture_output=True, text=True, timeout=30,
                             env={**os.environ, "RAY_AUTH_MODE": "token"})
    except (subprocess.TimeoutExpired, OSError):
        return None
    if got.returncode != 0:
        return None
    block = got.stdout.split("Active:", 1)[-1].split("Pending:", 1)[0]
    return sum(1 for ln in block.splitlines() if "node_" in ln)


# ---------------------------------------------------------------- scans

_BRIDGE = "flats.ingest.quadfit"


def parse_ps(text: str) -> list[dict[str, Any]]:
    """The bridges (with an ``--out``) in ``ps -eo pid=,etimes=,args=``."""
    bridges: list[dict[str, Any]] = []
    for line in text.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        pid, secs, args = int(parts[0]), int(parts[1]), parts[2]
        if f"-m {_BRIDGE}" in args and "--out" in args:
            try:
                argv = shlex.split(args)
            except ValueError:
                argv = args.split()
            out = argv[argv.index("--out") + 1] if "--out" in argv[:-1] else None
            size = argv[argv.index("--chunk-size") + 1] if "--chunk-size" in argv[:-1] else ""
            listed = argv[argv.index("--tlid-file") + 1] if "--tlid-file" in argv[:-1] else None
            bridges.append({"pid": pid, "elapsed_s": secs, "out": out, "pool": "--pool" in argv,
                            "tlid_file": "--tlid-file" in argv, "tlid_path": listed,
                            "chunk_size": int(size) if size.isdigit() else None})
    return bridges


def parse_log(text: str) -> dict[str, Any]:
    """The chunk total the running step announced, and the run's stage lines.

    One log holds several bridges in turn (a smoke, then the full scan), so a total counts only
    until the next step or attempt starts: python holds its output back, and the full scan's own
    line can be hours late.
    """
    total = lots = None
    costliest = False
    for m in re.finditer(r"bridge: ([\d,]+) lots in ([\d,]+) chunks([^\n]*)", text):
        lots, total = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
        costliest = "costliest first" in m.group(3)
        if re.search(r"^== .*\b(start|attempt)\b", text[m.end():], re.MULTILINE):
            lots = total = None
    stages = [ln.strip() for ln in text.splitlines() if ln.startswith("== ")]
    return {"chunks_total": total, "lots_total": lots, "stages": stages[-6:], "costliest_first": costliest}


def parts_progress(parts: Path, now: float, window: float = PACE_WINDOW,
                   chunk_size: int | None = None) -> dict[str, Any]:
    """Chunks and lots written so far, chunks by machine, and the pace over the last ``window`` seconds.

    A part's lots come from ``pool.jsonl``; a part it does not name counts ``chunk_size``."""
    done = recent = highest = lots = 0
    by_part: dict[int, str] = {}
    lots_in: dict[int, int] = {}
    pool_file = parts / "pool.jsonl"
    if pool_file.exists():
        for line in pool_file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
                if isinstance(rec, dict):
                    by_part[int(rec["part"])] = str(rec.get("machine", "?"))
                    if isinstance(rec.get("lots"), int):
                        lots_in[int(rec["part"])] = rec["lots"]
            except (ValueError, KeyError, TypeError):
                continue
    machines: dict[str, int] = {}
    recent_by: dict[str, int] = {}
    if parts.is_dir():
        for entry in os.scandir(parts):
            stem = entry.name.split(".", 1)[0]
            if not (entry.name.endswith(".parquet") and stem.isdigit()):
                continue
            done += 1
            highest = max(highest, int(stem) + 1)
            lots += lots_in.get(int(stem), chunk_size or 0)
            who = by_part.get(int(stem), "137 (local)" if not by_part else "?")
            machines[who] = machines.get(who, 0) + 1
            if now - entry.stat().st_mtime <= window:
                recent += 1
                recent_by[who] = recent_by.get(who, 0) + 1
    per_hour = recent * 3600.0 / window
    return {"chunks_done": done, "by_machine": dict(sorted(machines.items())),
            "last_hour_by_machine": dict(sorted(recent_by.items())), "per_hour": per_hour,
            "lots_done": lots, "highest": highest}


def scope_of(listed: Path) -> dict[str, Any]:
    """A scoped scan's list: how many lots it names, and the ``scope.json`` beside it, if any."""
    out: dict[str, Any] = {"listed": None, "scope": None}
    try:
        with open(listed, encoding="utf-8", errors="replace") as fh:
            out["listed"] = sum(1 for line in fh if line.strip())
    except OSError:
        pass
    summary = load_json(listed.with_name("scope.json"), None)
    if isinstance(summary, dict) and isinstance(summary.get("lots"), int):
        reasons = summary.get("reasons")
        out["scope"] = {"lots": summary["lots"], "kind": str(summary.get("kind", "scoped")),
                        "reasons": {str(k): v for k, v in reasons.items() if isinstance(v, int)}
                        if isinstance(reasons, dict) else {}}
    return out


def scan_status(bridge: dict[str, Any], now: float) -> dict[str, Any]:
    out = Path(bridge["out"]) if bridge.get("out") else None
    log_path = None
    try:
        log_path = os.readlink(f"/proc/{bridge['pid']}/fd/1")
    except OSError:
        pass
    log: dict[str, Any] = {"chunks_total": None, "lots_total": None, "stages": [], "costliest_first": False}
    if log_path and os.path.isfile(log_path):
        with open(log_path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(log_path) - 2_000_000))
            log = parse_log(fh.read().decode("utf-8", errors="replace"))
    size = bridge.get("chunk_size")
    prog = (parts_progress(out / "parts", now, chunk_size=size) if out else
            {"chunks_done": 0, "lots_done": 0, "by_machine": {}, "per_hour": 0.0, "last_hour_by_machine": {}})
    # Batches run costliest first, not in number order, so the highest number written soon sits close
    # to the total; it stands in until the scan's own line reaches the log.
    highest = prog.pop("highest", 0)
    guessed = log["chunks_total"] is None and log["costliest_first"] and highest > 0
    lots_guessed = False
    if guessed:
        log["chunks_total"] = highest
        if log["lots_total"] is None and size:
            log["lots_total"], lots_guessed = highest * size, True
    scope: dict[str, Any] = {"listed": None, "scope": None}
    if bridge.get("tlid_path"):
        listed = Path(bridge["tlid_path"])
        if not listed.is_absolute():
            try:
                listed = Path(os.readlink(f"/proc/{bridge['pid']}/cwd")) / listed
            except OSError:
                pass
        scope = scope_of(listed)
        # The list, until the bridge says how many of its lots it found.
        if scope["listed"] and (log["lots_total"] is None or lots_guessed):
            log["lots_total"], lots_guessed = scope["listed"], True
    total = log["chunks_total"]
    left = None
    if total is not None and prog["per_hour"] > 0:
        left = max(0, total - prog["chunks_done"]) / prog["per_hour"] * 3600.0
    name = out.parent.name if out and out.name in ("new", "out", "tbase", "base") else (out.name if out else "?")
    return {**bridge, **log, **prog, **scope, "name": name, "log": log_path, "seconds_left": left,
            "total_is_estimate": guessed, "lots_total_is_estimate": lots_guessed,
            "kind": "scoped" if bridge.get("tlid_file") else "full"}


def gather(now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    machines = load_json(MACHINES, {}).get("machines", []) or [{"name": "lot-analysis", "address": "local"}]
    with ThreadPoolExecutor(max_workers=8) as ex:
        probed = list(ex.map(probe, machines))
    try:
        ps = subprocess.run(["ps", "-eo", "pid=,etimes=,args="], capture_output=True, text=True, timeout=10).stdout
    except (subprocess.TimeoutExpired, OSError):
        ps = ""
    names = {str(m["host"]): str(m.get("name", m["host"])) for m in machines if m.get("host")}
    scans = [_named(scan_status(b, now), names) for b in parse_ps(ps)]
    return {"updated": now, "machines": probed, "ray_nodes": ray_nodes(), "scans": scans,
            "planned": load_json(PLANNED, [])}


def _named(scan: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """The per-machine counts under the names the page shows (``predator``, not its hostname)."""
    for key in ("by_machine", "last_hour_by_machine"):
        counts: dict[str, int] = {}
        for host, n in scan.get(key, {}).items():
            counts[names.get(host, host)] = counts.get(names.get(host, host), 0) + n
        scan[key] = counts
    return scan


# ---------------------------------------------------------------- page


def _dur(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return f"{d}d {h}h" if d else (f"{h}h {m:02d}m" if h else f"{m}m")


def _e(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def render(snap: dict[str, Any]) -> str:
    rows = []
    for m in snap.get("machines", []):
        if m.get("online"):
            mem = (f"{(m['mem_total_mb'] - m['mem_avail_mb']) / 1024:.1f} / {m['mem_total_mb'] / 1024:.1f} GB"
                   if m.get("mem_total_mb") and m.get("mem_avail_mb") is not None else "-")
            pool = "in pool" if m.get("service") == "active" else f"pool service {m.get('service') or 'absent'}"
            state = f'<span class="dot on"></span>online, {_e(pool)}'
            cells = [f"{m.get('load1') or 0:.1f}", _e(m.get("threads")), _e(m.get("lent")),
                     f"{_e(m.get('busy'))} / {_e(m.get('slots'))}", mem, _dur(m.get("uptime_s"))]
        else:
            state = f'<span class="dot off"></span>offline <small>{_e(m.get("error"))}</small>'
            cells = ["-"] * 6
        rows.append(f"<tr><td><b>{_e(m.get('name'))}</b><br><small>{_e(m.get('specs'))}</small></td>"
                    f"<td>{state}</td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    machines = ("<table><tr><th>Machine</th><th>Heartbeat</th><th>Load</th><th>Threads</th><th>CPUs lent</th>"
                "<th>Batches running / slots</th><th>Memory used</th><th>Up</th></tr>" + "".join(rows) + "</table>")

    scans = []
    for s in snap.get("scans", []):
        total, done = s.get("chunks_total"), s.get("chunks_done", 0)
        pct = 100.0 * done / total if total else 0.0
        bar = (f'<div class="bar"><div style="width:{min(pct, 100):.1f}%"></div></div>'
               f"<p><b>{done:,}</b> of {'about ' if s.get('total_is_estimate') else ''}{total:,} batches ({pct:.1f}%)" if total else
               f"<p><b>{done:,}</b> batches done (total not announced yet)")
        bar += (f" &middot; {s.get('per_hour', 0):.0f} batches in the last hour"
                f" &middot; about <b>{_dur(s.get('seconds_left'))}</b> left at that pace"
                + (" <small>(the biggest lots go first, so the pace picks up and this shrinks)</small>"
                   if s.get("costliest_first") else "") + "</p>")
        lots_total, lots_done = s.get("lots_total"), s.get("lots_done") or 0
        what = "every lot" if s.get("kind") == "full" else "a list of lots"
        bar += (f"<p>Lots: <b>{lots_done:,}</b> of {'about ' if s.get('lots_total_is_estimate') else ''}"
                f"{lots_total:,} screened ({what})</p>" if lots_total else
                f"<p>Lots: <b>{lots_done:,}</b> screened ({what}; total not announced yet)</p>")
        sc = s.get("scope")
        if sc:
            why = ", ".join(f"{_e(k)} {v:,}" for k, v in sc.get("reasons", {}).items()) or "-"
            bar += f"<p>Why these lots: {why}</p>"
        share = ", ".join(f"{_e(k)} {v:,}" for k, v in s.get("by_machine", {}).items()) or "-"
        recent = ", ".join(f"{_e(k)} {v:,}" for k, v in s.get("last_hour_by_machine", {}).items()) or "-"
        stages = "".join(f"<li><code>{_e(x)}</code></li>" for x in s.get("stages", []))
        where = "the pool" if s.get("pool") else "137 alone"
        scans.append(f"<div class='card'><h3>{_e(s.get('name'))} <small>({_e(s.get('kind'))} scan on {where}, "
                     f"running {_dur(s.get('elapsed_s'))})</small></h3>{bar}"
                     f"<p>By machine: {share}<br>Last hour: {recent}</p>"
                     + (f"<details><summary>Run stages</summary><ul>{stages}</ul></details>" if stages else "")
                     + "</div>")
    scans_html = "".join(scans) or "<p class='muted'>No scan is running.</p>"

    planned = snap.get("planned") or []
    if isinstance(planned, dict):
        planned = planned.get("planned", [])
    plan_rows = "".join(f"<li><b>{_e(p.get('name'))}</b> {_e(p.get('when'))}"
                        f"{(' &mdash; ' + _e(p.get('notes'))) if p.get('notes') else ''}</li>"
                        for p in planned if isinstance(p, dict))
    planned_html = f"<ul>{plan_rows}</ul>" if plan_rows else "<p class='muted'>Nothing listed.</p>"

    nodes = snap.get("ray_nodes")
    updated = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snap.get("updated", time.time())))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{REFRESH}"><title>Compute pool</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:1.5rem;max-width:1100px;color:#1d1d1f;background:#fafafa}}
h1{{margin:0 0 .2rem}} h2{{margin-top:1.8rem;border-bottom:1px solid #ddd;padding-bottom:.3rem}}
table{{border-collapse:collapse;width:100%;background:#fff}} th,td{{padding:.45rem .6rem;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
th{{font-size:.85rem;color:#555}} small,.muted{{color:#777}} code{{font-size:.8rem}}
.dot{{display:inline-block;width:.65rem;height:.65rem;border-radius:50%;margin-right:.35rem}} .on{{background:#2e9d4f}} .off{{background:#c83a3a}}
.card{{background:#fff;border:1px solid #e3e3e3;border-radius:8px;padding:.8rem 1rem;margin:.8rem 0}}
.bar{{background:#eee;border-radius:4px;height:14px;overflow:hidden}} .bar div{{background:#3a72c8;height:100%}}
@media (prefers-color-scheme:dark){{body{{background:#161616;color:#e8e8e8}} table,.card{{background:#1f1f1f;border-color:#333}}
th,td{{border-color:#2c2c2c}} th{{color:#aaa}} .bar{{background:#333}}}}
</style></head><body>
<h1>Compute pool</h1><p class="muted">Updated {updated} &middot; refreshes every {REFRESH} s &middot;
Ray counts {nodes if nodes is not None else "?"} machine(s) in the pool</p>
<h2>Machines</h2>{machines}
<h2>Current scan</h2>{scans_html}
<h2>Planned scans</h2>{planned_html}
</body></html>"""


# ---------------------------------------------------------------- server


class _State:
    snap: dict[str, Any] = {"updated": time.time(), "machines": [], "scans": [], "planned": []}
    lock = threading.Lock()


def _collector() -> None:
    while True:
        try:
            snap = gather()
        except Exception as exc:  # keep serving the last good picture
            snap = {**_State.snap, "error": repr(exc)}
        with _State.lock:
            _State.snap = snap
        time.sleep(REFRESH)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        with _State.lock:
            snap = _State.snap
        if self.path in ("/", "/index.html"):
            body, kind = render(snap).encode("utf-8"), "text/html; charset=utf-8"
        elif self.path == "/status.json":
            body, kind = json.dumps(snap, default=str).encode("utf-8"), "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


def main() -> int:
    threading.Thread(target=_collector, daemon=True).start()
    ThreadingHTTPServer((BIND, PORT), _Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
