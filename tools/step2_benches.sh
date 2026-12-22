#!/bin/bash
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
# Point 4, step 2: the phase 1, 2 and 3 benches on the bundled core (0.6.3 since
# 2026-12-19; the figures of 2026-11-21 are 0.5.3's), in the order
# and with the arguments the 0.4.0 figures were taken with, so the tables compare.
#
#   tools/step2_benches.sh              the whole run
#   tools/step2_benches.sh --dry-run    every check that needs no Live; nothing run
#   tools/step2_benches.sh --list       the runs it would make, in order
#   FROM=phase3-tree tools/step2_benches.sh    carry on from one run (its name below)
#
# Each run writes its own JSON to bench/out/, as it already did for 0.4.0; this
# only drives them in order, times each one, and stops at the first failure so
# that nothing later is measured on a set a failed run left behind.
#
# Nothing to do while it runs, but it is long and it uses Live: do not touch
# Live, do not open another client, and leave the machine on mains power, as the
# 0.4.0 figures were taken (docs/phase3.md). A run that builds the load set
# leaves 64 tracks in the set; the run after it deletes them.
#
# Before: Live runs with LiveOSCQuery selected as a Control Surface, on the base
# set the 0.4.0 figures used (docs/phase3.md: Live's default set with an
# instrument rack, a drum kit, five audio effects and a clip). The script checks
# that the device answers, not which set is open: that part is for the person at the Mac to confirm.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
PY=${PY:-$REPO/.venv/bin/python}
HOST=${HOST:-127.0.0.1}
PORT=${PORT:-7120}
OUT=${OUT:-$REPO/bench/out}
FROM=${FROM:-}
MODE=${1:-}

# name | command | what it needs | minutes, a rough estimate; each run is timed
RUNS=(
  "phase1|bench/phase1.py|the base set|3"
  "phase2-structure|bench/phase2.py structure|the base set|3"
  "phase2-properties|bench/phase2.py properties --wait 2.0|the base set|25"
  "phase3-echo|bench/phase3.py echo|the base set|3"
  "phase3-functions|bench/phase3.py functions|the base set|2"
  "phase3-connections|bench/phase3.py connections|the base set|3"
  "phase3-polling|bench/phase3.py polling|the base set|3"
  "phase3-listeners|bench/phase3.py listeners|the base set|5"
  "phase3-network|bench/phase3.py network --simulate|the base set|3"
  "phase3-tree-base|bench/phase3.py tree --label base|the base set|3"
  "phase2-load|bench/phase2.py load|builds 64 tracks of 8 devices, keeps them|20"
  "phase3-tree-load|bench/phase3.py tree --label load|the load set|5"
  "phase3-build-reader|bench/phase3.py build --reader|rebuilds the load set|20"
  "phase3-delete|bench/phase3.py delete|deletes the load set|10"
  "phase3-memory|bench/phase3.py memory --ops reload,listen,read,build|three cycles, builds and deletes|45"
)

say() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
field() { "$PY" -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1" 2>/dev/null || echo 0; }

# the set Live has open, read from the device: a figure has to say which set it was taken on
set_file() { curl -s -m 30 "http://$HOST:$PORT/live/file_path?VALUE" 2>/dev/null \
  | "$PY" -c 'import json,sys
try: print(json.load(sys.stdin)["VALUE"][0])
except Exception: print("")' 2>/dev/null; }
set_name() { curl -s -m 30 "http://$HOST:$PORT/live/name?VALUE" 2>/dev/null \
  | "$PY" -c 'import json,sys
try: print(json.load(sys.stdin)["VALUE"][0])
except Exception: print("")' 2>/dev/null; }

# The base set the 0.4.0 figures were taken on had about 27,000 leaves
# (docs/phase3.md). A run on another set gives figures that do not compare, so
# the script stops when what is published is nowhere near it; FORCE=1 overrides.
BASE_LEAVES_AT_LEAST=${BASE_LEAVES_AT_LEAST:-10000}

total=0
for row in "${RUNS[@]}"; do
  IFS='|' read -r name cmd needs mins <<<"$row"
  total=$((total + mins))
done

if [ "$MODE" = "--list" ]; then
  printf '%-22s %-52s %s\n' "name" "command" "needs / minutes (estimate)"
  for row in "${RUNS[@]}"; do
    IFS='|' read -r name cmd needs mins <<<"$row"
    printf '%-22s %-52s %s / %s\n' "$name" ".venv/bin/python $cmd" "$needs" "$mins"
  done
  printf '\n%d runs, roughly %d minutes in all. The minutes are estimates, not measurements;\n' "${#RUNS[@]}" "$total"
  printf 'the script times every run, so the next session has real figures.\n'
  exit 0
fi

[ -x "$PY" ] || die "no Python at $PY"
for row in "${RUNS[@]}"; do
  IFS='|' read -r name cmd needs mins <<<"$row"
  script=${cmd%% *}
  [ -f "$REPO/$script" ] || die "no $REPO/$script"
done
mkdir -p "$OUT"

if [ "$MODE" = "--dry-run" ]; then
  say "dry run: $REPO"
  say "   ${#RUNS[@]} runs, roughly $total minutes in all (an estimate; each run is timed)"
  say "   every bench script is there; the venv's Python is $("$PY" -V 2>&1)"
  say "   the vendored library the benches import:"
  "$PY" -c "
import sys; sys.path.insert(0, '$REPO/tools')
import live; live.vendor_paths()
import prism_oscquery; print('     prism_oscquery', prism_oscquery.__version__, prism_oscquery.__file__)"
  if counts=$("$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" --json 2>/dev/null); then
    say "   the device answers now: $counts"
    leaves=$(printf '%s' "$counts" | field leaves)
    file=$(set_file)
    say "   the set Live has open: ${file:-NOT SAVED (Live reports no file path)}"
    if [ "${leaves:-0}" -lt "$BASE_LEAVES_AT_LEAST" ]; then
      say "   WARNING: $leaves leaves. The 0.4.0 figures were taken on a base set of about 27,000;"
      say "            the real run stops on this unless FORCE=1. Build and save that set first:"
      say "            docs/phase3.md, The base set, built once."
    fi
  else
    say "   the device does not answer at http://$HOST:$PORT; the run needs Live serving"
  fi
  say "dry run done: nothing was run, Live untouched"
  exit 0
fi

counts=$("$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" --json 2>/dev/null) \
  || die "the device does not answer at http://$HOST:$PORT. Start Live with LiveOSCQuery selected
   as a Control Surface, and check: $REPO/tools/live.py log 20"
say "the device answers: $counts"
leaves=$(printf '%s' "$counts" | field leaves)
if [ "${leaves:-0}" -lt "$BASE_LEAVES_AT_LEAST" ] && [ -z "${FORCE:-}" ]; then
  die "the set open publishes $leaves leaves. The 0.4.0 figures were taken on a base set of about
   27,000 (docs/phase3.md: Live's default set with an instrument rack, a drum kit, five audio
   effects and a clip), and figures from another set do not compare with them.
   Open that set in Live and run this again, or FORCE=1 $0 to measure this one anyway."
fi
SET_FILE=$(set_file)
SET_NAME=$(set_name)
say "the set open publishes $leaves leaves"
if [ -n "$SET_FILE" ]; then
  say "the set measured: $SET_FILE"
else
  say "the set measured: NOT SAVED (Live reports no file path)"
  say "   a figure taken on a set that was never saved cannot be compared with later;"
  say "   docs/phase3.md says how to build and save the base set."
fi
say "${#RUNS[@]} runs, roughly $total minutes in all (an estimate). Do not touch Live while it runs."
started_all=$(date +%s)
skipping=${FROM:+1}
results=()

for row in "${RUNS[@]}"; do
  IFS='|' read -r name cmd needs mins <<<"$row"
  if [ -n "${skipping:-}" ]; then
    if [ "$name" = "$FROM" ]; then skipping=; else say "skipped $name (FROM=$FROM)"; continue; fi
  fi
  say ""
  say "=== $name: $cmd ($needs, about $mins min) ==="
  before=$(ls "$OUT" 2>/dev/null | wc -l | tr -d ' ')
  started=$(date +%s)
  if (cd "$REPO" && "$PY" $cmd); then
    verdict=ok
  else
    verdict=failed
  fi
  took=$(( $(date +%s) - started ))
  after=$(ls "$OUT" 2>/dev/null | wc -l | tr -d ' ')
  say "--- $name $verdict in $((took / 60)) min $((took % 60)) s, $((after - before)) file(s) written to bench/out"
  results+=("$name $verdict ${took}s")
  [ "$verdict" = ok ] || die "$name failed after $((took / 60)) min $((took % 60)) s.
   Nothing after it was run: a later run measured on a set a failed run left behind is not a figure.
   Fix it, then carry on with: FROM=$name $0"
done

say ""
say "every run passed, in $(( ($(date +%s) - started_all) / 60 )) minutes:"
for r in "${results[@]}"; do say "   $r"; done

# one file saying what the whole run was taken on, so the figures keep their provenance
STAMP=$(date +%Y%m%d-%H%M%S)
SUMMARY=$OUT/step2-$STAMP.json
library=$("$PY" -c "
import sys; sys.path.insert(0, '$REPO/tools')
import live; live.vendor_paths()
import prism_oscquery; print(prism_oscquery.__version__)" 2>/dev/null || echo unknown)
{
  printf '{"when":"%s","library":"%s","set_file":%s,"set_name":%s,"published":%s,"runs":[' \
    "$STAMP" "$library" \
    "$("$PY" -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$SET_FILE")" \
    "$("$PY" -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$SET_NAME")" \
    "$counts"
  first=1
  for r in "${results[@]}"; do
    set -- $r
    [ $first = 1 ] || printf ','
    first=0
    printf '{"name":"%s","verdict":"%s","seconds":%s}' "$1" "$2" "${3%s}"
  done
  printf ']}\n'
} > "$SUMMARY"
say ""
say "what the run was taken on: $SUMMARY"
say ""
say "step 2 done. The figures are the JSON files in bench/out; put them in the phase docs"
say "and in the README's Performance, each saying it was measured on $library in this Live."
say "Then run step 3 (the cold start, which quits Live)."
