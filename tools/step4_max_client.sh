#!/bin/bash
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
# Point 4, step 4: a Max client against Live, watched from here.
#
#   tools/step4_max_client.sh --note "Max 9.0.7, ossia package 2.x"
#   tools/step4_max_client.sh --dry-run
#
# A script cannot drive Max, so this watches the device while someone drives it, and
# records what the device saw: a client connecting, what it listened to, what it
# wrote, whether Live applied it, and whether anything failed. Their part is four
# things, printed when it starts.
#
# --note is what they type: which Max and which ossia package. It goes into the
# JSON beside the figures, not into the public documentation.
#
# It watches for --seconds (default 300) and stops early once it has seen a
# client connect, listen and write.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
PY=${PY:-$REPO/.venv/bin/python}
HOST=${HOST:-127.0.0.1}
PORT=${PORT:-7120}
OUT=${OUT:-$REPO/bench/out}
SECONDS_TO_WATCH=300
NOTE=""
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --note) shift; NOTE=${1:-} ;;
    --seconds) shift; SECONDS_TO_WATCH=${1:-300} ;;
    *) printf 'unknown argument: %s\n' "$1" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
live_py() { "$PY" "$REPO/tools/live.py" "$@"; }

[ -x "$PY" ] || die "no Python at $PY"

APP= LOG= best=0
for app in /Applications/Ableton\ Live*.app; do
  [ -f "$app/Contents/Info.plist" ] || continue
  version=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" "$app/Contents/Info.plist" 2>/dev/null | cut -d' ' -f1)
  log="$HOME/Library/Preferences/Ableton/Live $version/Log.txt"
  [ -f "$log" ] && grep -q "RemoteScriptMessage: LiveOSCQuery: " "$log" || continue
  mtime=$(stat -f %m "$log")
  [ "$mtime" -gt "$best" ] && { best=$mtime; APP=$app; LOG=$log; }
done
LOG=${LIVE_LOG:-$LOG}
[ -n "$LOG" ] || die "no Live Log.txt showing LiveOSCQuery; select it once as a Control Surface,
   or give the log with LIVE_LOG=..."

peers() { curl -s -m 10 "http://$HOST:$PORT/?PEERS" 2>/dev/null; }

if [ $DRY = 1 ]; then
  say "dry run"
  say "   log: $LOG"
  if p=$(peers) && [ -n "$p" ]; then
    say "   ?PEERS answers now, which is how a connected client is seen:"
    printf '%s' "$p" | "$PY" -m json.tool 2>/dev/null | head -20 | sed 's/^/     /'
  else
    say "   ?PEERS does not answer at http://$HOST:$PORT; the run needs Live serving"
  fi
  say "   it would watch for $SECONDS_TO_WATCH s and write its JSON to $OUT"
  say "dry run done: Max untouched, Live untouched"
  exit 0
fi

peers_now=$(peers) || die "the device does not answer at http://$HOST:$PORT. Start Live with
   LiveOSCQuery selected as a Control Surface."
[ -n "$peers_now" ] || die "?PEERS answered nothing; is the device serving?"

cat <<WHAT

What to do, while this watches:

  1. Open Max. Leave this running.
  2. In a new patch, make an ossia.client without argument and send it the
     message connect LiveOSCQuery. Do not type an address. No other ossia
     object than ossia.client and ossia.remote.
  3. Put an ossia.remote /live/tempo beside it, so the patch follows the tempo, and
     check it shows Live's tempo.
  4. Change the tempo from the patch, twice, to two different values.
     Then change it in Live and see the patch follow.

Nothing else: no other client, no other address needed. This stops by itself
once it has seen a client connect, listen and write, or after $SECONDS_TO_WATCH s.

WHAT

mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)
JSON=$OUT/step4-max-$STAMP.json
before=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); before=${before:-0}
newlog() { local n; n=$(wc -c < "$LOG" 2>/dev/null | tr -d " "); [ "${n:-0}" -lt "$before" ] && before=0; tail -c +$((before + 1)) "$LOG" 2>/dev/null; }

