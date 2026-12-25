#!/usr/bin/env bash
# Lend this machine to Factory-Sim between FLATS scans (docs/ops/factory-helpers.md).
# Run ON the machine, as root, with q.py and runner.py beside it. Safe to run again.
#   setup.sh NAME CORES MEM_GB YIELDS QUEUE     YIELDS true|false; QUEUE "local" or factory@host
#   setup.sh remove                             stop and take everything away (jobs kept)
set -euo pipefail
R=/srv/factory
if [ "$1" = remove ]; then
  systemctl disable -q --now factory-runner || true
  rm -f /etc/systemd/system/factory-runner.service; systemctl daemon-reload
  echo "removed; $R is left in place"; exit 0
fi
NAME=$1 CORES=$2 MEM=$3 YIELDS=$4 QUEUE=$5
HERE=$(cd "$(dirname "$0")" && pwd)
id factory >/dev/null 2>&1 || useradd --system --create-home --home-dir $R/home --shell /bin/bash factory
mkdir -p $R/{bin,etc,jobs,commits,work,venvs} $R/home/.ssh
install -m 755 /root/.local/bin/uv $R/bin/uv
install -m 644 "$HERE/q.py" "$HERE/runner.py" $R/bin/
[ "$QUEUE" = local ] && Q=null || Q="\"$QUEUE\""
echo "{\"name\": \"$NAME\", \"cores\": $CORES, \"mem_gb\": $MEM, \"yields\": $YIELDS, \"queue\": $Q}" > $R/etc/machine.json
[ -s $R/home/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -C "factory@$NAME" -f $R/home/.ssh/id_ed25519
touch $R/home/.ssh/authorized_keys
chown -R factory:factory $R/home $R/jobs $R/commits $R/work $R/venvs; chown factory:factory $R
chmod 700 $R/home/.ssh $R; chmod 600 $R/home/.ssh/authorized_keys
runuser -u factory -- env HOME=$R/home $R/bin/uv python install -q 3.13.11
ln -sfn "$(runuser -u factory -- env HOME=$R/home $R/bin/uv python find --managed-python 3.13.11)" $R/bin/python
cat > /etc/systemd/system/factory-runner.service <<EOF
[Unit]
Description=Factory-Sim jobs between FLATS scans (FOLLOWUPS 529)
After=network-online.target
[Service]
User=factory
Environment=FACTORY_ROOT=$R HOME=$R/home
ExecStart=$R/bin/python -u $R/bin/runner.py
Restart=always
RestartSec=20
Delegate=yes
CPUSchedulingPolicy=idle
IOSchedulingClass=idle
CPUWeight=1
MemoryMax=$((MEM + 1))G
MemorySwapMax=0
OOMPolicy=continue
OOMScoreAdjust=900
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$R
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload; systemctl enable -q factory-runner; systemctl restart factory-runner
$R/bin/python --version; cat $R/etc/machine.json; cat $R/home/.ssh/id_ed25519.pub
