"""Send one Message Batch billed to the monthly API credit, wait, and record its cost.

Shared by the monthly reads (FOLLOWUPS 217, 230). The ledger rules are the
credit worker's (``scripts/credit_worker.py``): a ``start`` row reserves a ceiling
before anything is sent, a ``done`` row records what the answers really cost, and
nothing is sent if the reservation would pass the stop line.

The batch id is written to ``<out>/batch.json`` first, so a run that is stopped
while it waits picks the same batch up again instead of paying for a second one.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import credit_worker  # noqa: E402

from flats.watch.cited_read import cost_usd, estimate_usd  # noqa: E402

POLL_SECONDS = 60


def run(name: str, requests: list[dict], out: Path, *, tier: int = 1,
        sleep=time.sleep, client=None) -> dict[str, dict] | None:
    """Return ``{custom_id: message as a dict}`` for the requests that succeeded.

    ``None`` when nothing was sent: no requests, or refused at the stop line.
    """
    if not requests:
        return {}
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "batch.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    # Resume only the same batch: a different set of requests in the same folder is a new run.
    digest = hashlib.sha256(json.dumps(requests, sort_keys=True).encode("utf-8")).hexdigest()
    if state and state.get("digest") != digest:
        state_path.rename(out / f"batch.{state.get('batch_id', 'old')}.json")
        state = {}
    if client is None:
        import anthropic

        client = anthropic.Anthropic(api_key=credit_worker._key())

    if not state.get("batch_id"):
        reserve = estimate_usd(requests)
        ceiling = float(os.environ.get("CREDIT_BATCH_MAX_USD", "0") or 0)
        if ceiling and reserve > ceiling:  # the monthly runner's per-step budget
            print(f"REFUSED {name}: ceiling ${reserve:.2f} > this step's budget ${ceiling:.2f}")
            return None
        spent = credit_worker.committed()
        if spent + reserve > credit_worker.STOP_LINE_USD:
            print(f"REFUSED {name}: committed ${spent:.2f} + ceiling ${reserve:.2f} "
                  f"> ${credit_worker.STOP_LINE_USD:.2f}")
            return None
        run_id = uuid.uuid4().hex[:12]
        credit_worker._append({"event": "start", "id": run_id, "name": name, "tier": tier,
                               "budget_usd": reserve, "brief": f"batch of {len(requests)}",
                               "cwd": str(out), "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        batch = client.messages.batches.create(requests=requests)
        state = {"batch_id": batch.id, "run_id": run_id, "reserved": reserve,
                 "started": time.time(), "digest": digest}
        state_path.write_text(json.dumps(state), encoding="utf-8")
        print(f"{name}: batch {batch.id}, {len(requests)} request(s), ceiling ${reserve:.2f}")

    while True:
        batch = client.messages.batches.retrieve(state["batch_id"])
        if batch.processing_status == "ended":
            break
        sleep(POLL_SECONDS)

    answers: dict[str, dict] = {}
    cost = 0.0
    problems = []
    for result in client.messages.batches.results(state["batch_id"]):
        if result.result.type == "succeeded":
            message = result.result.message.model_dump()
            answers[result.custom_id] = message
            cost += cost_usd(message.get("usage") or {})
        else:
            problems.append(f"{result.custom_id}: {result.result.type}")
    (out / "answers.json").write_text(json.dumps(answers, indent=1), encoding="utf-8")
    outcome = "success" if not problems else "partial: " + "; ".join(problems)[:300]
    if not state.get("recorded"):
        credit_worker._append({"event": "done", "id": state["run_id"], "name": name,
                               "cost_usd": round(cost, 4), "outcome": outcome, "turns": len(answers),
                               "minutes": round((time.time() - state["started"]) / 60, 1)})
        state["recorded"] = True
        state_path.write_text(json.dumps(state), encoding="utf-8")
    print(f"{name}: ${cost:.2f} {outcome}; committed now ${credit_worker.committed():.2f}")
    return answers
