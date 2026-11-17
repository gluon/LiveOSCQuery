#!/bin/bash
# Does a cold start publish the whole tree, without touching the control surface?
#
#   SET=~/path/to/set.als tools/check_cold_start.sh      three cold starts (quits and reopens Live)
#   tools/check_cold_start.sh --dry-run                  every check that needs no Live; Live untouched
#   SET=... RUNS=1 tools/check_cold_start.sh             one run
#
# The defect this measures: with LiveOSCQuery selected as a control surface,
# Live starts, the script publishes a tree, and that tree is short of what the
# saved set holds until the control surface is deselected and selected again.
# On 2026-11-16, 1,831 properties against 2,011 after a reselection.
#
# One run, stopping at the first failure:
#   1. Live is asked to quit (AppleScript quit, never kill).
#   2. The saved set is opened with the Live application LiveOSCQuery last ran
#      in. Log.txt is read only past the mark taken before the start: Live
#      appends to it, it never truncates it.
#   3. Wait for the document loaded and LiveOSCQuery serving, then for the
#      published tree to stop growing: that is the cold-start tree, counted
#      over HTTP with tools/count_published.py, as a client sees it.
#   4. Ask Live, on its own thread, whether the model is built on the document
#      Live now holds (tools/live.py exec). This names the cause: a model built
#      on another Song than the one the set loaded cannot follow it.
#   5. tools/live.py reload rebuilds the tree on the loaded document, without
#      touching the control surface; count again.
#   6. The run passes if the cold-start count equals the count after the
#      reload. Nothing is reselected by hand at any point.
#
# The verdict is the number of runs that passed, and every figure is written to
# a JSON file beside this script's output folder.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
PY=${PY:-$REPO/.venv/bin/python}
RUNS=${RUNS:-3}
HOST=${HOST:-127.0.0.1}
PORT=${PORT:-7120}
SETTLE=${SETTLE:-3}             # seconds between two readings of the published count
STABLE=${STABLE:-2}             # equal readings in a row before the tree is called settled
OUT=${OUT:-$REPO/bench/out}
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

APP= LOG= best=0
for app in /Applications/Ableton\ Live*.app; do
  [ -f "$app/Contents/Info.plist" ] || continue
  version=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" "$app/Contents/Info.plist" 2>/dev/null | cut -d' ' -f1)
  log="$HOME/Library/Preferences/Ableton/Live $version/Log.txt"
  [ -f "$log" ] && grep -q "RemoteScriptMessage: LiveOSCQuery: " "$log" || continue
  mtime=$(stat -f %m "$log")
  [ "$mtime" -gt "$best" ] && { best=$mtime; APP=$app; LOG=$log; }
done
[ -n "$APP" ] || die "no Live application whose Log.txt shows LiveOSCQuery; select LiveOSCQuery once as a control surface
   (Preferences, Link / Tempo / MIDI, Control Surface) and run this again"
APPNAME=$(basename "$APP" .app)
LOG=${LIVE_LOG:-$LOG}
say "0. Live: $APPNAME, log $LOG"
say "   device: http://$HOST:$PORT, $RUNS run(s), counts settled over $STABLE readings $SETTLE s apart"

SET=${SET:-}
if [ -z "$SET" ]; then
  [ $DRY = 1 ] || die "give the saved set: SET=~/path/to/set.als $0
   It must be a set saved on disk, with the structure whose properties are missing at a cold start."
  say "   set: none given (dry run)"
else
  [ -f "$SET" ] || die "no set at $SET"
  say "   set: $SET"
fi

running_live() { ps -axo pid=,comm= | awk '/\/Ableton Live[^\/]*\.app\/Contents\/MacOS\/Live$/ {print $1}'; }

if [ $DRY = 1 ]; then
  pids=$(running_live)
  if [ -n "$pids" ]; then
    say "   dry run: Live running (pid $pids); it would be asked to quit $RUNS time(s)"
    say "   dry run: counting what the device publishes now, which a cold start would be compared with:"
    "$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" 2>&1 | sed 's/^/     /'
  else
    say "   dry run: Live not running; nothing would be counted"
  fi
  say "dry run done: the application, the log, the tools and the device checked; Live untouched"
  exit 0
fi

mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)
JSON=$OUT/cold-start-$STAMP.json

# -- the readings ----------------------------------------------------------------
count() {               # the published counts as JSON, or the empty string
  "$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" --json 2>/dev/null
}

