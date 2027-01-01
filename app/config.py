"""Application settings — reads from environment / .env file."""

from typing import Any
from uuid import UUID

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("inbound_email_org_id", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: Any) -> Any:
        """An empty value in a .env file means "not set", not "invalid".

        Every optional secret in .env.example is written ``KEY=`` and every
        one of them is typed ``str``, so an empty line parses to an empty
        string and nothing notices. This field is the only one that is not a
        string, and pydantic rejects "" for ``UUID | None`` -- so copying
        .env.example to .env, which is exactly what CI's "Prepare environment
        file" step does, made ``Settings()`` raise at import.

        The cost was not a red step. ``check_promotion_gates`` imports this
        module and runs FIRST in the light gate, so the failure skipped Ruff,
        the FLATS firewall, the unit tests and the FLATS tests underneath it.
        Every push from 2026-08-14 to 2026-09-03 ran zero tests and zero lint
        while reporting a red X that looked like the one before it. A gate
        that has been failing for three weeks is not a gate, and a syntax
        error rode through it into production on 2026-09-03.
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    # -------------------------------------------------------------------------
    # Database
    # -------------------------------------------------------------------------
    database_url: str = (
        "postgresql+asyncpg://vicinitideals:changeme@postgres:5432/vicinitideals"
    )
    postgres_password: str = "changeme"

    # -------------------------------------------------------------------------
    # Redis / Celery
    # -------------------------------------------------------------------------
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/1"
    celery_result_backend: str = "redis://redis:6379/2"

    # -------------------------------------------------------------------------
    # API security
    # -------------------------------------------------------------------------
    vicinitideals_api_key: str = "changeme-generate-with-openssl-rand-hex-32"
    # Opens only a plan's materials list, documents and feedback notes, for the
    # Factory agent (app.api.main._has_factory_key). Empty turns it off.
    factory_api_key: str = ""
    secret_key: str = "changeme-generate-with-openssl-rand-hex-32"
    # MCP server: user UUID injected server-side into every tool call so MCP
    # clients cannot spoof identity by sending a different X-User-ID header.
    mcp_user_id: str = ""

    # -------------------------------------------------------------------------
    # Transactional email (Resend — https://resend.com)
    # -------------------------------------------------------------------------
    # Leave resend_api_key empty to disable email sending entirely
    # (register/reset still work but no email goes out — useful for local dev).
    resend_api_key: str = ""
    email_from: str = "auth@viciniti.deals"
    email_from_name: str = "Viciniti Deals"
    # The only address the "OM read" email goes to (FOLLOWUPS 267); empty = none
    # sent. Set in the server's .env. Never the forwarder unless it is this address.
    om_notify_to: str = ""
    # Base URL used when building links inside email bodies (verify / reset).
    # Must match the public-facing domain (viciniti.deals in prod, localhost in dev).
    app_base_url: str = "https://viciniti.deals"
    # Comma-separated client networks (CIDR) refused at the door with a 403,
    # matched on the Cloudflare-reported client IP. Set in the VM .env when a
    # bot floods the site (2026-11-30: sign-up spam from 2.26.150.0/24).
    blocked_client_networks: str = ""
    # The one account that may edit the factory pages (Materials under each plan;
    # DECISIONS O-pages in Factory-Sim: "Steph's own account only, for now").
    # Every other signed-in account sees them read-only. Compared case-blind.
    factory_editor_email: str = "stephenjketch@gmail.com"
    # Token lifetimes
    email_verify_token_max_age_seconds: int = 60 * 60 * 24  # 24 hours
    password_reset_token_max_age_seconds: int = 60 * 30      # 30 minutes
    invite_token_max_age_seconds: int = 60 * 60 * 24 * 7    # 7 days

    # -------------------------------------------------------------------------
    # Billing (Stripe)
    # -------------------------------------------------------------------------
    # Set stripe_secret_key to enable the Settings > Billing Stripe flow.
    # Use test keys first (sk_test_...) to validate with Stripe test cards.
    stripe_secret_key: str = ""
    stripe_publishable_key: str = ""
    stripe_price_pro_monthly: str = ""
    stripe_price_pro_annual: str = ""
    stripe_trial_days: int = 30

    # -------------------------------------------------------------------------
    # Error monitoring (BugSink — Sentry-SDK compatible)
    # -------------------------------------------------------------------------
    sentry_dsn: str | None = None
    environment: str = "production"

    # -------------------------------------------------------------------------
    # Scraper (Stage 1C)
    # -------------------------------------------------------------------------
    lxc134_scrapling_url: str = "http://192.168.1.134:8191"
    scrape_interval_hours: int = 6

    # ProxyOn residential proxies (proxyon.io) — used for Crexi/LoopNet scraping
    proxyon_residential_host: str = "residential.proxyon.io"
    proxyon_residential_port: int = 1111
    proxyon_residential_username: str = ""
    proxyon_residential_password: str = ""
    proxyon_api_key: str = ""

    # ProxyOn datacenter proxies — round-robin pool for GIS enrichment + cache downloads
    # Comma-separated list of http://user:pass@host:port URLs (plain str to avoid JSON decode)
    proxyon_datacenter_proxies: str = ""

    # Crexi authenticated account (dummy account for Portland pagination bypass)
    crexi_username: str = ""
    crexi_password: str = ""

    # Crexi fetch path. Default OFF: scrape Crexi's API directly from the app host.
    # The legacy residential proxy (ProxyOn) is gone/expired and returns CONNECT 403,
    # which silently failed every nightly run. Direct fetch from VM 114 works for our
    # low volume (Portland+Gresham, ~100 listings, once daily). Flip to True only if a
    # working residential proxy is reconfigured AND Crexi starts blocking the host IP.
    crexi_use_proxy: bool = False

    # Crexi listing lifecycle — auto-archive de-listed listings.
    # A Crexi opportunity not re-seen in `stale_days` (or whose source status
    # says sold/off-market) is archived (data kept, hidden from active views).
    # Guard: only runs when the scraper itself was seen within `health_days`,
    # so a stalled scraper can't wrongly archive the whole live inventory.
    crexi_archive_stale_days: int = 21
    crexi_archive_scraper_health_days: int = 3

    # Test-deal janitor — daily purge of accumulated E2E / regression test deals
    # (anything the Hide-Test filter hides). Age guard: only sweep deals older
    # than this many hours, so an in-flight test run's fresh deal is never deleted
    # mid-run. See app/services/test_cleanup.py + app/tasks/maintenance.py.
    test_deal_purge_min_age_hours: int = 6

    # -------------------------------------------------------------------------
    # Realie.ai property data enrichment (https://realie.ai)
    # Free tier: 25 calls/month. Hard lock enforced in RealieEnricher.
    # -------------------------------------------------------------------------
    realie_api_key: str = ""

    # -------------------------------------------------------------------------
    # Market polygons — target-market clipping for the Crexi scraper.
    # JSON of active polygons; listings outside them are dropped on ingest.
    # -------------------------------------------------------------------------
    # rapidapi_key is retained: still surfaced by the ingest-status UI.
    rapidapi_key: str = ""
    market_polygons_path: str = "app/data/market_polygons.json"

    # -------------------------------------------------------------------------
    # Pro forma import — local LLM via Ollama
    # -------------------------------------------------------------------------
    # Base URL for the Ollama API (OpenAI-compatible). Defaults to the ollama
    # Docker service on VM 114. Override in .env if running Ollama separately.
    ollama_base_url: str = "http://ollama:11434/v1"
    # Model used for pro forma parsing. qwen2.5:7b or llama3.1:8b both work.
    ollama_model: str = "qwen2.5:7b"

    # -------------------------------------------------------------------------
    # Email ingest webhook
    # -------------------------------------------------------------------------
    # Shared secret sent by the Cloudflare Email Worker in X-Email-Ingest-Secret header.
    # Generate with: openssl rand -hex 32
    # Resend inbound webhook signing secret (from Resend dashboard, Svix format: whsec_...)
    resend_webhook_secret: str = ""
    # Explicit org to assign inbound emails to. Set in .env for multi-org deployments.
    # If unset, the webhook falls back to the single org in the DB and fails hard if
    # multiple orgs exist (prevents silent cross-tenant assignment).
    inbound_email_org_id: UUID | None = None
    # OM reader (FOLLOWUPS 258): Claude reads a forwarded OM PDF and cites the
    # page each number came from. Unset key -> the old email-text-only path.
    anthropic_api_key: str = ""
    om_reader_model: str = "claude-opus-5-5"
    om_reader_effort: str = "medium"
    # PDF sandbox (app/services/pdf_sandbox.py): every outside PDF (OM email,
    # upload, county statement) is read in a child process with a memory cap
    # (Linux address space) and a time limit; a file past either fails alone,
    # with a note. Measured 2026-12-23 on the 114 real OMs of
    # om-test-batch-2026-12 (largest 18 MB, longest 51 pages): PDFium reads
    # (page text + boxes, count, draw a page, first pages, all text) peaked at
    # 80 MB and 2 s; pdfplumber on 20 pages at 108 MB and 4.3 s; MarkItDown
    # (whole document) at 840 MB and 29 s on the 51-page OM. The caps are
    # 10x the memory and 60x the time for PDFium, and about 5x / 10x for
    # MarkItDown; the address-space cap counts more than memory in use.
    pdf_read_memory_mb: int = 1024
    pdf_read_timeout_seconds: float = 120.0
    pdf_markdown_memory_mb: int = 4096
    pdf_markdown_timeout_seconds: float = 300.0
    # Largest reply a child may send back (a page PNG measured 4.7 MB).
    pdf_read_max_output_mb: int = 64
    # Operator allowed to view/download the email-ingest AI debug log.
    # Unset (default) disables the debug-log routes entirely.
    email_ingest_debug_email: str = ""

    # -------------------------------------------------------------------------
    # Financial model defaults
    # -------------------------------------------------------------------------
    # Risk-free rate (10Y Treasury) used in the Spread Stack export KPIs.
    # Applied when scenario.risk_free_rate_pct is NULL. Override per-deal
    # in scenario settings when the rate environment shifts significantly.
    default_risk_free_rate_pct: float = 4.25

    # -------------------------------------------------------------------------
    # Multi-tenant access control
    # -------------------------------------------------------------------------
    # When True, list endpoints (deals, opportunities, etc.) are scoped to the
    # signed-in user's organization. Set to False only for single-tenant
    # deployments or debugging cross-org visibility issues.
    org_isolation_enabled: bool = True

    # -------------------------------------------------------------------------
    # Document room (per-project file storage)
    # -------------------------------------------------------------------------
    # Master flag for the document-room module (nav entry + routes). Off-switch
    # for a clean rollback without code changes.
    documents_module_enabled: bool = True
    # Filesystem root for uploaded document bytes. Lives under the existing
    # ./data:/app/data Docker volume. Metadata stays in Postgres.
    document_storage_path: str = "/app/data/doc_room"
    # Per-file upload ceiling (bytes). 50 MB covers leases / rent rolls / plans.
    document_max_size_bytes: int = 50 * 1024 * 1024
    # Comma-separated allowed file extensions (lowercase, dot-prefixed).
    document_allowed_extensions: str = ".pdf,.doc,.docx,.xls,.xlsx,.jpg,.jpeg,.png,.txt"
    # Gotenberg service for Office→PDF preview conversion (Phase 1b).
    gotenberg_url: str = "http://gotenberg:3000"
    # External share-link lifetime (Phase 3). 30 days default.
    doc_share_token_max_age_seconds: int = 60 * 60 * 24 * 30

    @property
    def document_allowed_extensions_set(self) -> set[str]:
        """Parse document_allowed_extensions into a lowercase set of extensions."""
        return {
            e.strip().lower()
            for e in self.document_allowed_extensions.split(",")
            if e.strip()
        }

    # -------------------------------------------------------------------------
    # Alembic / migrations
    # -------------------------------------------------------------------------
    # Sync DSN used only by Alembic CLI (asyncpg cannot be used synchronously)
    @property
    def sync_database_url(self) -> str:
        return self.database_url.replace(
            "postgresql+asyncpg://", "postgresql+psycopg2://"
        )


settings = Settings()
