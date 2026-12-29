#!/bin/bash
# One call from the PC: disk, checksums, ONE load with every check inside it, vacuum.
# It never promotes. It stops at the first thing that is not right (exit 1); if the load
# itself stopped, nothing of it is left in the database.
#
#   HOST=<ssh name of the app server> TAG=rel39 OLD=172 COLOURS=green=15177,yellow=29541,red=543097 \
#     bash scripts/flats_release_load.sh <folder with the release's files> > rel39.chain.log 2>&1
#
# The folder holds, as packed: $TAG.fingerprint.txt (md5 on line 1, then one move a line), $TAG.hold.txt,
# $TAG.bundle.md5 and $TAG-green-ok.txt. OLD is the run in use; COLOURS are the totals of the go file.
# The run number is written to <folder>/$TAG.ship/run_id.txt, the report, the drift and the moves beside it.
# DRY=1 makes every check and keeps nothing. PRINT=1 prints the server commands and touches nothing.
# ROOM is the GB of disk that must be free (8); SNAPSHOT the county copy in use (4).
#
# The connection dropped? The load goes on without it. Look before starting again: flats_promote.py status.
# To cancel a load: docker kill flats-load-once (on the server); it is undone within seconds.
set -uo pipefail
: "${HOST:?}" "${TAG:?}" "${OLD:?}" "${COLOURS:?}"
W=$(cd "${1:?the folder with the release files}" && pwd) || exit 2
[[ $OLD =~ ^[0-9]+$ && $TAG =~ ^[A-Za-z0-9_-]+$ && $COLOURS =~ ^[a-z]+=[0-9]+(,[a-z]+=[0-9]+){2}$ ]] || { echo "OLD, TAG or COLOURS is not as shown"; exit 2; }
APP=${APP:-/root/stacks/vicinitideals}; SNAPSHOT=${SNAPSHOT:-4}; ROOM=${ROOM:-8}
FP=$W/$TAG.fingerprint.txt; HOLD=$W/$TAG.hold.txt; SUMS=$W/$TAG.bundle.md5; L=$W/$TAG.ship
say() { echo "$(date -u +%T) $*"; }
stop() { say "STOP $*"; exit 1; }
H() { if [ -n "${PRINT:-}" ]; then echo "server> $1" >&2; else ssh -n -o BatchMode=yes -o ServerAliveInterval=30 "$HOST" "cd $APP && $1"; fi; }
for f in "$FP" "$HOLD" "$SUMS" "$W/$TAG-green-ok.txt"; do [ -s "$f" ] || stop "$f is missing or empty"; done
mkdir -p "$L"; [ -n "${PRINT:-}" ] || rm -f "$L/run_id.txt"

free=$(H "df -BG --output=avail / | tail -1 | tr -dc 0-9")
sums() { tr -d '\r' | awk 'NF { n = $NF; sub(/.*[\/*]/, "", n); print $1, n }' | sort; }  # md5 and file name, however it was spaced
have=$(H "md5sum data/flats/bridge/$TAG/*" | sums)
want=$(sums < "$SUMS")
if [ -z "${PRINT:-}" ]; then
  say "disk free $free GB"; [ "${free:-0}" -ge "$ROOM" ] || stop "under $ROOM GB free"
  [ -n "$have" ] && [ "$have" = "$want" ] || stop "checksums differ:"$'\n'"$have"$'\n'"$want"
  say "checksums match"
fi

E=data/flats/bridge/$TAG.expect; R=data/flats/reports/$TAG
H "mkdir -p $E" || stop "cannot make $E"
for f in fingerprint hold; do
  [ -n "${PRINT:-}" ] && continue
  tr -d '\r' < "$W/$TAG.$f.txt" | ssh -o BatchMode=yes "$HOST" "cat > $APP/$E/$f.txt" || stop "cannot copy $f.txt"
done
MD5=$(head -1 "$FP" | tr -dc 0-9a-f)
MOVES=$(tail -n +2 "$FP" | grep -c '[^[:space:]]')
HOLDS=$(tr -d '\r \t-' < "$HOLD" | grep . | sort -u | wc -l | tr -d ' ')

say "load"
H "docker compose run --rm --name flats-load-once -T api python scripts/flats_load_once.py --bundle /app/data/flats/bridge/$TAG --snapshot $SNAPSHOT --from-run $OLD --expect-moves $MOVES --expect-fingerprint $MD5 --expect-colours $COLOURS --hold-list /app/$E/hold.txt --expect-holds $HOLDS --moves-list /app/$E/fingerprint.txt --reports /app/$R${DRY:+ --dry-run} > /root/${TAG}_load.log 2>&1"
rc=$?
[ -n "${PRINT:-}" ] && { say "PRINT ended"; exit 0; }
H "cat /root/${TAG}_load.log" > "$L/load.log" || stop "cannot read the load's log; it may still be running. Look at flats_promote.py status before starting again"
for f in report.json drift.md moves.csv; do H "cat $R/$f 2>/dev/null" > "$L/$f"; done
if [ $rc -ne 0 ]; then sed -n '/NOTHING LOADED/,$p' "$L/load.log"; stop "the load did not pass (exit $rc); read $L/load.log. No reason in it? Look at flats_promote.py status before starting again"; fi
tail -1 "$L/load.log"
[ -n "${DRY:-}" ] && { say "DRY RUN passed; nothing was kept"; exit 0; }
NEW=$(grep -oE '"run_id": [0-9]+' "$L/load.log" | tail -1 | tr -dc 0-9)
grep -q '"committed": true' "$L/load.log" && [ -n "$NEW" ] || stop "the load does not say it was saved; read $L/load.log"
echo "$NEW" > "$L/run_id.txt"
H "docker compose exec -T postgres psql -U re_modeling -d re_modeling -c 'VACUUM (ANALYZE) flats.lot_results'; df -h / | tail -1" || stop "vacuum (run $NEW is loaded and passed; do the vacuum by hand)"
say "ALL PASSED: run $NEW may be promoted"