live_py exec 'app.reset_stats(); app.live.trace = True
result = "tracing writes"' >/dev/null 2>&1 \
  || say "note: could not turn tracing on; writes will not be logged one by one"

say "watching for up to $SECONDS_TO_WATCH s. Over to you in Max."
deadline=$(( $(date +%s) + SECONDS_TO_WATCH ))
connected=0 listened=0 wrote=0 clients="" listens=""
while [ "$(date +%s)" -lt "$deadline" ]; do
  chunk=$(newlog)
  if [ "$connected" = 0 ] && grep -q "prism_oscquery INFO: client .* connected" <<<"$chunk"; then
    connected=1
    clients=$(grep -o "client [0-9.]*:[0-9]* connected" <<<"$chunk" | tail -3 | tr '\n' ';')
    say "  a client connected: $clients"
  fi
  if [ "$listened" = 0 ] && grep -q "listener added /live/tempo" <<<"$chunk"; then
    listened=1
    listens=$(grep -o "listener added [^ ]*" <<<"$chunk" | sort -u | tr '\n' ' ')
    say "  it listens: $listens"
  fi
  if [ "$wrote" = 0 ] && grep -qE "write /live/tempo .* from " <<<"$chunk"; then
    wrote=1
    say "  it wrote: $(grep -oE "write /live/tempo [^:]*: song.tempo = [0-9.]*" <<<"$chunk" | tail -2 | tr '\n' ';')"
  fi
  [ "$connected" = 1 ] && [ "$listened" = 1 ] && [ "$wrote" = 1 ] && break
  sleep 2
done

chunk=$(newlog)
failures=$(grep -cE "LiveOSCQuery: .*(failed|Traceback)" <<<"$chunk" | tr -d ' ')
writes=$(grep -cE "write /live/tempo .* from " <<<"$chunk" | tr -d ' ')
peers_end=$(peers)
live_py exec 'app.live.trace = False
result = "tracing off"' >/dev/null 2>&1

# the heredoc is this Python's stdin, so ?PEERS goes through a file, not a pipe
PEERS_FILE=$(mktemp -t step4peers)
printf '%s' "$peers_end" > "$PEERS_FILE"
"$PY" - "$JSON" "$STAMP" "$NOTE" "$connected" "$listened" "$wrote" "$writes" "$failures" "$PEERS_FILE" <<'EOF'
import json, sys
path, stamp, note, connected, listened, wrote, writes, failures, peers_file = sys.argv[1:10]
out = {"when": stamp, "note": note,
       "connected": connected == "1", "listened": listened == "1", "wrote": wrote == "1",
       "writes_applied_in_live": int(writes or 0), "failures_in_log": int(failures or 0)}
peers = open(peers_file, encoding="utf-8").read().strip()
try:
    out["peers"] = json.loads(peers)
except ValueError:
    out["peers"] = peers
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, indent=1)
    f.write("\n")
print(json.dumps({k: v for k, v in out.items() if k != "peers"}, indent=1))
EOF
rm -f "$PEERS_FILE"

say ""
if [ "$connected" = 1 ] && [ "$listened" = 1 ] && [ "$wrote" = 1 ] && [ "${failures:-0}" = 0 ]; then
  say "PASSED: a Max client found the device by name, followed /live/tempo and wrote it;"
  say "        $writes write(s) applied in Live, no failure in Log.txt"
else
  say "NOT PASSED: connected=$connected listened=$listened wrote=$wrote failures=$failures"
  say "            what LiveOSCQuery wrote meanwhile:"
  grep "LiveOSCQuery" <<<"$chunk" | tail -12 | sed 's/^/     /'
fi
[ -n "$NOTE" ] || say "no --note given: add which Max and which ossia package to $JSON by hand"
say "figures: $JSON"
say ""
say "step 4 done. That is the last step of point 4."
