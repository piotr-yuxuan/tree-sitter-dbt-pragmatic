#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Print the version that CD releases, if no tag has it yet.

Usage: ci/release.py   (from the repository's root)

The version is metadata.version of tree-sitter.json, which the folder of
each grammar it lists repeats. When they disagree, or one is not X.Y.Z,
each file and its version go to standard error and the exit status is 1.
When `git tag --list VERSION` finds the version, nothing is printed; else
the version is.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path("tree-sitter.json")
# A tag, as 0.1.0 is: no `v`.
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


def main() -> int:
    """Print the untagged version, or nothing; return 1 when the versions disagree."""
    grammars = json.loads(ROOT.read_text(encoding="utf-8"))["grammars"]
    files = [ROOT, *(Path(grammar["path"]) / ROOT.name for grammar in grammars)]
    versions = {path: json.loads(path.read_text(encoding="utf-8"))["metadata"]
                ["version"] for path in files}
    if len(set(versions.values())) != 1 or not VERSION.fullmatch(str(versions[ROOT])):
        sys.stderr.writelines(f"{path}: {v}\n" for path, v in versions.items())
        return 1
    git = shutil.which("git") or "git"
    tags = subprocess.run([git, "tag", "--list", versions[ROOT]], capture_output=True,
                          text=True, check=True, timeout=60).stdout
    if not tags.strip():
        sys.stdout.write(f"{versions[ROOT]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
