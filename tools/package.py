#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Build the release archive: dist/LiveOSCQuery-<version>.zip.

    python3 tools/package.py            # build it from the files committed at HEAD
    python3 tools/package.py --list     # list what it would hold, build nothing

The archive unpacks to one folder, LiveOSCQuery/, to put in Live's Remote
Scripts folder. It holds what Live needs at run time (the entry point, app/,
the vendored packages, the files of the app that app/webapp.py lists in
FILES) plus LICENSE.md, THIRD-PARTY.md, README.md, CHANGELOG.md, the
README's pages and images (docs/*.md it is made of, docs/img/*.png) and the vendored licences: no bench/, tools/,
tests/, development documents, diagram sources or command files.
Its files are those committed at HEAD, so the archive is the commit: a file
changed and not committed stops the build. The same commit gives the same
archive, byte for byte: entries sorted, dated at the commit, fixed modes.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import re
import subprocess
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = "LiveOSCQuery"

KEEP = [
    r"__init__\.py",
    r"Open the app\.html",                  # a double click opens the app in the browser
    r"app/[^/]+\.(py|json)",
    r"app/without_ctypes/ifaddr/[^/]+\.py",  # ifaddr for a Python without ctypes
    r"LICENSE\.md", r"THIRD-PARTY\.md", r"README\.md", r"CHANGELOG\.md",
    r"docs/img/[^/]+\.png",                 # the README's images, light and dark
    r"docs/(install|app|settings|addresses|clients|performance|limits|protocol)\.md",  # the README's pages
    r"vendor/cpython-ctypes/.+",
    r"vendor/ifaddr/.+",
    r"vendor/websockets/.+",
    r"vendor/zeroconf/.+",
    r"vendor/prism-oscquery/src/.+",
    r"vendor/prism-oscquery/(LICENSE|LICENSES/.+|REUSE\.toml)",
]


def app_files():
    """The files of the app, as app/webapp.py lists them in FILES and PAGES: read, not imported."""
    tree = ast.parse(open(os.path.join(ROOT, "app", "webapp.py"), encoding="utf-8").read())
    found = {}
    for node in tree.body:
        names = [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else []
        if names in (["FILES"], ["PAGES"]):
            found[names[0]] = list(ast.literal_eval(node.value).values())
    if set(found) != {"FILES", "PAGES"}:
        raise SystemExit("app/webapp.py has no FILES or no PAGES")
    return found["FILES"] + found["PAGES"]


KEEP += [re.escape(path) for path in app_files()]
NEVER = [r"(^|/)__pycache__/", r"\.pyc$", r"(^|/)\.DS_Store$", r"(^|/)\.gitignore$"]


def version():
    text = open(os.path.join(ROOT, "app", "settings.py"), encoding="utf-8").read()
    return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True, text=True).stdout


def selected(paths):
    keep = re.compile("|".join(f"(?:{p})" for p in KEEP))
    never = re.compile("|".join(NEVER))
    return sorted(p for p in paths if keep.fullmatch(p) and not never.search(p))


def files():
    return selected(git("ls-files", "-z").split("\0"))


def changed(paths):
    """The files of the archive that differ from HEAD, staged or not."""
    out = git("status", "--porcelain", "-z", "--", *paths)
    return sorted({entry[3:] for entry in out.split("\0") if entry})


def build(out_dir):
    paths = files()
    dirty = changed(paths)
    if dirty:
        raise SystemExit("not built: changed and not committed: " + ", ".join(dirty))
    stamp = time.gmtime(int(git("log", "-1", "--format=%ct").strip()))[:6]
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, f"{FOLDER}-{version()}.zip")
    tmp = target + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in paths:
            data = subprocess.run(["git", "-C", ROOT, "show", f"HEAD:{path}"], check=True,
                                  capture_output=True).stdout
            info = zipfile.ZipInfo(f"{FOLDER}/{path}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            info.create_system = 3          # Unix, so that the mode is kept
            z.writestr(info, data)
    os.replace(tmp, target)
    return target, paths


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--list", action="store_true", help="list the files, build nothing")
    p.add_argument("--out", default=os.path.join(ROOT, "dist"), help="folder of the archive (default dist/)")
    a = p.parse_args(argv)
    if a.list:
        for path in files():
            print(f"{FOLDER}/{path}")
        return 0
    target, paths = build(a.out)
    digest = hashlib.sha256(open(target, "rb").read()).hexdigest()
    print(f"{target}: {len(paths)} files, {os.path.getsize(target)} bytes, "
          f"commit {git('rev-parse', '--short', 'HEAD').strip()}")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
