# RE-Modeling Platform — Project Overview

A self-hosted real estate financial modeling and deal intelligence platform. It combines **Crexi** commercial-listing ingestion and KNN market comps with a full deal underwriting engine and an interactive model builder UI — all running on private infrastructure.

> **Scope (2026-06):** the original parcel / county-GIS intelligence half was **decommissioned** — see the Archive at the end of this doc. Live data intelligence is Crexi listings + KNN comps.

---

## 1. Project Intent

The platform exists to answer two questions for a real estate investment team:

**"What is on the market?"** — A continuously refreshed inventory of **Crexi** commercial listings in the target market (Multnomah + Clackamas County, OR, excluding Portland), with KNN comps to benchmark each against similar properties.

**"Does this deal work?"** — A full financial model for any deal under consideration: uses, sources, debt carry, operating cash flow, equity waterfall, draw schedule, and sensitivity analysis — with all outputs exportable to Excel.

A listing flows into an Opportunity, which a Deal attaches to when the team decides to pursue. (The original county-GIS *parcel* inventory that pre-seeded properties before they were listed was decommissioned — see Archive.)

---

## 2. Tech Stack

### Infrastructure

| Layer | Detail |
|---|---|
| **Host** | Proxmox homelab |
| **VM 114 (dockervm)** | Primary application VM — runs all Docker containers |
| **LXC 109** | NGINX reverse proxy (routes `*.ketch.media` subdomains) |
| **LXC 112** | MCP servers (Proxmox, Home Assistant, Node-RED, Wallabag) |
| **PostgreSQL** | Docker container on VM 114, persistent volume |
| **Redis** | Docker container on VM 114, Celery broker + backend |

### Application

| Component | Technology |
|---|---|
| **API** | FastAPI 0.110+ (async, Python 3.12+) |
| **ORM / DB** | SQLAlchemy 2.0+ (async) + asyncpg + Alembic migrations |
| **Task queue** | Celery 5.3+ (2 worker queues: default, analysis) |
| **Templates** | Jinja2 3.1+ rendered server-side, progressive enhancement via HTMX |
| **Financial math** | pyxirr (IRR/XIRR), custom engine modules |
| **HTTP / scraping** | httpx, curl-cffi (TLS fingerprint spoofing) |
| **Address parsing** | usaddress 0.5.10 |
| **Excel I/O** | openpyxl 3.1 |
| **Validation** | Pydantic v2 |
| **Package manager** | uv (fast pip replacement) |
| **Container** | Docker + docker-compose; Python 3.12-slim base image |

### External Data Sources

| Source | Data |
|---|---|
| **Crexi** | Commercial listings — the one live scraper. Fetches `api.crexi.com` **directly** (no proxy) since 2026-06-14 (commit `c0648b1`); the legacy ProxyOn residential proxy expired and its dead config silently broke the nightly scrape May–Jun 2026. Proxy routing can be re-enabled via `crexi_use_proxy` if Crexi ever blocks the host IP. |

> LoopNet, Portland Maps, Oregon City, Clackamas County, Gresham ArcGIS, Oregon Address Points, and REALie were **decommissioned** with the parcel subsystem — see Archive.

---

## 3. Major Components

### 3a. Data Ingestion (Crexi Listings)

The platform ingests **Crexi** commercial listings into an Opportunity inventory. Key subsystems:

- **Crexi scraper** (`app/scrapers/crexi.py` + `app/tasks/scraper.py`) — fetches `api.crexi.com` directly (no proxy; direct is the default since 2026-06-14, commit `c0648b1`), normalizes raw responses into the shared Opportunity schema; daily Celery beat on the default queue.
- **Deduplication engine** (`app/scrapers/dedup.py`) — fuzzy matching on address + unit count to flag near-duplicate Crexi listings for human review.
- **KNN comps** (`app/engines/market.py`) — benchmarks an Opportunity against similar listings; see [MARKET_MODEL.md](MARKET_MODEL.md).

> The parcel / county-GIS intelligence layer (multi-source scrapers, parcel enrichment, parcel seeding, GIS cache) was **decommissioned** — see Archive.

See: [docs/ops/](docs/ops/) for operational runbooks, [docs/verification/](docs/verification/) for QA baselines.

### 3b. Financial Analysis Engines

All computation is pure Python, no spreadsheet backend. Located in `app/engines/`:

