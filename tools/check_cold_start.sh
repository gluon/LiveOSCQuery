#!/bin/bash
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
# Does a cold start publish the whole tree, without touching the control surface?
#
#   tools/check_cold_start.sh              both cases, 3 runs each (quits and reopens Live 6 times)
#   tools/check_cold_start.sh --dry-run    every check that needs no Live; Live untouched
#   CASES=new RUNS=1 tools/check_cold_start.sh          one case, one run
#   DISCOVERY=1 tools/check_cold_start.sh               also find it by name and follow it
#   SET=~/other.als tools/check_cold_start.sh           another saved set
#
# The defect this measures: with LiveOSCQuery selected as a control surface,
# Live starts, the script publishes a tree, and that tree is short of what the
# document holds until the control surface is deselected and selected again.
# Read in Live 12.4.7's Log.txt for 2026-11-16: the tree was built at 15:54:36
# with 1,831 properties while "Loading document DefaultLiveSet.als" was under
# way and before "Finish building application"; 36 s later, after a
# reselection, the same document gave 2,011.
#
# Two cases, because the tree is built while Live is still building the
# application, and how much of the document exists by then is not the same:
#
#   new     Live started with no document: it opens what its preferences say,
#           the default template of the 15:54 case.
#   saved   Live started on a saved set, given with SET.
#
# One run, stopping at the first failure:
#   1. Live is asked to quit (AppleScript quit, never kill).
#   2. Live is opened, with the set for the "saved" case and with nothing for
#      the "new" one. Log.txt is read only past the mark taken before the
#      start: Live appends to it, it never truncates it.
#   3. Wait for "Finish building application" and "LiveOSCQuery: serving" past
#      the mark, then for the published count to stop moving: that is the
#      cold-start tree, counted over HTTP with tools/count_published.py, as a
#      client sees it. The document Live loaded is read from the same lines.
#   4. Ask Live, on its own thread, what the model is built on and which
#      structure listeners Live refused (tools/live.py exec).
#   5. tools/live.py reload rebuilds the tree on the document Live now holds,
#      without touching the control surface; count again.
#   5b. With DISCOVERY=1, tools/check_discovery.py finds the device by name
#      over mDNS from a process of its own, connects, sends LISTEN and waits
#      for one value to change. Off by default: it runs with the point 4
#      benches, not on its own.
#   6. The run passes if the cold-start count equals the count after the
#      rebuild. Nothing is reselected by hand at any point.
#
# The verdict is per case, and every figure goes to a JSON file in bench/out.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
PY=${PY:-$REPO/.venv/bin/python}
CASES=${CASES:-new saved}
RUNS=${RUNS:-3}
HOST=${HOST:-127.0.0.1}
PORT=${PORT:-7120}
SETTLE=${SETTLE:-3}             # seconds between two readings of the published count
STABLE=${STABLE:-2}             # equal readings in a row before the tree is called settled
TRIES=${TRIES:-40}              # readings at most before a count is taken as it is
OUT=${OUT:-$REPO/bench/out}
SET=${SET:-$HOME/DATA/WORK/_PRISM/_DEV/_TESTS/prism-oscquery-gros-arbre-20261115/point9/base-set/point9-base-set.als}
NAME=${NAME:-LiveOSCQuery}      # the name the device announces over mDNS
LISTEN_ADDRESS=${LISTEN_ADDRESS:-/tempo}
DISCOVERY=${DISCOVERY:-0}       # 1 also finds the device by name and follows it; runs with the benches
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

say() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf '\nSTOPPED at step %s: %s\n' "$STEP" "$*" >&2; exit 1; }
live_py() { "$PY" "$REPO/tools/live.py" "$@"; }

# -- 0. what every later step needs, before Live is touched ----------------------
STEP=0
[ -x "$PY" ] || die "no Python at $PY (set PY=...)"
for f in tools/live.py tools/count_published.py; do
  [ -f "$REPO/$f" ] || die "no $REPO/$f"
