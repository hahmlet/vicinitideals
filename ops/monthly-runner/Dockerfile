# Monthly API-credit runner (FOLLOWUPS 231): a sealed box on VM 104 for the 8th-of-month jobs.
#
# The image holds tools only: Python 3.12, uv, git, the claude CLI and the system libraries
# Playwright's headless Chromium needs. The repo, its virtualenv, the browser, the held
# books, the ledger and the API key live in the named volume (/data), never in the image.
FROM python:3.12-slim-bookworm

ARG PLAYWRIGHT_VERSION=1.58.0
ARG RUNNER_UID=10001

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /usr/local/bin/

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl tini \
 && UV_TOOL_DIR=/tmp/uvtools UV_CACHE_DIR=/tmp/uvcache \
    uvx --from "playwright==${PLAYWRIGHT_VERSION}" playwright install-deps chromium \
 && rm -rf /tmp/uvtools /tmp/uvcache /var/lib/apt/lists/*

# The claude CLI (native build), copied to a fixed path so a worker's swapped HOME still finds it.
RUN HOME=/tmp/claude-install bash -c 'curl -fsSL https://claude.ai/install.sh | bash' \
 && install -m 0755 "$(readlink -f /tmp/claude-install/.local/bin/claude)" /usr/local/bin/claude \
 && rm -rf /tmp/claude-install \
 && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
 && claude --version

RUN useradd --uid "${RUNNER_UID}" --create-home --shell /bin/bash runner \
 && mkdir -p /data && chown runner:runner /data

COPY --chmod=0755 entrypoint.sh /usr/local/bin/runner-entrypoint

ENV UV_CACHE_DIR=/data/uv-cache \
    UV_LINK_MODE=hardlink \
    PLAYWRIGHT_BROWSERS_PATH=/data/ms-playwright \
    CREDIT_KEY_FILE=/data/secrets/credit-key \
    MONTHLY_RUNS_DIR=/data/runs \
    DISABLE_AUTOUPDATER=1 \
    PYTHONUNBUFFERED=1

USER runner
WORKDIR /data
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/runner-entrypoint"]
CMD ["--dry-run"]
