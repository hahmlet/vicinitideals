#!/usr/bin/env bash
# Inside the runner (FOLLOWUPS 231): refuse to start unsealed, bring the repo up to date,
# then hand every argument to scripts/monthly_credit.py.
#   runner-entrypoint --dry-run | --ping | (no args: the real run) | shell
set -euo pipefail

REPO=/data/repo
REPO_URL="${REPO_URL:?REPO_URL is not set}"
REPO_REF="${REPO_REF:-origin/main}"

say() { printf '[runner %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

# 1. The seal. The host's firewall must stop this box reaching the LAN and the host itself.
#    Probe the default gateway (the host) and, when given, one LAN address; any answer = refuse.
gateway=$(awk '$2=="00000000"{printf "%d.%d.%d.%d\n","0x"substr($3,7,2),"0x"substr($3,5,2),"0x"substr($3,3,2),"0x"substr($3,1,2);exit}' /proc/net/route)
for target in "${gateway}:22" ${MONTHLY_SEAL_PROBE:-}; do
  host=${target%:*}; port=${target##*:}
  if timeout 4 bash -c "exec 3<>/dev/tcp/${host}/${port}" 2>/dev/null; then
    say "SEAL BROKEN: ${host}:${port} answered. Start the runner with host/run-monthly.sh."
    exit 9
  fi
done
say "seal ok: gateway and LAN probes refused"
[ -S /var/run/docker.sock ] && { say "SEAL BROKEN: docker socket mounted"; exit 9; }

if [ "${1:-}" = "shell" ]; then shift; exec bash "$@"; fi

# 2. The key: present and readable by this user only.
if [ ! -f "$CREDIT_KEY_FILE" ]; then say "no key at $CREDIT_KEY_FILE"; exit 3; fi
chmod 600 "$CREDIT_KEY_FILE"; chmod 700 "$(dirname "$CREDIT_KEY_FILE")"

# 3. The repo: cloned over https, push switched off, detached at the ref to run.
if [ ! -d "$REPO/.git" ]; then
  say "cloning $REPO_URL"
  git clone --quiet "$REPO_URL" "$REPO"
fi
cd "$REPO"
git remote set-url origin "$REPO_URL"
git remote set-url --push origin "no-push://the-runner-never-pushes"
git config user.name "monthly-runner (VM 104)"
git config user.email "monthly-runner@localhost"
git config core.hooksPath /dev/null
git fetch --quiet --prune origin
git checkout --quiet --force --detach "$REPO_REF"
say "repo at $(git rev-parse --short HEAD) ($REPO_REF)"

# 4. Its environment and the browser the building-code watch reads the state list with.
uv sync --all-extras --frozen --quiet
uv run --quiet playwright install --only-shell chromium >/dev/null
[ -d data/flats/books/building-codes ] || say "WARNING: held building-code books missing (sync them from the PC)"

exec uv run --quiet python scripts/monthly_credit.py "$@"
