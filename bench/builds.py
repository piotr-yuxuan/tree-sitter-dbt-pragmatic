# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Parsers built for a comparison: the reference ref-5, generated under build/.

bench/ref-5 holds the commit that step 5 of plan 019 froze as the
reference of steps 6 and 7; its parsers are extracted from that commit and
generated under build/ref-5/COMMIT/, once.
"""

import json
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


def variant(name: str, options: dict) -> Path:
    """Return the folder of a parser built with OPTIONS under build/variants/NAME/.

    Its grammar.js calls common/grammar.js with OPTIONS, as a parser's folder
    does; it is generated again whenever OPTIONS or the common sources change.
    """
    folder = ROOT / "build" / "variants" / name
    (folder / "src").mkdir(parents=True, exist_ok=True)
    common = json.dumps(str(ROOT / "common" / "grammar.js"))
    grammar = f"module.exports = require({common})({json.dumps(options)});\n"
    sources = [ROOT / "common" / "grammar.js", ROOT / "common" / "scanner.h"]
    parser = folder / "src" / "parser.c"
    stale = (not parser.exists() or (folder / "grammar.js").read_text() != grammar
             or any(s.stat().st_mtime > parser.stat().st_mtime for s in sources))
    if stale:
        (folder / "grammar.js").write_text(grammar)
        snowflake = options["family"] == "snowflake"
        name = "dbt_pragmatic" + ("_snowflake" if snowflake else "") + (
            "" if options["jinja"] else "_plain")
        (folder / "src" / "scanner.c").write_text(
            f"#define LANGUAGE {name}\n#define JINJA {int(options['jinja'])}\n"
            f"#define NESTED_COMMENTS {int(not snowflake)}\n"
            f"#define SNOWFLAKE {int(snowflake)}\n#include \"scanner.h\"\n")
        link = folder / "src" / "scanner.h"
        link.unlink(missing_ok=True)
        link.symlink_to(ROOT / "common" / "scanner.h")
        generate(folder)
    return folder
