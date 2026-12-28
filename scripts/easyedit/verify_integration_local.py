#!/usr/bin/env python3
"""Test the migration patch using a temporary, synthetic publication."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import draft_review
import generate
import prepare_integration
import promote
import verify_published

BASE = "https://raw.githubusercontent.com/AxolotlBucketLabs/BedrockData/easyedit-v3.1"


def git(directory: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(directory), *args], stderr=subprocess.PIPE)


def verify(plugin: Path, source: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="easyedit-integration-") as temp:
        root = Path(temp)
        review = draft_review.draft(source)
        review["referenceReview"].update(reviewed=True, notes="Synthetic integration test only")
        review.update(reviewer="synthetic fixture", scope="Local patch test only",
                      limitations=["No retail verification or public publication"])
        approval = root / "fixture-approval.json"
        approval.write_text(json.dumps(review), encoding="utf-8")
        published = root / "published"
        provenance = generate.build(source, published, BASE, allow_unverified=True, approval=review)
        promote.attach_reports(source, published, provenance)
        (published / ".gitattributes").write_text("* -text\n", encoding="utf-8", newline="\n")
        git(published, "init", "--initial-branch=easyedit-v3.1")
        git(published, "config", "core.autocrlf", "false")
        git(published, "config", "user.name", "Local fixture")
        git(published, "config", "user.email", "fixture@example.invalid")
        git(published, "add", "--all")
        git(published, "commit", "-m", "Local test export")
        commit = git(published, "rev-parse", "HEAD").decode().strip()
        real_git = prepare_integration.git

        def local_git(directory, *args):
            if args and args[0] == "ls-remote":
                return (commit + "\trefs/heads/easyedit-v3.1\n").encode()
            return real_git(directory, *args)

        def local_fetch(url, *args, **kwargs):
            if not url.startswith(BASE + "/"):
                raise ValueError("Unexpected test URL")
            return (published / url.removeprefix(BASE + "/")).read_bytes()

        output = root / "migration.patch"
        with patch.object(prepare_integration, "git", local_git), patch.object(verify_published, "fetch", local_fetch):
            prepare_integration.prepare(plugin, published, source, approval, output)
        migration = output.read_bytes()
        if b"diff --git a/README.md b/README.md" not in migration or \
                b"https://github.com/AxolotlBucketLabs/BedrockData/tree/easyedit-v3.1" not in migration:
            raise ValueError("Migration does not update the plugin README")
        clean = root / "clean"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", str(plugin), str(clean)], check=True)
        git(clean, "apply", "--check", str(output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    try:
        verify(args.plugin.resolve(), args.source.resolve())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Local integration check failed: {error}\n")
    print("The migration patch applies to the clean pinned plugin using a synthetic local export.")


if __name__ == "__main__":
    main()
