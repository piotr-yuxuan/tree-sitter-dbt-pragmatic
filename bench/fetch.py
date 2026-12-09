#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Shallow-clone each project of a corpus list at its commit.

Usage: bench/fetch DIR [TSV]   (TSV: bench/corpus.tsv by default)

Each project goes to DIR/OWNER__REPO: `git init`, then `git fetch --depth 1`
of its commit from GitHub, checked out detached; hooks off, no submodules.
A project already at its commit is left as it is.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects

# No prompt, no hook, no submodule, whatever the user's configuration says.
GIT = [shutil.which("git") or "git", "-c", "core.hooksPath=/dev/null",
       "-c", "submodule.recurse=false", "-c", "advice.detachedHead=false"]


def main() -> int:
    """Fetch every project; return the exit status."""
    arguments = sys.argv[1:]
    if len(arguments) not in (1, 2):
        sys.exit(__doc__)
    corpus = Path(arguments[0])
    tsv = Path(arguments[1]) if arguments[1:] else Path(__file__).parent / "corpus.tsv"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    for project, commit in projects.read(tsv):
        root = corpus / projects.folder(project)
        head = subprocess.run([*GIT, "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, env=env, check=False)
        if head.returncode == 0 and head.stdout.strip() == commit:
            sys.stdout.write(f"{project}: at {commit[:12]}\n")
            continue
        root.mkdir(parents=True, exist_ok=True)
        for args in (["init", "-q"],
                     ["fetch", "-q", "--depth", "1", "--no-recurse-submodules",
                      f"https://github.com/{project}.git", commit],
                     ["checkout", "-q", "--detach", "FETCH_HEAD"]):
            command = [*GIT, "-C", str(root), *args]
            subprocess.run(command, env=env, check=True, timeout=600)
        sys.stdout.write(f"{project}: fetched {commit[:12]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
