# Lending the pool's helpers to Factory-Sim (FOLLOWUPS 529)

Steph 2026-12-25: Factory gets the idle time of the spare machines, with its own queue. FLATS and
Factory never share a queue, and each always has machines the other cannot take.

| Machine | Both busy | Otherwise |
|---|---|---|
| 137, 138 | FLATS only | FLATS only |
| Steph's PC | Factory only (60% of threads while in use, all when idle) | Factory only |
| laptop, predator | FLATS first | Factory may use them |
| treehouse | Factory only since 2026-12-25 17:24: FLATS took it off its list | Factory only |

## How it works
- Code: `scripts/pool/lend/`. `q.py` is the queue (kept on treehouse), `runner.py` runs on each
  helper, `setup.sh` sets one up, `submit.py` sends jobs from the PC (`python submit.py -h`).
- A job is one commit, a command, cores, memory and a priority: urgent, normal, background (moves up
  after a day). The first in order goes first; nothing overtakes it.
- It runs in a fresh copy of that commit, proven to be the commit by its own git number, with
  Python 3.13.11 and the packages of its uv.lock. What it writes to `$FACTORY_OUT` comes back with its
  log, CPU-hours and peak memory.
- **Keeping off FLATS:** every 5 s the runner looks for a scan slot or a big root process. If there is
  one, or the pool service is not running so it cannot tell, all Factory work is killed and nothing
  starts until 60 s after FLATS has gone. A stopped job goes back to the queue with the reason on
  that attempt. A failed job is never run again by itself.
- Limits: the unprivileged user `factory`, `/srv/factory` only, lowest CPU and disk priority, a hard
  memory cap (10 GB on the laptops, 11 GB on treehouse), first to be killed if memory runs out.
- Factory's files hold Steph's prices: Steph's home machines only, readable by `factory` only, no history.

## Running it
- Set up or update one: copy `scripts/pool/lend/` to it, then as root
  `setup.sh NAME CORES MEM_GB true QUEUE` (QUEUE is `local` on treehouse, `factory@<treehouse>`
  elsewhere, whose key goes into treehouse's `/srv/factory/home/.ssh/authorized_keys`).
- `tools.sh` (as root, after setup.sh) adds Chrome, FreeCAD 1.1.4, Node 24 and a free font with the widths
  of the PC's Segoe UI, for Factory's browser and FreeCAD tests. When the PC moves to a new version, change
  it there and run it again; Chrome itself moves with `apt-get install google-chrome-stable`.
- Browser tests: send them to treehouse. Its graphics chip draws them (149 of 149 passed at Factory 59372c55); the
  laptops draw in software (WSL), which is slower and draws the roof's edge line 0.94 whole where the test asks 0.95.
- Start and stop times, for matching against a failed lot: `journalctl -u factory-runner` on the machine.
- Pause one: `touch /srv/factory/etc/pause`. Take it away: `setup.sh remove`.
- `yields` in `/srv/factory/etc/machine.json`: `true` keeps off FLATS. Only treehouse is `false`;
  a change needs a restart of `factory-runner`, which stops and requeues what runs there.