settled() {             # poll until STABLE equal readings in a row, at most 40 tries
  local last= same=0 got=
  for _ in $(seq 1 40); do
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

PASSED=0
RESULTS=()
for run in $(seq 1 "$RUNS"); do
  say ""
  say "run $run of $RUNS"

  # -- 1. quit Live --------------------------------------------------------------
  STEP=1
  for pid in $(running_live); do
    name=$(ps -o comm= -p "$pid" | sed -E 's#^.*/([^/]+)\.app/Contents/MacOS/Live$#\1#')
    say "  1. asking $name (pid $pid) to quit"
    osascript -e "tell application \"$name\" to quit" >/dev/null 2>&1
    for _ in $(seq 1 120); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -0 "$pid" 2>/dev/null && die "$name did not quit in 120 s (a dialog asking to save?); answer it, quit Live, and run this again"
  done
  [ -n "$(running_live)" ] && die "Live is still running"
  say "  1. Live not running"

  # -- 2. open the set -----------------------------------------------------------
  STEP=2
  before=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); before=${before:-0}
  started=$(date +%s)
  open -a "$APP" "$SET" || die "open -a \"$APP\" \"$SET\" failed"
  say "  2. $APPNAME opening the set (log read past byte $before)"

  # -- 3. the cold-start tree ----------------------------------------------------
  STEP=3
  newlog() { local n; n=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); [ "${n:-0}" -lt "$before" ] && before=0; tail -c +$((before + 1)) "$LOG" 2>/dev/null; }
  deadline=$(( $(date +%s) + 300 ))
  until chunk=$(newlog) \
        && grep -q "Finish building application" <<<"$chunk" \
        && grep -q "LiveOSCQuery: serving" <<<"$chunk"; do
    [ "$(date +%s)" -lt "$deadline" ] || die "in 300 s, $LOG showed no document loaded and LiveOSCQuery serving past the mark"
    sleep 2
  done
  loaded=$(( $(date +%s) - started ))
  logged_cold=$(grep -o "LiveOSCQuery: tree: [^(]*" <<<"$(newlog)" | tail -1)
  cold=$(settled)
  [ -n "$cold" ] || die "the device at http://$HOST:$PORT answered nothing after it said it was serving"
  cold_props=$(properties "$cold")
  say "  3. serving $loaded s after the start; published at the cold start: $cold_props properties"
  say "     the app's own line: ${logged_cold:-none}"

  # -- 4. what the model is built on ---------------------------------------------
  STEP=4
  # Live hands out a fresh wrapper object per access, so identity is _live_ptr, never `is`:
  # measured in Live 12.4.7, model.root.obj is song was False while both _live_ptr were equal
  diag=$(live_py exec --log "$LOG" '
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
' 2>&1) || diag="the command channel gave no answer: $diag"
  say "  4. the model, asked on Live's thread: $(tr -d '\n' <<<"$diag")"

  # -- 5. rebuild on the loaded document, with no reselection --------------------
  STEP=5
  live_py reload --log "$LOG" >/dev/null || die "LiveOSCQuery's reload got no answer in Log.txt"
  logged_after=$(grep -o "LiveOSCQuery: tree: [^(]*" <<<"$(newlog)" | tail -1)
  after=$(settled)
  [ -n "$after" ] || die "the device answered nothing after the reload"
  after_props=$(properties "$after")
  say "  5. after tools/live.py reload: $after_props properties"
  say "     the app's own line: ${logged_after:-none}"

  # -- 6. the verdict of this run ------------------------------------------------
  STEP=6
  if [ -n "$cold_props" ] && [ "$cold_props" = "$after_props" ]; then
    PASSED=$((PASSED + 1))
    say "  6. run $run PASSED: the cold start published $cold_props properties, the rebuild the same"
    verdict=pass
  else
    say "  6. run $run FAILED: $cold_props properties at the cold start, $after_props after the rebuild"
    verdict=fail
  fi
  RESULTS+=("{\"run\":$run,\"verdict\":\"$verdict\",\"seconds_to_serving\":$loaded,\"cold\":$cold,\"after_reload\":$after,\"model\":$(printf '%s' "$diag" | "$PY" -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')}")
done

# -- the verdict -----------------------------------------------------------------
STEP=6
{
  printf '{"when":"%s","set":"%s","app":"%s","device":"http://%s:%d","runs":%d,"passed":%d,"results":[' \
    "$STAMP" "$SET" "$APPNAME" "$HOST" "$PORT" "$RUNS" "$PASSED"
  printf '%s' "$(IFS=,; echo "${RESULTS[*]}")"
  printf ']}\n'
} > "$JSON"

say ""
say "verdict: $PASSED of $RUNS run(s) published the whole tree at a cold start, with no reselection"
say "figures: $JSON"
[ "$PASSED" = "$RUNS" ] || exit 1
