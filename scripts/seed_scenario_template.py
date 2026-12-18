"""Put a ready-made financing template into an organization (one-shot).

A template definition is a JSON file with ``name``, ``description``,
``project_type`` and ``template_json`` (the shape "Save as template" stores:
``app/exporters/template_export.py``). The row lands in ``scenario_templates``
where the OM review page's "Build the deal" and Settings list it.

Idempotent: a template of the same name in that organization is left alone,
or rewritten with ``--replace``.

Run inside the api container:
  python scripts/seed_scenario_template.py --org <org-slug> \
      --file scripts/templates/agency_bond_deal.json [--replace]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def load_definition(path: str | Path) -> dict[str, Any]:
    """Read and sanity-check a template definition file."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    name = str(doc.get("name") or "").strip()
    body = doc.get("template_json")
    if not name or not isinstance(body, dict) or not isinstance(body.get("capital_modules"), list):
        raise ValueError(f"{path}: needs a name and a template_json with capital_modules")
    return doc


async def upsert_template(
    session: AsyncSession, org_id, definition: dict[str, Any], *, replace: bool = False,
) -> tuple[Any, str]:
    """Create the organization's template from ``definition``.

    Returns ``(template, "created" | "replaced" | "kept")``. Does not commit."""
    from app.models.scenario_template import ScenarioTemplate

    name = str(definition["name"]).strip()[:200]
    existing = (await session.execute(
        select(ScenarioTemplate).where(
            ScenarioTemplate.org_id == org_id, ScenarioTemplate.name == name)
    )).scalars().first()
    if existing is not None and not replace:
        return existing, "kept"
    fields = {
        "description": (str(definition.get("description") or "").strip()[:500] or None),
        "project_type": definition.get("project_type"),
        "template_json": definition["template_json"],
    }
    if existing is not None:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing, "replaced"
    row = ScenarioTemplate(org_id=org_id, name=name, created_at=datetime.now(UTC), **fields)
    session.add(row)
    await session.flush()
    return row, "created"


async def _main(org_slug: str, path: str, replace: bool) -> int:
    from app.db import AsyncSessionLocal
    from app.models.org import Organization

    definition = load_definition(path)
    async with AsyncSessionLocal() as session:
        org = (await session.execute(
            select(Organization).where(Organization.slug == org_slug)
        )).scalar_one_or_none()
        if org is None:
            print(f"No organization with slug {org_slug!r}.")
            return 1
        row, outcome = await upsert_template(session, org.id, definition, replace=replace)
        await session.commit()
        print(f"{outcome}: template {row.name!r} ({row.id}) in {org.name}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--org", required=True, help="organization slug")
    parser.add_argument("--file", required=True, help="template definition JSON")
    parser.add_argument("--replace", action="store_true",
                        help="rewrite a template of the same name")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_main(args.org, args.file, args.replace)))
