# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Check the common schema LiveOSCQuery serves against the schema of the DAW
servers (prism-daw-oscquery, REAPER's server), with that repository's own
checker, bench/common/schema_check.py, at a given tag.

The tree is served by app/server.py's LiveServer from the fake set of
tests/test_schema.py (two tracks with a send and an EQ Eight, a main track):
nothing is opened, no port, no network. `/live` is left to the checker when
the schema lists it in `daw_subtrees` (schema 1.1.0 and later), and taken
out before the check otherwise. The tree is checked three times: every guid stored, no guid stored yet, and the setting
`track_guid` off. docs/checks/schema-daw.md has the result and reads it.

    .venv/bin/python tools/schema_vs_daw.py ~/path/to/prism-daw-oscquery reaper/v1.2.1
"""

import asyncio
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = (("every guid stored", {"stored": ("guid-1", "guid-2")}),
         ("no guid stored yet", {}),
         ("track_guid off", {"track_guid": False}))


def checker(repository, ref):
    """prism-daw-oscquery's checker and schema at `ref`, read from git, not
    from its working tree."""
    data = subprocess.run(["git", "-C", repository, "archive", ref, "schema/schema.json",
                           "bench/common/schema_check.py"], check=True, capture_output=True).stdout
    commit = subprocess.run(["git", "-C", repository, "rev-parse", "--short", ref + "^{commit}"],
                            check=True, capture_output=True, text=True).stdout.strip()
    folder = tempfile.mkdtemp(prefix="schema-daw-")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(folder, filter="data")
    sys.path.insert(0, os.path.join(folder, "bench", "common"))
    import schema_check
    schema = schema_check.load_schema(os.path.join(folder, "schema", "schema.json"))
    return schema_check.Checker(schema), schema["version"], commit, "live" in schema.get("daw_subtrees", ())


def served(keep_live, **kwargs):
    """The tree LiveOSCQuery serves at `/`, `/live` taken out unless kept."""
    sys.path.insert(0, ROOT)
    from tests.test_schema import Set
    s = Set(**kwargs)
    tree = json.loads(asyncio.run(s.server._container("/")))
    if not keep_live:
        tree["CONTENTS"].pop("live")
    return tree


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    check, version, commit, keep_live = checker(os.path.expanduser(argv[0]), argv[1])
    print(f"prism-daw-oscquery {argv[1]} ({commit}), schema {version}, "
          + ("/live left to the checker" if keep_live else "/live taken out before the check"))
    found = 0
    for label, kwargs in CASES:
        problems, counts = check.check(served(keep_live, **kwargs), limit=500)
        found += counts["problems"]
        skipped = f", {counts['daw_subtrees']} DAW subtree skipped" if "daw_subtrees" in counts else ""
        print(f"{label}: {counts['leaves']} leaves, {counts['containers']} containers, "
              f"{counts['problems']} differences{skipped}")
        for p in problems:
            print("  " + p)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
