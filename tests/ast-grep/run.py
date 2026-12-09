#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Check that ast-grep loads each parser of dist/VERSION/ and matches with it.

Run from anywhere after `make dist`; exits non-zero on the first failure.
ast-grep takes a custom language's name as a file type, which must be
letters and digits: `dbtpragmatic` names `dbt_pragmatic`.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Folder, C symbol of the language, name for ast-grep.
PARSERS = [
    ("standard", "tree_sitter_dbt_pragmatic", "dbtpragmatic"),
    ("snowflake", "tree_sitter_dbt_pragmatic_snowflake", "dbtpragmaticsnowflake"),
]
MODEL = "select a from {{ ref('orders') }} join {{ source('raw', 'c') }} on x = y\n"


def main() -> int:
    """Check every parser; return the exit status."""
    version = json.loads((ROOT / "tree-sitter.json").read_text())["metadata"]["version"]
    for folder, symbol, name in PARSERS:
        kebab = "dbt-pragmatic" if folder == "standard" else f"dbt-pragmatic-{folder}"
        library = ROOT / "dist" / version / f"libtree-sitter-{kebab}.so"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "sgconfig.yml").write_text(
                "customLanguages:\n"
                f"  {name}:\n"
                f"    libraryPath: {json.dumps(str(library))}\n"
                "    extensions: [sql]\n"
                f"    languageSymbol: {symbol}\n"
                "    expandoChar: µ\n",
            )
            (work / "m.sql").write_text(MODEL)
            command = [shutil.which("ast-grep") or "ast-grep", "run",
                       "--custom-languages", "allow", "--lang", name,
                       "--pattern", "{{ ref($A) }}", "--json=compact", "m.sql"]
            out = subprocess.run(command, cwd=work, capture_output=True, text=True,
                                 check=True, timeout=60)
            found = [m["metaVariables"]["single"]["A"]["text"]
                     for m in json.loads(out.stdout)]
            if found != ["'orders'"]:
                sys.stderr.write(f"{folder}: {{{{ ref($A) }}}} matched {found}\n")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