done
command -v osascript >/dev/null || die "no osascript: this script drives Live on macOS only"
for case in $CASES; do
  [ "$case" = new ] || [ "$case" = saved ] || die "CASES holds \"new\", \"saved\" or both, not \"$case\""
done

APP= LOG= best=0
for app in /Applications/Ableton\ Live*.app; do
  [ -f "$app/Contents/Info.plist" ] || continue
  version=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" "$app/Contents/Info.plist" 2>/dev/null | cut -d' ' -f1)
  log="$HOME/Library/Preferences/Ableton/Live $version/Log.txt"
  [ -f "$log" ] && grep -q "RemoteScriptMessage: LiveOSCQuery: " "$log" || continue
  mtime=$(stat -f %m "$log")
  [ "$mtime" -gt "$best" ] && { best=$mtime; APP=$app; LOG=$log; VERSION=$version; }
done
[ -n "$APP" ] || die "no Live application whose Log.txt shows LiveOSCQuery; select LiveOSCQuery once as a control surface
   (Preferences, Link / Tempo / MIDI, Control Surface) and run this again"
APPNAME=$(basename "$APP" .app)
LOG=${LIVE_LOG:-$LOG}
total=0
for case in $CASES; do total=$((total + RUNS)); done
say "0. Live $VERSION: $APPNAME"
say "   log: $LOG (read only past the mark taken before each start)"
say "   device: http://$HOST:$PORT"
say "   cases: $CASES, $RUNS run(s) each, $total start(s) of Live in all"

case " $CASES " in
  *" saved "*)
    if [ -f "$SET" ]; then say "   saved set: $SET"
    elif [ $DRY = 1 ]; then say "   saved set: MISSING at $SET"
    else die "no set at $SET; give another with SET=~/path/to/set.als"
    fi ;;
esac

running_live() { ps -axo pid=,comm= | awk '/\/Ableton Live[^\/]*\.app\/Contents\/MacOS\/Live$/ {print $1}'; }

if [ $DRY = 1 ]; then
  pids=$(running_live)
  if [ -n "$pids" ]; then
    say "   dry run: Live running (pid $pids); it would be asked to quit $total time(s)"
    say "   dry run: counting what the device publishes now, which a cold start would be compared with:"
    "$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" 2>&1 | sed 's/^/     /'
    say "   dry run: asking Live what its model is built on, as step 4 will:"
    live_py exec '
m = app.model
result = {"same_song": m.root.obj._live_ptr == song._live_ptr,
          "model_nodes": len(m.nodes), "model_properties": m.property_count,
          "failures": m.failures, "structure_listeners_refused": dict(getattr(m, "refused", {}))}
' --log "$LOG" 2>&1 | sed 's/^/     /'
  else
    say "   dry run: Live not running; nothing would be counted"
  fi
  say "dry run done: the application, the log, the tools, the set and the device checked; Live untouched"
  exit 0
fi

mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)
JSON=$OUT/cold-start-$STAMP.json

count() {               # the published counts as JSON, or the empty string
  "$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" --json 2>/dev/null
}

settled() {             # poll until STABLE equal readings in a row
  local last= same=0 got=
  for _ in $(seq 1 "$TRIES"); do
    got=$(count)
    if [ -n "$got" ] && [ "$got" = "$last" ]; then
      same=$((same + 1))
      [ "$same" -ge $((STABLE - 1)) ] && { printf '%s' "$got"; return 0; }
    else
      same=0
    fi
    last=$got
    sleep "$SETTLE"
  done
  printf '%s' "$last"
}

properties() { printf '%s' "$1" | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["properties"])' 2>/dev/null; }
as_json_string() { printf '%s' "$1" | "$PY" -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))'; }

RESULTS=()
PASSED_new=0 PASSED_saved=0

