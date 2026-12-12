# 262. ci_local on LXC 138 needs a lock

[Claude] [scan: NO]

LXC 138 (12 GB, no swap) runs every session's `scripts/ci_local.py`, and nothing stops two runs at once. Two runs
OOM-crash the workers (12-11, rel18: 16 false "failures"); on 12-12 a second run of the SAME commit shared its
worktree /root/ci/wt/<sha> and its cleanup deleted the tree under the first run. Today the sessions (FLATS
coordinator, finance, Duet) ask each other by message before taking 138.

Build: ci_local takes an exclusive lock on 138 for the whole remote run (e.g. `flock -n /root/ci/runner.lock`, or
wait with a visible "waiting for <sha> started <time> by <session>" line), and a per-run unique worktree dir (not
just <sha>) so cleanup can never remove another run's tree. Test: two concurrent invocations against a fake runner
-- the second waits or refuses; neither deletes the other's dir.
