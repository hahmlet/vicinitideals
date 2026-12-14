#!/usr/bin/env bash
# Host side of the monthly runner (FOLLOWUPS 231), on VM 104. The only way to start it:
# it puts the egress firewall in place, then `docker compose run`s the container once.
#   run-monthly.sh                 the real run (the systemd timer fires this on the 8th)
#   run-monthly.sh --dry-run       spend $0, exercise every step
#   run-monthly.sh --ping          one tiny paid call
#   run-monthly.sh shell           a shell inside the sealed box
# REPO_REF=origin/<branch> run-monthly.sh ...  runs a branch instead of main.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."

BRIDGE=br-monthly
CHAIN=MONTHLY-EGRESS
# compose creates the bridge (named br-monthly); the rules below match it by name.

# Egress: internet yes; the LAN, the host and other containers no -- except DNS to the
# host's own resolvers (read from resolv.conf, never written into code).
iptables -N $CHAIN 2>/dev/null || iptables -F $CHAIN
for ns in $(awk '/^nameserver/{print $2}' /etc/resolv.conf | grep -E '^[0-9.]+$'); do
  iptables -A $CHAIN -d "$ns" -p udp --dport 53 -j RETURN
  iptables -A $CHAIN -d "$ns" -p tcp --dport 53 -j RETURN
done
for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10 224.0.0.0/4; do
  iptables -A $CHAIN -d "$net" -j DROP
done
iptables -A $CHAIN -j RETURN
iptables -C DOCKER-USER -i $BRIDGE -j $CHAIN 2>/dev/null || iptables -I DOCKER-USER 1 -i $BRIDGE -j $CHAIN
# The host itself (sshd, published ports reached by host IP) is INPUT, not FORWARD.
iptables -C INPUT -i $BRIDGE -j DROP 2>/dev/null || iptables -I INPUT 1 -i $BRIDGE -j DROP

# One LAN address for the entrypoint's seal probe: this host's own LAN address, port 22.
lan=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1); exit}}')
export MONTHLY_SEAL_PROBE="${lan}:22"

exec docker compose run --rm --no-TTY runner "$@"
