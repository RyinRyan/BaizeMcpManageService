#!/usr/bin/env python3
"""Archive the git-tracked files of this repository into a versioned zip under dist/.

The archive holds the tracked files at their current working-tree content, uncommitted changes
included, with the line endings the repository stores (a packaging machine's core.autocrlf is
ignored) so a package built on Windows deploys to Linux. Untracked and ignored files (.venv,
__pycache__, .env, dist/) never enter it, and the files sit at the archive root without an
enclosing folder. Pass --rev to archive a commit or tag instead.

Usage: python pack.py [-o FILE] [--prefix NAME] [--rev TREE-ISH]
"""

import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


class Package(NamedTuple):
    """Where the archive was written and which revision it holds."""

    output: Path
    tree: str
    base: str
    label: str
    dirty: bool


def git(root, *args, check=True, config=()) -> str:
    """Run a git command in ``root`` and return its stdout without the trailing newline."""
    settings = [item for pair in config for item in ("-c", f"{pair[0]}={pair[1]}")]
    result = subprocess.run(
        ["git", *settings, *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if check and result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"git {' '.join(args)} failed")
    return result.stdout.strip()


def snapshot(root, rev) -> tuple[str, str, bool]:
    """Return ``(tree-ish to archive, revision naming it, dirty)``.

    With ``rev`` the answer is that commit. Otherwise the tree comes from ``git stash create``: a
    throwaway commit of the tracked files as they are on disk that changes neither the working
    tree nor the stash list, and is empty when the tree is clean. A snapshot whose tree equals
    HEAD's tree counts as clean as well.
    """
    git(root, "rev-parse", "--git-dir")  # fails with git's own message outside a repository
    head = git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if rev:
        commit = git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
        if not commit:
            raise RuntimeError(f"unknown revision {rev!r}")
        return commit, commit, False
    if not head:
        raise RuntimeError("the repository has no commits to archive")
    created = git(root, "stash", "create")
    if created and git(root, "rev-parse", f"{created}^{{tree}}") != git(root, "rev-parse", "HEAD^{tree}"):
        return created, head, True
    return head, head, False


def version(root, commit, dirty) -> str:
    """A filesystem-safe ``git describe`` of ``commit``, marked ``-dirty`` for uncommitted changes."""
    described = git(root, "describe", "--tags", "--always", commit)
    return UNSAFE.sub("-", described) + ("-dirty" if dirty else "")


def pack(output=None, prefix=None, rev=None, root=ROOT) -> Package:
    """Write the archive and describe it in a ``Package``.

    ``output`` defaults to ``dist/<repository>-<timestamp>.zip``; a relative path is taken from the
    repository root. Files sit at the archive root unless ``prefix`` names a folder to put them in.
    """
    root = Path(root).resolve()
    tree, base, dirty = snapshot(root, rev)
    label = version(root, base, dirty)
    name = UNSAFE.sub("-", root.name)
    if output is None:
        timestamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d%H%M%S")
        output = root / "dist" / f"{name}-{timestamp}.zip"
    output = Path(output)
    output = output if output.is_absolute() else root / output
    prefix = prefix or ""
    output.parent.mkdir(parents=True, exist_ok=True)
    # git archive converts line endings like a checkout; pin the machine-independent settings so the
    # package holds what the repository stores instead of what the packaging machine would check out.
    git(
        root,
        "archive",
        "--format=zip",
        f"--prefix={prefix}",
        f"--output={output}",
        tree,
        config=(("core.autocrlf", "false"), ("core.eol", "lf")),
    )
    return Package(output.resolve(), tree, base, label, dirty)


def untracked(root) -> list[str]:
    """Paths that are neither tracked nor ignored; they are left out of a working-tree archive."""
    listed = git(root, "ls-files", "--others", "--exclude-standard", config=(("core.quotepath", "false"),))
    return listed.splitlines() if listed else []


def report(package, left_out=()) -> None:
    """Print what was written: path, version, revision, file count, sizes and SHA-256."""
    with zipfile.ZipFile(package.output) as archive:
        files = [entry for entry in archive.infolist() if not entry.is_dir()]
    unpacked = sum(entry.file_size for entry in files)
    revision = (
        f"{package.base[:12]} plus uncommitted changes of tracked files (snapshot {package.tree[:12]})"
        if package.dirty
        else f"{package.tree[:12]} (commit)"
    )
    print(f"Archive: {package.output}")
    print(f"Version: {package.label}")
    print(f"Revision: {revision}")
    print(
        f"Files: {len(files)}, {unpacked / 1024:.0f} KiB unpacked, "
        f"{package.output.stat().st_size / 1024:.0f} KiB packed"
    )
    if left_out:
        shown = ", ".join(left_out[:5]) + (f" and {len(left_out) - 5} more" if len(left_out) > 5 else "")
        print(f"Untracked: {len(left_out)} file(s) left out, git add them to pack: {shown}")
    print(f"SHA-256: {hashlib.sha256(package.output.read_bytes()).hexdigest()}")


def main(argv=None, root=ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "-o",
        "--output",
        help="zip file to write; a relative path is taken from the repository root "
        "(default: dist/<repository>-<timestamp>.zip)",
    )
    parser.add_argument(
        "--prefix",
        help="optional folder to put the files in inside the archive, e.g. --prefix=app/ "
        "(default: files sit at the archive root)",
    )
    parser.add_argument("--rev", help="archive this commit or tag instead of the tracked working tree")
    args = parser.parse_args(argv)
    try:
        package = pack(args.output, args.prefix, args.rev, root)
        left_out = [] if args.rev else untracked(Path(root).resolve())
    except RuntimeError as exc:
        sys.exit(f"pack: {exc}")
    report(package, left_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
