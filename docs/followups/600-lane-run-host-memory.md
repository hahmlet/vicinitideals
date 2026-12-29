# 600. The scan server's lane starter does not check the host's memory

**Tags:** [Claude] [scan: NO]

2026-12-28 20:39 UTC the Proxmox host ran out of memory with many lanes on 137 at once; the production server shares that host. /root/lane_run.sh checks 137 only.

**Do:** refuse or wait when the host's own free memory is low (the check on the speed-memory branch, 574, can be reused).
