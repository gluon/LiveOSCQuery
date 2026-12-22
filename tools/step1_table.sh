#!/bin/bash
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
# Point 4, step 1: rebuild the object model table in the Live that is running,
# then check that scale_name publishes the names Live takes.
#
#   tools/step1_table.sh              rebuild and check
#   tools/step1_table.sh --dry-run    every check that needs no Live; nothing written
#
# What it does:
#   1. Read the table as it is: the Live it was built in, its date, its classes.
#   2. Ask Live, on its own thread, which Live is running.
#   3. Rebuild app/lom_table.json by introspection inside Live
#      (app/introspect.py, as its docstring says). The file is written in place.
#   4. Reload app/ so the model is built from the new table, with no restart.
#   5. Check the result: the table says the Live that is running, the tree is
#      published, and /scale_name carries a RANGE of VALS. A string Live takes
#      only certain values of publishes them only when the table and Live agree,
#      so this is where scale_name becomes a menu.
#   6. Print what changed, and the git diff of the table in figures.
#
# Nobody touches Live while it runs. Live stays open; nothing is quit.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
PY=${PY:-$REPO/.venv/bin/python}
HOST=${HOST:-127.0.0.1}
PORT=${PORT:-7120}
TABLE=$REPO/app/lom_table.json
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

say() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf '\nSTOPPED at step %s: %s\n' "$STEP" "$*" >&2; exit 1; }
live_py() { "$PY" "$REPO/tools/live.py" "$@"; }
table_says() { "$PY" -c "
import json,sys
t=json.load(open('$TABLE'))
print(t['live'], t['date'], len(t['classes']))"; }

STEP=0
[ -x "$PY" ] || die "no Python at $PY"
[ -f "$TABLE" ] || die "no table at $TABLE"
[ -f "$REPO/app/introspect.py" ] || die "no $REPO/app/introspect.py"
read -r was_live was_date was_classes <<<"$(table_says)"
say "0. the table now: built in Live $was_live on $was_date, $was_classes classes"

if [ $DRY = 1 ]; then
  say "   dry run: would ask Live its version, rebuild the table, reload, then check"
  say "   dry run: the checks that need no Live:"
  REPO="$REPO" "$PY" - <<'EOF' | sed 's/^/     /'
import json, os, sys
repo = os.environ["REPO"]
sys.path.insert(0, repo)
sys.path.insert(0, os.path.join(repo, "tools"))
import live; live.vendor_paths()
from app.lom import scale_names
table = json.load(open(os.path.join(repo, "app", "lom_table.json")))
doc = table["classes"]["Song.Song"]["properties"]["scale_name"]["doc"]
names = scale_names(doc)
print(f"scale_names() reads {len(names)} names from the table's docstring: {names[:4]} ...")
print("the table is from Live", table["live"], "so under another Live nothing is published from it")
EOF
  say "dry run done: the table, the tools and the parser checked; Live untouched"
  exit 0
fi

# -- 2. which Live is running -----------------------------------------------------
STEP=2
running=$(live_py exec 'import Live; a = Live.Application.get_application()
result = f"{a.get_major_version()}.{a.get_minor_version()}.{a.get_bugfix_version()}"' 2>&1) \
  || die "the command channel gave no answer. Is Live running with LiveOSCQuery selected as a
   Control Surface (Preferences, Link / Tempo / MIDI)? $running"
running=$("$PY" -c "
import json,sys
d=json.loads(sys.stdin.read())
print(d['result'] if d.get('ok') else '')" <<<"$running" 2>/dev/null)
[ -n "$running" ] || die "Live did not say its version; is LiveOSCQuery loaded? Run: $REPO/tools/live.py log 20"
say "2. Live running: $running"
[ "$running" = "$was_live" ] && say "   the table already matches this Live; rebuilding it anyway, for its date and classes"

# -- 3. rebuild the table ---------------------------------------------------------
STEP=3
say "3. rebuilding $TABLE by introspection inside Live"
answer=$(live_py exec 'from LiveOSCQuery.app import introspect
result = introspect.write(song)' --timeout 120 2>&1) || die "introspect.write did not answer: $answer"
"$PY" -c "
import json,sys
d=json.loads(sys.stdin.read())
if not d.get('ok'):
    print('introspect.write failed:', d.get('error')); raise SystemExit(1)
r=d['result']; print(f\"   wrote {r['path']}: {r['classes']} classes, instances read: {len(r['read'])} classes\")
print(f\"   in {d['ms']:.0f} ms\")" <<<"$answer" || die "introspect.write failed, see above"
read -r now_live now_date now_classes <<<"$(table_says)"
say "   the table now: built in Live $now_live on $now_date, $now_classes classes"
[ "$now_live" = "$running" ] || die "the table says Live $now_live but Live is $running"

# -- 4. reload, so the model is built from the new table --------------------------
STEP=4
live_py reload >/dev/null || die "the reload got no answer in Log.txt"
say "4. app/ reloaded on the new table"
sleep 3

# -- 5. the checks ----------------------------------------------------------------
STEP=5
counts=$("$PY" "$REPO/tools/count_published.py" --host "$HOST" --port "$PORT" --json 2>/dev/null) \
  || die "the device at http://$HOST:$PORT answered nothing after the reload"
say "5. published: $("$PY" -c "
import json,sys
d=json.loads('''$counts'''); print(f\"{d['containers']} containers, {d['properties']} properties, {d['functions']} functions\")")"

range=$(curl -s -m 30 "http://$HOST:$PORT/scale_name?RANGE" 2>/dev/null)
names=$("$PY" -c "
import json,sys
try: d=json.loads('''$range''')
except Exception: print(-1); raise SystemExit
r=d.get('RANGE')
print(len(r[0]['VALS']) if r and 'VALS' in r[0] else 0)" 2>/dev/null)
if [ "${names:-0}" -gt 0 ]; then
  say "   /scale_name?RANGE carries $names values: $("$PY" -c "
import json
print(', '.join(json.loads('''$range''')['RANGE'][0]['VALS'][:5]) + ', ...')")"
  say "   PASSED: the table matches Live, so the names Live takes are published"
else
  say "   /scale_name?RANGE is $range"
  die "scale_name publishes no values. The table says Live $now_live and Live is $running; if those
   agree, read what the model said: $REPO/tools/live.py exec 'result = app.model.counts()[\"refused\"]'"
fi

# -- 6. what changed --------------------------------------------------------------
STEP=6
say "6. the table in git:"
git -C "$REPO" --no-pager diff --stat -- app/lom_table.json | sed 's/^/     /'
say "   classes: $was_classes -> $now_classes; built in Live $was_live -> $now_live"
say ""
say "step 1 done. Commit the table with its figures, then run step 2 (the benches)."