| Engine | Purpose |
|---|---|
| `cashflow.py` | Monthly cash flow projection: revenue, OpEx, debt service, NOI |
| `draw_schedule.py` | Auto-sized construction draws; self-referential formula so each draw fully funds its own carry cost |
| `waterfall.py` | Equity distribution waterfall (LP/GP splits, IRR hurdles, preferred return) |
| `underwriting.py` | Deal-level underwriting metrics (cap rate, CoC, IRR, DSCR, LTV) |
| `sensitivity.py` | Multi-variable sensitivity tables |

The draw schedule engine handles the self-referential sizing problem: `D = (uses + B×r×n) / (1 - r×n)`, ensuring each draw covers carry on its own outstanding balance without iteration.

See: [docs/testing-strategy.md](docs/testing-strategy.md) for engine test coverage approach.

### 3c. Deal & Scenario Data Model

`app/models/` — schema defined by Alembic migrations (see `alembic/versions/` for the current head):

- **Deal** → Opportunity → Project → Milestones (timeline)
- **Scenario** → UseLines, CapitalModules, IncomeStreams, ExpenseLines, DrawSources, WaterfallTiers
- **Portfolio** → Portfolio entries linking deals to portfolios
- **Output** — `OperationalOutputs` (computed cashflow, stored as JSON blob)

### 3d. Model Builder UI

An HTMX-driven interface (`app/templates/`) that lets a user build and run a full deal model without leaving the browser. Modules load progressively; each saves immediately via HTMX partial swaps.

| Module | What it does |
|---|---|
| **1 · Uses** | Construction costs, soft costs, reserves by phase |
| **2 · Sources** | Debt and equity capital stack |
| **3 · Revenue** | Income streams (rent rolls, laundry, parking, etc.) |
| **4 · OpEx** | Operating expense lines |
| **5 · Carrying** | Debt service (I/O or P&I by phase) |
| **6 · Owners & Profit** | Equity ownership, deferred developer fee, profit share |
| **7 · Divestment Uses** | Exit costs |
| **8 · Divestment Waterfall** | Sale proceeds distribution |
| **Cash Flow** | Computed monthly output table |
| **Draw Schedule** | Auto-sized draws, carry, reserve floors, source Gantt |

See: [docs/ui-plan.md](docs/ui-plan.md) for the full UI specification.

### 3e. Listings Browser

Full-screen Opportunities table with filter sidebar (status, price, zoning, county, broker, property type) and a dedup comparison UI for resolving near-duplicate Crexi listings.

> The parcel browser, parcel detail drawer (ownership / assessment / geometry / map), and the Map (Leaflet / zone painter) were **decommissioned** — see Archive.

### 3f. Email Ingest

Inbound email → deal pipeline (`app/tasks/email_ingest.py`, `app/api/routers/email_ingest.py`). Brokers email deals to `deals@viciniti.deals`; a webhook creates an `InboundEmail` row and queues a Celery task that:

1. Fetches the raw MIME from the Resend API, extracts body text + attachments.
2. Stages `.xlsx`/`.xlsm`/`.xlsb`/`.pdf` attachments in **Redis** (7-day TTL) so the deal-setup wizard's pro forma import can consume them later without re-upload.
3. Runs a **local LLM extraction** (Ollama, `qwen2.5:7b` by default via OpenAI-compatible endpoint) over subject + body to extract address, asking price, unit count, property type, and broker contact.
4. Stages the extracted fields as `EmailDealSuggestion` rows and parks the email at `pending_review` — the task creates **nothing** deal-side.

Deal/Scenario/Project creation happens only when a human submits the side-by-side review page; accepted broker name/email suggestions are resolved via `find_or_create_broker_by_email` and linked to the created Opportunity (`broker_id`).

### 3g. Document Room

Per-project file store (`documents` table + `app/storage/documents.py`). File **bytes live on disk** at `/app/data/doc_room/` (under the `./data:/app/data` bind mount) — **Postgres holds metadata only** (filename, sha256, storage key, task/stage labels). Includes per-task organization, Office→PDF previews, and revocable guest share links (`document_shares` per project, `deal_shares` deal-wide). This directory must be part of the backup routine; Postgres-only backups miss the file bytes.

### 3h. Exports

The **investor workbook** (`app/exporters/investor_export.py`, profile-selectable: `internal` / `lp` / `lender` / `proforma`) is the only Excel export — the legacy round-trip `excel_export.py` was deleted 2026-07. **JSON export/import** (`app/exporters/json_export.py` / `json_import.py`) is the canonical round-trip format.

