"""Check the common schema LiveOSCQuery serves against the schema of the DAW
servers (prism-daw-oscquery, REAPER's server), with that repository's own
checker, bench/common/schema_check.py, at a given tag.

The tree is served by app/server.py's LiveServer from the fake set of
tests/test_schema.py (two tracks with a send and an EQ Eight, a main track):
nothing is opened, no port, no network. `/live` is left out; what is left is
checked three times: every guid stored, no guid stored yet, and the setting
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
    return schema_check.Checker(schema), schema["version"], commit


def served(**kwargs):
    """The tree LiveOSCQuery serves at `/`, without `/live`."""
    sys.path.insert(0, ROOT)
    from tests.test_schema import Set
    s = Set(**kwargs)
    tree = json.loads(asyncio.run(s.server._container("/")))
    tree["CONTENTS"].pop("live")
    return tree


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    check, version, commit = checker(os.path.expanduser(argv[0]), argv[1])
    print(f"prism-daw-oscquery {argv[1]} ({commit}), schema {version}")
    found = 0
    for label, kwargs in CASES:
        problems, counts = check.check(served(**kwargs), limit=500)
        found += counts["problems"]
        print(f"{label}: {counts['leaves']} leaves, {counts['containers']} containers, "
              f"{counts['problems']} differences")
        for p in problems:
            print("  " + p)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
