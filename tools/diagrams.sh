#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
# Render the diagrams of docs/diagrams/*.html to docs/img/<name>.png and
# docs/img/<name>-dark.png, at deviceScaleFactor 2: the light one with the
# page's light colours, the dark one with prefers-color-scheme: dark. Those of
# docs/diagrams/examples/ go to examples/img/, for examples/README.md: the
# archive of a release holds docs/img/ and leaves them out.
#
#   tools/diagrams.sh                every diagram
#   tools/diagrams.sh install tree   only docs/diagrams/install.html and tree.html
#   tools/diagrams.sh examples/overview
#
# Needs node and Playwright with its Chromium, installed globally
# (npm install -g playwright; npx playwright install chromium).
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
src="$root/docs/diagrams"
out="$root/docs/img"
examples="$root/examples/img"
mkdir -p "$out" "$examples"

files=()
if [ $# -eq 0 ]; then
  for f in "$src"/*.html "$src"/examples/*.html; do files+=("$f"); done
else
  for name in "$@"; do
    [ -f "$src/$name.html" ] || { echo "no $src/$name.html" >&2; exit 2; }
    files+=("$src/$name.html")
  done
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cat > "$work/render.js" <<'JS'
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [out, examples, ...sources] = process.argv.slice(2);
  const browser = await chromium.launch();
  for (const scheme of ['light', 'dark']) {
    const page = await browser.newPage({ viewport: { width: 1200, height: 900 }, deviceScaleFactor: 2,
                                         colorScheme: scheme });
    for (const src of sources) {
      await page.goto('file://' + src);
      await page.evaluate(() => document.fonts.ready);
      const to = path.basename(path.dirname(src)) === 'examples' ? examples : out;
      const file = path.join(to, path.basename(src, '.html') + (scheme === 'dark' ? '-dark' : '') + '.png');
      await page.locator('#diagram').screenshot({ path: file });
      console.log(path.relative(process.cwd(), file));
    }
    await page.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
JS

export NODE_PATH="$(npm root -g)"
cd "$root"
node "$work/render.js" "$out" "$examples" "${files[@]}"