one_run() {             # one_run <case> <run number>
  local case=$1 run=$2 before started loaded document cold cold_props after after_props diag verdict chunk deadline disco discovery_json

  # -- 1. quit Live --------------------------------------------------------------
  STEP=1
  for pid in $(running_live); do
    local name
    name=$(ps -o comm= -p "$pid" | sed -E 's#^.*/([^/]+)\.app/Contents/MacOS/Live$#\1#')
    say "  1. asking $name (pid $pid) to quit"
    osascript -e "tell application \"$name\" to quit" >/dev/null 2>&1
    for _ in $(seq 1 120); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -0 "$pid" 2>/dev/null && die "$name did not quit in 120 s (a dialog asking to save?); answer it, quit Live, and run this again"
  done
  [ -n "$(running_live)" ] && die "Live is still running"

  # -- 2. open Live, with the set or with nothing --------------------------------
  STEP=2
  before=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); before=${before:-0}
  started=$(date +%s)
  if [ "$case" = saved ]; then
    open -a "$APP" "$SET" || die "open -a \"$APP\" \"$SET\" failed"
    say "  2. $APPNAME opening $SET (log read past byte $before)"
  else
    open -a "$APP" || die "open -a \"$APP\" failed"
    say "  2. $APPNAME opening with no document (log read past byte $before)"
  fi

  # -- 3. the cold-start tree ----------------------------------------------------
  STEP=3
  newlog() { local n; n=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); [ "${n:-0}" -lt "$before" ] && before=0; tail -c +$((before + 1)) "$LOG" 2>/dev/null; }
  deadline=$(( $(date +%s) + 300 ))
  until chunk=$(newlog) \
        && grep -q "Finish building application" <<<"$chunk" \
        && grep -q "LiveOSCQuery: serving" <<<"$chunk"; do
    if [ "$(date +%s)" -ge "$deadline" ]; then
      # a cold start loads app/ from disk: a load that fails says so here, with its traceback
      printf '\n   what LiveOSCQuery wrote past the mark:\n' >&2
      grep "LiveOSCQuery" <<<"$chunk" | tail -20 | sed 's/^/     /' >&2
      die "in 300 s, $LOG showed no \"Finish building application\" and LiveOSCQuery serving past the mark"
    fi
    sleep 2
  done
  loaded=$(( $(date +%s) - started ))
  document=$(grep -o 'Loading document "[^"]*"' <<<"$(newlog)" | tail -1 | sed 's/Loading document "//; s/"$//')
  cold=$(settled)
  [ -n "$cold" ] || die "the device at http://$HOST:$PORT answered nothing after it said it was serving"
  cold_props=$(properties "$cold")
  say "  3. serving $loaded s after the start; published at the cold start: $cold_props properties"
  say "     document Live loaded: ${document:-none named past the mark}"
  if [ "$case" = new ] && [ -n "$document" ] && [ "$document" = "$SET" ]; then
    say "     NOTE: the \"new\" case opened the saved set, so Live is set to reopen the last set."
    say "           Set Preferences > File/Folder > Create/Open on Startup to the default template"
    say "           for this case to be the 15:54 one."
  fi

  # -- 4. what the model is built on ---------------------------------------------
  STEP=4
  # Live hands out a fresh wrapper object per access, so identity is _live_ptr, never `is`:
  # measured in Live 12.4.7, model.root.obj is song was False while both _live_ptr were equal
  # the code goes before the options: live.py's `argument` is nargs="?", and argparse leaves a
  # positional that follows an option unrecognized, which silently lost this probe on 2026-11-17
  diag=$(live_py exec '
m = app.model
result = {"same_song": m.root.obj._live_ptr == song._live_ptr,
          "model_nodes": len(m.nodes),
          "model_properties": m.property_count,
          "server_leaves": len(app.server.leaves),
          "relations_waiting": len(m.dirty),
          "failures": m.failures,
          "structure_listeners_refused": dict(getattr(m, "refused", {})),
          "document": {"tracks": len(song.tracks), "return_tracks": len(song.return_tracks),
                       "scenes": len(song.scenes)}}
' --log "$LOG" 2>&1) || diag="the command channel gave no answer: $diag"
  if grep -q '"ok": true' <<<"$diag"; then
    say "  4. the model, asked on Live's thread: $(tr -d '\n' <<<"$diag" | cut -c1-400)"
  else
    # step 4 is the diagnosis: losing it must be visible, not buried in the JSON
    say "  4. WARNING: the model could not be asked, so this run says nothing about the cause:"
    printf '%s\n' "$diag" | head -6 | sed 's/^/       /'
  fi

  # -- 5. rebuild on the document Live now holds, with no reselection ------------
  STEP=5
  live_py reload --log "$LOG" >/dev/null || die "LiveOSCQuery's reload got no answer in Log.txt"
  after=$(settled)
  [ -n "$after" ] || die "the device answered nothing after the reload"
  after_props=$(properties "$after")
  say "  5. after tools/live.py reload: $after_props properties"

  # -- 5b. found by name, connected, followed -----------------------------------
  if [ "$DISCOVERY" = 1 ]; then
    STEP=5
    disco=$("$PY" "$REPO/tools/check_discovery.py" --name "$NAME" --address "$LISTEN_ADDRESS" --json 2>&1) || true
    if grep -q '"changed":true' <<<"$disco"; then
      say "  5b. found by name over mDNS, connected, LISTEN, one value change seen"
    else
      say "  5b. WARNING: the device was not found, followed or changed from another process:"
      printf '%s\n' "$disco" | head -3 | sed 's/^/       /'
    fi
    discovery_json=$disco
  else
    discovery_json='"not run"'
  fi

  # -- 6. the verdict of this run ------------------------------------------------
  STEP=6
  if [ -n "$cold_props" ] && [ "$cold_props" = "$after_props" ]; then
    verdict=pass
    say "  6. $case run $run PASSED: $cold_props properties at the cold start, the same after the rebuild"
    [ "$case" = new ] && PASSED_new=$((PASSED_new + 1)) || PASSED_saved=$((PASSED_saved + 1))
  else
    verdict=fail
    say "  6. $case run $run FAILED: $cold_props properties at the cold start, $after_props after the rebuild"
  fi
  RESULTS+=("{\"case\":\"$case\",\"run\":$run,\"verdict\":\"$verdict\",\"seconds_to_serving\":$loaded,\"document\":$(as_json_string "$document"),\"cold\":$cold,\"after_reload\":$after,\"model\":$(as_json_string "$diag"),\"discovery\":$discovery_json}")
}

for case in $CASES; do
  for run in $(seq 1 "$RUNS"); do
    say ""
    say "case $case, run $run of $RUNS"
    one_run "$case" "$run"
  done
done

# -- the verdict -----------------------------------------------------------------
STEP=6
PASSED=$((PASSED_new + PASSED_saved))
{
  printf '{"when":"%s","live":"%s","app":"%s","set":%s,"device":"http://%s:%d","cases":"%s","runs_per_case":%d,"passed":%d,"passed_new":%d,"passed_saved":%d,"results":[' \
    "$STAMP" "$VERSION" "$APPNAME" "$(as_json_string "$SET")" "$HOST" "$PORT" "$CASES" "$RUNS" "$PASSED" "$PASSED_new" "$PASSED_saved"
  printf '%s' "$(IFS=,; echo "${RESULTS[*]}")"
  printf ']}\n'
} > "$JSON"

say ""
for case in $CASES; do
  [ "$case" = new ] && n=$PASSED_new || n=$PASSED_saved
  say "verdict, $case: $n of $RUNS run(s) published the whole tree at a cold start, with no reselection"
done
say "figures: $JSON"
[ "$PASSED" = "$total" ] || exit 1
