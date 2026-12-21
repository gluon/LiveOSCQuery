#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Takes the frames of the PRISM OSCQuery specification from a clone of libossia PRISM.

    python tests/spec/update_frames.py <clone of libossia PRISM> [<tag or commit>]

Replaces tests/spec/frames/ with spec/frames of that commit (a tag
spec/vX.Y.Z, or any commit; HEAD of the clone by default), and writes
beside it:

- SPEC: the repository, the version of the specification, the commit, and
  the tag when the commit was asked by its tag;
- SHA256SUMS: one line per file of frames/, as `shasum -a 256` writes them,
  so that `shasum -a 256 -c SHA256SUMS` run in tests/spec checks the copy.

Nothing is fetched: the clone is read as it is, through git, and only what
that commit holds is copied, whatever the state of its working tree.
known_gaps.json is not touched: run the tests, then bring it up to date.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

REPOSITORY = "https://gitlab.prism.cnrs.fr/labo/outils/libossia"
SOURCE = "spec/frames"
HERE = Path(__file__).resolve().parent


def git(clone: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(clone), *args], capture_output=True)
    if done.returncode != 0:
        sys.exit(f"git {' '.join(args)}: {done.stderr.decode().strip()}")
    return done.stdout


def main(argv: list[str], here: Path = HERE) -> None:
    """`here`: the folder that receives frames/, SPEC and SHA256SUMS."""
    if len(argv) not in (2, 3):
        sys.exit(__doc__)
    clone, asked = Path(argv[1]), argv[2] if len(argv) == 3 else "HEAD"
    commit = git(clone, "rev-parse", "--verify", f"{asked}^{{commit}}").decode().strip()
    version = git(clone, "show", f"{commit}:spec/VERSION").decode().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        sys.exit(f"spec/VERSION of {commit} is not a version: {version!r}")
    tag = "none"
    if asked.startswith("spec/v"):
        if asked != f"spec/v{version}":
            sys.exit(f"the tag {asked} holds the version {version}")
        if git(clone, "rev-parse", "--verify", f"refs/tags/{asked}^{{commit}}").decode().strip() != commit:
            sys.exit(f"{asked} is not a tag of this clone")
        tag = asked

    archive = tarfile.open(fileobj=io.BytesIO(git(clone, "archive", "--format=tar", commit, SOURCE)))
    fresh = here / "frames.new"
    shutil.rmtree(fresh, ignore_errors=True)
    for member in archive.getmembers():
        if member.isdir() or not member.name.startswith(SOURCE + "/"):
            continue
        relative = Path(member.name[len(SOURCE) + 1:])
        if ".." in relative.parts:
            continue
        if not member.isfile():
            sys.exit(f"{member.name} is not a plain file")
        target = fresh / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.extractfile(member).read())
    if not any(fresh.glob("*/*.json")):
        sys.exit(f"{commit} has no frame under {SOURCE}")

    frames = here / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    fresh.rename(frames)
    files = sorted(p for p in frames.rglob("*") if p.is_file())
    (here / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(here).as_posix()}\n" for p in files))
    (here / "SPEC").write_text(
        "PRISM OSCQuery specification: the frames this folder replays, copied from\n\n"
        f"repository: {REPOSITORY}\npath: {SOURCE}\nversion: {version}\ncommit: {commit}\ntag: {tag}\n")
    print(f"{len(files)} files of {SOURCE} at {commit[:12]} (version {version}, tag {tag})")


if __name__ == "__main__":
    main(sys.argv)
