"""pack.py archives exactly the git-tracked files, independent of the packaging machine."""
import contextlib
import hashlib
import io
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pack

GIT = shutil.which("git")


def git(root, *args):
    subprocess.run([GIT, "-C", str(root), *args], check=True, capture_output=True)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def entries(archive):
    """Return ``(prefix, names)`` of ``archive``, deriving the prefix from a known root file."""
    with zipfile.ZipFile(archive) as zipped:
        names = zipped.namelist()
    anchor = next(name for name in names if name.endswith("/.gitignore") or name == ".gitignore")
    return anchor[:-len(".gitignore")], names


def content(archive, name):
    prefix, _ = entries(archive)
    with zipfile.ZipFile(archive) as zipped:
        return zipped.read(prefix + name)


@unittest.skipUnless(GIT, "requires git")
class PackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # Keep the developer's git configuration out of the throwaway repository, and never let
        # repository discovery climb above the temporary directory.
        empty_config = Path(self.temp.name) / "empty.gitconfig"
        empty_config.write_bytes(b"")
        environment = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(empty_config), "GIT_CONFIG_NOSYSTEM": "1",
                                              "GIT_TERMINAL_PROMPT": "0", "GIT_CEILING_DIRECTORIES": self.temp.name})
        environment.start()
        self.addCleanup(environment.stop)
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            os.environ.pop(key, None)
        self.repo = Path(self.temp.name) / "demo repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.name", "Pack Tests")
        git(self.repo, "config", "user.email", "pack@example.invalid")
        write(self.repo / ".gitignore", b".venv/\n__pycache__/\ndist/\n")
        write(self.repo / "app.sh", b"#!/bin/sh\nexit 0\n")
        write(self.repo / "src/keep.py", b"print('kept')\n")
        write(self.repo / "src/main.py", b"VALUE = 1\n")
        write(self.repo / "old.txt", b"gone later\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")
        git(self.repo, "tag", "v1.0")
        # Check the repository out the way a Windows machine with core.autocrlf=true does: CRLF on
        # disk, LF in the repository, and a clean status.
        git(self.repo, "config", "core.autocrlf", "true")
        git(self.repo, "rm", "--cached", "-r", "-q", ".")
        git(self.repo, "reset", "--hard", "-q")
        self.assertEqual((self.repo / "src/keep.py").read_bytes(), b"print('kept')\r\n")

    def change_working_tree(self):
        write(self.repo / "src/main.py", b"VALUE = 2\n")          # unstaged modification
        write(self.repo / "new.txt", b"staged\n")
        git(self.repo, "add", "new.txt")                            # staged new file
        (self.repo / "old.txt").unlink()                            # deleted tracked file
        write(self.repo / "notes.txt", b"untracked\n")              # never tracked
        write(self.repo / ".venv/lib/x.py", b"ignored\n")           # ignored
        write(self.repo / "__pycache__/x.pyc", b"\x00\x01")         # ignored
        write(self.repo / "dist/old.zip", b"PK\x05\x06")            # ignored

    def test_packs_tracked_working_tree_only(self):
        self.change_working_tree()
        package = pack.pack(root=self.repo)
        self.assertTrue(package.dirty)
        self.assertEqual(package.label, "v1.0-dirty")
        self.assertEqual(package.output.parent, self.repo.resolve() / "dist")
        self.assertRegex(package.output.name, r"^demo-repo-\d{14}\.zip$")
        prefix, names = entries(package.output)
        self.assertEqual(prefix, "")                       # the code itself, no enclosing folder
        self.assertIn(".gitignore", names)
        self.assertIn("src/main.py", names)
        self.assertEqual(content(package.output, "src/main.py"), b"VALUE = 2\n")
        self.assertEqual(content(package.output, "new.txt"), b"staged\n")
        for name in ("notes.txt", ".venv/lib/x.py", "__pycache__/x.pyc", "dist/old.zip", "old.txt"):
            self.assertNotIn(prefix + name, names, name)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            pack.report(package, pack.untracked(self.repo))
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[2],
                         f"Revision: {package.base[:12]} plus uncommitted changes of tracked files "
                         f"(snapshot {package.tree[:12]})")
        self.assertEqual(lines[4], "Untracked: 1 file(s) left out, git add them to pack: notes.txt")
        self.assertTrue(lines[5].startswith("SHA-256: "), lines[5])

    def test_archive_keeps_repository_line_endings(self):
        self.change_working_tree()
        package = pack.pack(root=self.repo)
        self.assertEqual(content(package.output, "src/keep.py"), b"print('kept')\n")
        self.assertEqual(content(package.output, "app.sh"), b"#!/bin/sh\nexit 0\n")

    def test_rev_archives_the_commit_only(self):
        self.change_working_tree()
        package = pack.pack(rev="v1.0", root=self.repo)
        self.assertEqual((package.label, package.dirty), ("v1.0", False))
        self.assertRegex(package.output.name, r"^demo-repo-\d{14}\.zip$")
        self.assertEqual(content(package.output, "src/main.py"), b"VALUE = 1\n")
        self.assertIn("old.txt", entries(package.output)[1])
        self.assertNotIn("new.txt", entries(package.output)[1])
        with self.assertRaisesRegex(RuntimeError, "unknown revision"):
            pack.pack(rev="no-such-rev", root=self.repo)

    def test_clean_tree_output_and_report(self):
        package = pack.pack(root=self.repo)
        self.assertEqual((package.label, package.dirty), ("v1.0", False))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = pack.main(["-o", "custom.zip", "--rev", "HEAD"], root=self.repo)
            pack.main(["-o", "wrapped.zip", "--prefix=app/", "--rev", "HEAD"], root=self.repo)
        self.assertEqual(code, 0)
        archive = (self.repo / "custom.zip").resolve()
        self.assertTrue(archive.is_file())
        self.assertEqual(entries(archive)[0], "")
        self.assertIn("app.sh", entries(archive)[1])
        wrapped = (self.repo / "wrapped.zip").resolve()
        self.assertEqual(entries(wrapped)[0], "app/")
        self.assertIn("app/.gitignore", entries(wrapped)[1])
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[0], f"Archive: {archive}")
        self.assertEqual(lines[1], "Version: v1.0")
        self.assertEqual(lines[2], f"Revision: {package.tree[:12]} (commit)")
        self.assertTrue(lines[3].startswith("Files: 5, "), lines[3])
        self.assertEqual(lines[4], f"SHA-256: {hashlib.sha256(archive.read_bytes()).hexdigest()}")
        self.assertEqual(lines[5], f"Archive: {wrapped}")

    def test_fails_clearly_outside_a_repository_or_without_commits(self):
        empty = Path(self.temp.name) / "empty"
        empty.mkdir()
        script = empty / "pack.py"
        shutil.copyfile(pack.__file__, script)
        result = subprocess.run([sys.executable, str(script)], cwd=empty, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"^pack: .*not a git repository")
        git(empty, "init", "-q")
        with self.assertRaisesRegex(RuntimeError, "no commits"):
            pack.pack(root=empty)


if __name__ == "__main__":
    unittest.main()
