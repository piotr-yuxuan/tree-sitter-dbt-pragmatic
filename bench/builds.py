# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Parsers built for a comparison: the reference ref-5, generated under build/.

bench/ref-5 holds the commit that step 5 of plan 019 froze as the
reference of steps 6 and 7; its parsers are extracted from that commit and
generated under build/ref-5/COMMIT/, once.
"""

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN = ROOT / "bench" / "ref-5"


def generate(folder: Path) -> None:
    """Generate the parser of FOLDER, as `make generate` does."""
    tool = shutil.which("tree-sitter") or "tree-sitter"
    subprocess.run([tool, "generate", "--abi=15"], cwd=folder, check=True, timeout=900)


def reference(parser: str) -> Path | None:
    """Return the folder of PARSER as ref-5 built it, or None before step 5."""
    if not PIN.exists():
        return None
    commit = PIN.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        message = f"{PIN}: not a commit"
        raise SystemExit(message)
    target = ROOT / "build" / "ref-5" / commit[:12]
    folder = target / parser
    if not (folder / "src" / "parser.c").is_file():
        target.mkdir(parents=True, exist_ok=True)
        git = shutil.which("git") or "git"
        command = [git, "-C", str(ROOT), "archive", commit, "common", parser]
        archive = subprocess.run(command, check=True, capture_output=True,
                                 timeout=120).stdout
        subprocess.run([shutil.which("tar") or "tar", "-x", "-C", str(target)],
                       input=archive, check=True, timeout=120)
        generate(folder)
    return folder
