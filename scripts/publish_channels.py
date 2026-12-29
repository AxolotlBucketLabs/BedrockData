#!/usr/bin/env python3
"""Publish changed channel trees without rewriting their Git history."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def git(repository: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and result.returncode:
        print(result.stderr, file=sys.stderr, end="")
        result.check_returncode()
    return result


def publish_channel(source: Path, remote: str, channel: str) -> bool:
    branch = f"latest-{channel}"
    with tempfile.TemporaryDirectory(prefix="bedrockdata-publish-") as directory:
        repository = Path(directory)
        git(repository, "init", f"--initial-branch={branch}")
        git(repository, "config", "user.name", "github-actions[bot]")
        git(repository, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        git(repository, "config", "core.autocrlf", "false")
        git(repository, "remote", "add", "origin", remote)
        shutil.copytree(source / "catalog", repository / "catalog")
        shutil.copy2(source / ".gitattributes", repository / ".gitattributes")
        shutil.copytree(source / "data" / "versions" / channel, repository / "data" / "versions" / channel)
        git(repository, "add", "--all")
        tree = git(repository, "write-tree").stdout.strip()

        exists = git(repository, "ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{branch}", check=False)
        if exists.returncode not in (0, 2):
            exists.check_returncode()
        parent = None
        if exists.returncode == 0:
            git(repository, "fetch", "--no-tags", "--depth=1", "origin", f"refs/heads/{branch}")
            parent = git(repository, "rev-parse", "FETCH_HEAD").stdout.strip()
            previous_tree = git(repository, "rev-parse", "FETCH_HEAD^{tree}").stdout.strip()
            if tree == previous_tree:
                print(f"{branch} is unchanged")
                return False

        arguments = ["commit-tree", tree]
        if parent is not None:
            arguments.extend(["-p", parent])
        arguments.extend(["-m", f"Update {branch} Bedrock data"])
        commit = git(repository, *arguments).stdout.strip()
        # A normal push rejects a concurrent update instead of overwriting it.
        git(repository, "push", "origin", f"{commit}:refs/heads/{branch}")
        print(f"Updated {branch}")
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--remote", required=True)
    args = parser.parse_args()
    for channel in ("stable", "preview"):
        publish_channel(args.source, args.remote, channel)


if __name__ == "__main__":
    main()
