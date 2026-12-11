# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""ci/release.py: the version that CD releases, as plan 024 defines it.

Run: python3 -I -m unittest discover -s ci

Each test makes its own git repository in a scratch folder, with the
identity tests@example.invalid given by the environment, a scratch HOME and
no global or system git configuration.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "release.py"
PARSERS = ("standard", "snowflake", "plain", "snowflake-plain")


class Release(unittest.TestCase):
    """The version every tree-sitter.json names, printed when no tag has it."""

    def setUp(self) -> None:
        """Make a repository whose five tree-sitter.json name 1.2.3, committed."""
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "repository"
        home = Path(scratch.name) / "home"
        home.mkdir()
        identity = {f"GIT_{who}_{what}": value
                    for who in ("AUTHOR", "COMMITTER")
                    for what, value in (("NAME", "tests"),
                                        ("EMAIL", "tests@example.invalid"))}
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    **identity}
        self.root.mkdir()
        self.git("init", "-q")
        grammars = [{"name": p, "path": p} for p in PARSERS]
        self.write("tree-sitter.json", "1.2.3", grammars)
        for parser in PARSERS:
            self.write(f"{parser}/tree-sitter.json", "1.2.3", [{"path": "."}])
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Start")

    def git(self, *arguments: str) -> None:
        """Run git in the scratch repository."""
        subprocess.run(["git", *arguments], cwd=self.root, env=self.env, check=True,
                       capture_output=True, timeout=60)

    def write(self, name: str, version: str, grammars: list[dict]) -> None:
        """Write the tree-sitter.json NAME, naming VERSION and GRAMMARS."""
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        content = {"grammars": grammars, "metadata": {"version": version}}
        path.write_text(json.dumps(content))

    def release(self) -> subprocess.CompletedProcess[str]:
        """Run ci/release.py from the scratch repository's root."""
        return subprocess.run([sys.executable, "-I", str(SCRIPT)], cwd=self.root,
                              env=self.env, capture_output=True, text=True,
                              check=False, timeout=60)

    def test_version_untagged(self) -> None:
        """No tag has the version: it is printed, and the run succeeds."""
        done = self.release()
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (0, "1.2.3\n", ""))

    def test_version_tagged(self) -> None:
        """A tag has the version: nothing is printed, and the run succeeds."""
        self.git("tag", "1.2.3")
        done = self.release()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_versions_disagree(self) -> None:
        """One parser names another version: the run fails and names its file."""
        self.write("plain/tree-sitter.json", "1.2.4", [{"path": "."}])
        done = self.release()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("plain/tree-sitter.json: 1.2.4", done.stderr)

    def test_version_not_x_y_z(self) -> None:
        """A version that is not X.Y.Z, as v1.2.3, fails even when all agree."""
        grammars = [{"name": p, "path": p} for p in PARSERS]
        self.write("tree-sitter.json", "v1.2.3", grammars)
        for parser in PARSERS:
            self.write(f"{parser}/tree-sitter.json", "v1.2.3", [{"path": "."}])
        done = self.release()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("tree-sitter.json: v1.2.3", done.stderr)


if __name__ == "__main__":
    unittest.main()