---

## 4. Deployment

```
git push origin main
  └─► VM 114: /root/deploy-vicinitideals.sh
        git pull → docker build → alembic upgrade head → docker-compose up -d → health check
```

Domain: `viciniti.deals` (proxied by LXC 109 NGINX)

Docker services defined in `docker-compose.yml`:
- `vicinitideals-api` (FastAPI, port 8001→8000)
- `vicinitideals-worker-default` (Celery, `-Q default -c 2`)
- `vicinitideals-worker-analysis` (Celery, `-Q analysis -c 2`)
- `vicinitideals-worker-om` (Celery, `-Q om --autoscale=10,1`): OM email/upload reading only
- `vicinitideals-beat` (Celery beat scheduler)
- `vicinitideals-static` (nginx:alpine, port 8002)
- `re-modeling-postgres` (PostgreSQL 16)
- `re-modeling-redis` (Redis 7)

See: [docs/ops/](docs/ops/) for release checklist and rollback runbook.

---

## 5. Key Docs

| Document | Contents |
|---|---|
| [docs/TESTING.md](docs/TESTING.md) | Current test infrastructure, commands, corpus-census rule, CI pipeline |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | Accepted limitations and deferred fixes |
| [docs/testing-strategy.md](docs/testing-strategy.md) | Historical test design doc (stale) |
| [docs/ui-plan.md](docs/ui-plan.md) | Model builder UI specification, module breakdown |
| [docs/ops/](docs/ops/) | Release checklist, rollback runbook, observability SLO spec |
| [docs/verification/](docs/verification/) | QA test matrix, model output drift baselines |
| [docs/security/](docs/security/) | Security considerations |
| [docs/api/](docs/api/examples/) | API payload examples |

---

## 6. Repository layout

