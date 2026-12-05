#!/usr/bin/env bash
# A machine of the FLATS compute pool (FOLLOWUPS 65, docs/ops/compute-pool.md).
# Run ON the machine, as root. Each step is safe to run again.
#
#   node.sh prepare            never sleep (lid shut too), rsync/curl, uv + Python as on 137
#   node.sh venv               the venv at 137's path from 137's exact package list
#                              (needs `sync.py --base` from 137 first)
#   node.sh join HEAD CPUS     join the pool at HEAD as a service that comes back after a reboot
#   node.sh head CPUS          start the pool's head here instead (137 for now; the micro PC later)
#   node.sh mode low|spike|N   how many CPUs this machine lends: the low setting, the spike, or N
#   node.sh leave              stop lending (the run hands this machine's chunks to the others)
#   node.sh status
set -euo pipefail

UV_VERSION=0.11.32          # 137's uv
PYTHON_VERSION=3.14.6       # 137's Python (the same build: uv picks it for this uv version)
CHECKOUT=/root/code/vicinitideals
VENV=$CHECKOUT/.venv
ENV_FILE=/etc/flats-pool.env
UNIT=/etc/systemd/system/flats-pool.service
UV=/root/.local/bin/uv

prepare() {
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rsync curl ca-certificates >/dev/null
  mkdir -p /etc/systemd/logind.conf.d
  cat > /etc/systemd/logind.conf.d/flats-pool.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
HandleSuspendKey=ignore
IdleAction=ignore
EOF
  systemctl mask -q sleep.target suspend.target hibernate.target hybrid-sleep.target
  systemctl restart systemd-logind || true
  if ! [ -x "$UV" ] || ! "$UV" --version | grep -q "$UV_VERSION"; then
    curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | env UV_INSTALL_DIR=/root/.local/bin INSTALLER_NO_MODIFY_PATH=1 sh
  fi
  "$UV" python install "$PYTHON_VERSION"
  echo "prepared: $(hostname) $(. /etc/os-release; echo "$PRETTY_NAME") glibc $(ldd --version | head -1 | awk '{print $NF}')"
}

venv() {
  [ -f "$CHECKOUT/.pool-requirements.txt" ] || { echo "run sync.py --base from 137 first"; exit 1; }
  [ -x "$VENV/bin/python" ] || "$UV" venv -q --python "$PYTHON_VERSION" "$VENV"
  # exactly 137's packages (sync removes anything else), then the pool's own,
  # which the answer cache leaves out of its key (batch.POOL_ONLY_PACKAGES)
  (cd "$CHECKOUT" && "$UV" pip sync -q --python "$VENV/bin/python" .pool-requirements.txt)
  "$UV" pip install -q --python "$VENV/bin/python" "ray==2.60.1" msgpack filelock
  "$VENV/bin/python" -c "import sys, ray; print('venv:', sys.version.split()[0], 'ray', ray.__version__)"
}

write_unit() {
  local role=$1
  # Ray's object store would plan on 30% of memory; our chunks and answers are small,
  # so 1 GB, and the rest is the scan's (FOLLOWUPS 65, 2026-12-02).
  cat > "$UNIT" <<EOF
[Unit]
Description=FLATS compute pool ($role)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=$ENV_FILE
Environment=RAY_AUTH_MODE=token
ExecStart=/bin/sh -c 'exec $VENV/bin/ray start --block --disable-usage-stats --object-store-memory=1000000000 \$RAY_ARGS --num-cpus=\$CPUS'
ExecStop=$VENV/bin/ray stop
Restart=always
RestartSec=20
Nice=10

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable -q flats-pool
  systemctl restart flats-pool
}

join() {
  local head=${1:?head address} cpus=${2:?cpus}
  [ -s /root/.ray/auth_token ] || { echo "no Ray token: run sync.py --base from 137"; exit 1; }
  cat > "$ENV_FILE" <<EOF
RAY_ARGS=--address=$head:6379
CPUS=$cpus
CPUS_LOW=${CPUS_LOW:-$cpus}
CPUS_SPIKE=${CPUS_SPIKE:-$cpus}
EOF
  write_unit worker
  echo "joined $head with $cpus CPUs"
}

start_head() {
  local cpus=${1:?cpus}
  [ -s /root/.ray/auth_token ] || "$VENV/bin/ray" get-auth-token --generate >/dev/null
  cat > "$ENV_FILE" <<EOF
RAY_ARGS=--head --port=6379 --dashboard-host=0.0.0.0 --dashboard-port=8265
CPUS=$cpus
CPUS_LOW=$cpus
CPUS_SPIKE=$cpus
EOF
  write_unit head
  echo "head started with $cpus CPUs"
}

mode() {
  local want=${1:?low, spike or a number}
  # read, not sourced: the head's RAY_ARGS holds spaces, which systemd takes and a shell does not
  case $want in
    low) n=$(sed -n 's/^CPUS_LOW=//p' "$ENV_FILE") ;;
    spike) n=$(sed -n 's/^CPUS_SPIKE=//p' "$ENV_FILE") ;;
    *[!0-9]*) echo "low, spike or a number"; exit 1 ;;
    *) n=$want ;;
  esac
  sed -i "s/^CPUS=.*/CPUS=$n/" "$ENV_FILE"
  systemctl restart flats-pool
  echo "lending $n CPUs (a chunk in flight here goes back to the queue and runs elsewhere)"
}

case ${1:-} in
  prepare) prepare ;;
  venv) venv ;;
  join) shift; join "$@" ;;
  head) shift; start_head "$@" ;;
  mode) shift; mode "$@" ;;
  leave) systemctl stop flats-pool; echo "stopped lending" ;;
  status) systemctl --no-pager status flats-pool | head -5; grep -E '^CPUS' "$ENV_FILE" 2>/dev/null || true ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac
