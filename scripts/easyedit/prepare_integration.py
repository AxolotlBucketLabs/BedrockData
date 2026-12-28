#!/usr/bin/env python3
"""Prepare an EasyEdit migration patch after a reviewed export is published."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from generate import FILES
from promote import PATCHES, ROOT, verify_approval
from verify_published import verify

REPOSITORY = "https://github.com/AxolotlBucketLabs/BedrockData.git"
BRANCH = "easyedit-v3.1"
INDEX_URL = f"https://raw.githubusercontent.com/AxolotlBucketLabs/BedrockData/{BRANCH}/dataRepo.json"


def git(directory: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(directory), *args], stderr=subprocess.PIPE)


def prepare(plugin: Path, published: Path, source: Path, approval_path: Path, output: Path) -> None:
    approval = verify_approval(source, approval_path)
    metadata = json.loads((source / "source.json").read_text(encoding="utf-8"))
    if git(plugin, "rev-parse", "HEAD").decode().strip() != metadata["sourceLock"]["targets"]["easyEdit"]:
        raise ValueError("Plugin checkout does not match the reviewed target")
    commit = git(published, "rev-parse", "HEAD").decode().strip()
    remote = git(published, "ls-remote", REPOSITORY, f"refs/heads/{BRANCH}").decode().split()
    if not remote or remote[0] != commit:
        raise ValueError("Export checkout must match the published branch head")
    provenance = json.loads(git(published, "show", "HEAD:provenance.json"))
    if provenance.get("review") != approval or provenance.get("source") != metadata:
        raise ValueError("Published provenance does not match the reviewed candidate")
    index = json.loads(git(published, "show", "HEAD:dataRepo.json"))
    for name in FILES:
        data = git(published, "show", f"HEAD:{name}")
        if hashlib.sha256(data).hexdigest() != provenance["outputSha256"][name] or \
                provenance["outputSha256"][name] != metadata["files"][name]:
            raise ValueError(f"Published file checksum mismatch for {name}")
    if index["latest"]["state-version"] != metadata["stateVersionInt"]:
        raise ValueError("Published latest version does not match the candidate")
    base = INDEX_URL.rsplit("/", 1)[0] + "/"
    for key in ("latest", metadata["stateVersion"]):
        if any(index[key][name[:-5]] != f"{base}versions/{metadata['stateVersion']}/{provenance['revision']}/{name}"
               for name in FILES):
            raise ValueError("Published index does not point to BedrockData versioned files")
    verify(index)
    if output.exists():
        raise ValueError("Output already exists")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp) / "plugin"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout", str(plugin), str(work)], check=True)
        git(work, "checkout", "--quiet", "--detach", metadata["sourceLock"]["targets"]["easyEdit"])
        for name in PATCHES:
            git(work, "apply", "--index", str(ROOT / "integration/easyedit" / name))
        git(work, "config", "-f", ".gitmodules", "submodule.resources/repo.url", REPOSITORY)
        git(work, "config", "-f", ".gitmodules", "submodule.resources/repo.branch", BRANCH)
        config = work / "resources/config.yml"
        original = config.read_bytes()
        old = b"https://raw.githubusercontent.com/platz1de/EasyEdit-Data/format-v3.1/dataRepo.json"
        if original.count(old) != 1:
            raise ValueError("Could not locate the expected default data source")
        old_docs = b"https://github.com/platz1de/EasyEdit-Data/tree/format-v3.1"
        new_docs = b"https://github.com/AxolotlBucketLabs/BedrockData/tree/easyedit-v3.1"
        config.write_bytes(original.replace(old, INDEX_URL.encode()).replace(old_docs, new_docs))
        readme = work / "README.md"
        text = readme.read_bytes()
        old_repository = b"https://github.com/platz1de/EasyEdit-Data"
        if text.count(old_repository) != 1:
            raise ValueError("Could not locate the expected data repository link in the plugin README")
        readme.write_bytes(text.replace(old_repository, new_docs))
        git(work, "add", "--", ".gitmodules", "resources/config.yml", "README.md")
        git(work, "update-index", "--cacheinfo", f"160000,{commit},resources/repo")
        patch = git(work, "diff", "--cached", "--binary", "HEAD")
        with output.open("xb") as file:
            file.write(patch)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plugin", "published", "source", "approval", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(*(getattr(args, name).resolve() for name in ("plugin", "published", "source", "approval", "output")))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not prepare integration: {error}\n")
    print(f"Prepared integration patch at {args.output}")


if __name__ == "__main__":
    main()