```
app/
  api/routers/
    ui_model_builder.py  # Model builder routes (builder page, panel, forms, sensitivity, calc status)
    ui_settings.py       # Settings, org, source vehicles, scenario templates
    ui_deals_pipeline.py # Deal list/CRUD, opportunities, opp wizard, deal creation
    ui_wizards.py        # Timeline wizard, deal setup wizard
    ui_model_outputs.py  # Excel/investor export, draw schedule, NOI, history
    ui_data_intel.py     # Brokers, Crexi-sourced oppos, Crexi dedup
    ui_portfolios.py     # Portfolios, deal search, saved filters
    ui_helpers.py        # Shared helpers (auth/scope, formatting, base context)
    auth_routes.py     # Login, register, verify email, password reset
    capital.py         # Capital stack API
    deals.py, scenarios.py, projects.py, listings.py, parcels.py, ...
  engines/
    cashflow.py        # Monthly cashflow engine (~1800 lines)
    draw_schedule.py   # Self-referential draw sizing
    waterfall.py       # Equity distribution waterfall
    underwriting.py    # Deal metrics (cap rate, CoC, IRR, DSCR, LTV)
    sensitivity.py     # Multi-variable sensitivity tables
  models/
    deal.py            # Deal, Scenario, OperationalInputs, UseLine, IncomeStream, OpEx
    capital.py         # CapitalModule, WaterfallTier, DrawSource
    milestone.py       # Timeline milestones with trigger chains
    project.py         # Project, Opportunity
    parcel.py, scraped_listing.py, org.py, ...
  schemas/
    capital.py         # Pydantic schemas for JSONB columns (source/carry/exit_terms)
    deal.py            # JSON export/import schemas
  emails/
    sender.py          # Async Resend wrapper (httpx, no SDK)
    tokens.py          # itsdangerous token generation
    templates/         # Email HTML templates
  scrapers/            # One module per data source
  tasks/               # Celery tasks (scraping, parcel seed, analysis)
  exporters/           # Excel + JSON export/import
  templates/           # Jinja2 HTML templates (HTMX partials in templates/partials/)
  config.py            # pydantic-settings (reads .env)
  scripts/             # CLI utilities (seed_e2e_user.py, check_promotion_gates.py)
alembic/versions/      # Alembic migrations — check the directory for the current head
tests/
  engines/             # Unit tests: cashflow, draw_schedule, underwriting, waterfall
  api/, models/, exporters/, scrapers/, tasks/, contract/, services/, scripts/
  e2e/                 # Playwright E2E tests
  conftest.py          # Shared fixtures: per-run Postgres test DB, seed helpers
scripts/               # Ops/CLI utilities (post-deploy smoke, audits, backfills)
  check_flats_firewall.py  # Enforces the FLATS / financial-engine boundary (runs in CI)
flats/                 # FLATS — parcel screening. Imports nothing from app/engines.
  rules/
    fields.py          # Field registry — the one place a zoning standard is named
    model.py           # Provenance-bearing Value; draft -> verified -> stale lifecycle
    loader.py          # jurisdiction YAML -> Layer objects, accumulating all errors
    resolver.py        # state -> county -> city resolution, with `preempts` override
    ledger.py          # Coverage ledger (missing zones) + clause ledger (missing rules)
  normalize/condo.py   # Condo / air-parcel detector — recall-biased three verdicts
  ingest/              # County data into the screen: acquire (dated, checksummed source copies), normalize (every lot, pre-measure),
                       # assign (one answer per lot), splice (partial re-screen), delta (what lots did between copies),
                       # quadfit (bridge read), lot_prices, county_accounts, probe/checks/status (county-copy health and promotion gate),
                       # transit, overpass, institutional, flatter, batch, sources (data-source registry)
  geom/                # Lot geometry: name the edges, cut the buildable envelope (edges, envelope, corner, alley, street_*, ...)
  fit/                 # Geometric fitment: can the pod's rectangle sit in the buildable area; no zoning judgement
  score/               # Slack, tolerance and the GREEN/YELLOW/RED/UNKNOWN verdict; flags, margins, room, relief, price per home
  provenance/          # Verbatim source text behind every encoded number, and the drift watch on it (store, staleness, repoint, sheet)
  designs/model.py     # The design catalog — the buildings FLATS screens lots for
  tax/                 # Property-tax impact snapshot: Measure 5/50 arithmetic (oregon), county rates, three scenarios (impact)
  io/                  # Placeholder package (empty)
  watch/dlcd.py        # Weekly DLCD plan-amendment notice fetch, parse and list
  rulings.py           # Rulings register: decisions about how a lot is read, and adopted-but-not-in-force code changes
  encode/              # port_quadfit.py (one-shot import), backlog.py (work queue)
                       # words.py — the word-review queue: what a city's own
                       # definitions mean for the numbers we measured in them.
                       # Worked *before* signing, not after.
    sweep/             # Read a code document blind and ask what FLATS has no name for (chunk, ask, audit, journal)
  config/jurisdictions/or/<county>/<city>.yaml   # The encoded rules
  tests/               # flats/tests: runs in the CI light gate; no DB fixtures (also tests/services, tests/scripts for FLATS glue)
  scripts/flats_*.py   # CLI: backfill_lot_prices, county_accounts, dlcd_watch, drain_* (crossref/flag_decisions/reading/signatures/word rulings),
                       # flags, load_bridge, page_check_reopen/reply, probe, promote, snapshot, stage_quadfit_raw, tax_snapshot, weekly_chain
  app/services/flats_*.py  # flats_flags (flag history), flats_price (price per home as SQL), flats_refresh (county-copy ledger)
  app/tasks/flats_*.py     # flats_flags (nightly flag history), flats_probe (monthly county-source check)
  app/api/routers/     # flats_api.py (property lookup JSON for agents); ui_flats.py (rule review), ui_flats_check.py, ui_flats_flags.py
Lot Analysis/
  FLATS_PLAN.md        # FLATS architecture, encoding standard, build order
  quadfit/             # FLATS' predecessor pipeline (s0-s7). Being replaced.
docs/
  FINANCIAL_MODEL.md   # Math reference for the financial engine
  PROJECT_OVERVIEW.md  # This file
  TESTING.md           # Current test infrastructure and runbooks
  KNOWN_ISSUES.md      # Accepted limitations and deferred fixes
  Troubleshooting/     # Per-symptom debug guides (start here when something breaks)
  ops/, security/, verification/, wireframes/
```

---

## 7. Engine and data-model concepts

### Financial Engine (cashflow.py)

- **4 carry types**: `io_only` (True IO), `interest_reserve` (avg-draw, day-precise via `period_interest_months()`), `capitalized_interest` (PIK, full-balance, day-precise via `period_interest_months()`), `pi` (amortizing). Statistical `(N+1)/2` and `N` factors are used for the principal sizing solve; period-level cash flows use `app/engines/interest.py:period_interest_months()` with actual day-count conventions.
- **Per-loan active windows**: each loan's pre-op months from `_loan_pre_op_months(module)`, NOT global `constr_months_total`
- **`_PERIOD_TYPE_RANK` + `_APS_TO_RANK`**: maps `active_phase_start` to phase ordering for windowed month counting
- **Auto-sizing**: `_auto_size_debt_modules()` with one-pass algebraic divisor fold-in for closing costs (Sources = Uses invariant)
- **DSCR-capped mode**: principal capped via `newton_solve.solve_principal_for_dscr()` (Newton-Raphson with bisection fallback); when DSCR cap binds, gap is surfaced to user
- **Source-Use eligibility**: `app/engines/source_routing.py` — `eligible_sources_for_use()` / `route_use_to_sources()`; permissive by default, whitelist via `capital_modules.eligible_use_tags` or `use_lines.eligible_module_ids`
- **Default loan closing costs**: `_DEFAULT_LOAN_COSTS` table per `funder_type`
- **`vehicle_type` + `equity_role` are canonical** on `CapitalModule` (post-0085); `funder_type` is a legacy bridge field retained for backward compat
- Uses `Decimal` arithmetic throughout (`MONEY_PLACES = Decimal("0.000001")`)

### Milestone Timeline

- Milestones use **trigger chains** (`trigger_milestone_id`) — `computed_start()` resolves dates via chain-walk
- Timeline wizard does **two-pass creation**: Pass 1 creates milestones with durations, Pass 2 wires trigger IDs
- Without trigger chains, engine falls back to `OperationalInputs.*_months` scalars (NULL → 1mo fallback) — production bug fixed in commit `5d5caf4`

### Entity Hierarchy

```
Deal → Opportunity → Project → Milestones (timeline)
Scenario → UseLines, CapitalModules, IncomeStreams, ExpenseLines, DrawSources, WaterfallTiers
Parcel → ScrapedListings (many listings per parcel)
```

Old `Deal` ORM class now `Scenario`. (`DealModel` alias removed 2026-06-15.)

### Capital Stack

`CapitalModule` stores structured data in JSONB columns: `source` (CapitalSourceSchema), `carry` (CapitalCarrySchema), `exit_terms`. `extra="allow"` on schemas preserves engine-written keys not declared in schema.

---

## 8. Auth system

- **Session-based auth** with `bcrypt` password hashing
- **Email verification** (soft gate): yellow banner for unverified users, `POST /resend-verification`
- **Password reset**: `itsdangerous.URLSafeTimedSerializer` with password-hash-prefix binding (single-use), 30-min expiry
- **Rate limiting**: Redis-backed fixed-window counters (`app/api/rate_limit.py`), 5/15min per IP + 3/hour per email on `/forgot-password`
- **Email delivery**: async httpx to Resend API (no SDK), graceful no-op when `RESEND_API_KEY` empty

---

## Archive — Decommissioned Parcel Intelligence

> **🗄 ARCHIVED — does not reflect the live platform.** The parcel / county-GIS intelligence half was removed in 2026-06 (migrations 0072 building entity, 0113 parcel tables; code removed across DC-1…DC-5). Schema-level detail is in [DATA_MODEL.md → Archive](DATA_MODEL.md). **Kept live:** Crexi ingest, KNN comps, `Opportunity.apn` / `lat` / `lng`, and the manual jurisdiction field.

**Removed external data sources:** LoopNet (subscription cancelled), Portland Maps API, Oregon City assessor, Clackamas County, Gresham ArcGIS, Oregon Statewide Address Points (parcel seed universe), REALie.

**Removed subsystem — Data Ingestion & Parcel Intelligence:**
- Multi-source parcel **scrapers** — one module per county-GIS source (Portland Maps, ArcGIS, Oregon City, Clackamas, plus REALie / HelloData).
- **Parcel enrichment** — owner / assessed value / geometry / zoning from county GIS.
- **Parcel seeding** — bulk stub creation from Oregon Address Points (~430K parcels).
- **GIS cache** — local ArcGIS layer cache with quarterly refresh.
- The original premise that *"a parcel record lives in the system before a deal exists"* — properties now enter only as Crexi listings.

**Removed UI:** the parcel browser, the parcel detail drawer (ownership / assessment / geometry / attached listings), and the **Map** (Leaflet / zone painter).
