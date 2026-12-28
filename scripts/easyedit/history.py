#!/usr/bin/env python3
"""Verify and stage explicitly reviewed historical EasyEdit datasets."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from generate import FILES, build, digest, read_json, state_version_int, validate_data, validate_index, write_json

ROOT = Path(__file__).resolve().parents[2]
HISTORY = ROOT / "sources/easyedit/history"
INVENTORY = HISTORY / "inventory.json"
UPSTREAM = "https://github.com/platz1de/EasyEdit-Data"
CHECKS = ("forward", "reverse", "legacy", "items", "manipulation", "tags", "blockEntities")
ARCHIVE_FILES = (*FILES, "LICENSE")


def archive_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in ARCHIVE_FILES:
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, files[name], compresslevel=9)
    return buffer.getvalue()


def capture(repository: Path, spec: Path, output: Path) -> None:
    """Reproduce the inventory from pinned Git objects in a local upstream checkout."""
    if output.exists():
        raise ValueError("Output already exists")
    entries = read_json(spec)
    output.mkdir(parents=True)
    for version, entry in entries["versions"].items():
        state_version_int(version)
        commit = entry["commit"]
        if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            raise ValueError("Expected a full Git commit")
        files = {}
        missing = []
        for name in ARCHIVE_FILES:
            result = subprocess.run(["git", "-C", str(repository), "show", f"{commit}:{name}"], capture_output=True)
            if result.returncode:
                missing.append(name)
            else:
                files[name] = result.stdout
        if missing:
            entry["status"] = "blocked"
            entry["missing"] = missing
            continue
        if b"MIT License" not in files["LICENSE"]:
            raise ValueError(f"Unrecognized license for {version}")
        for name in FILES:
            validate_data(name, json.loads(files[name]))
        data = archive_bytes(files)
        (output / f"{version}.zip").write_bytes(data)
        entry.update(status="available", archiveSha256=digest(data),
                     files={name: digest(files[name]) for name in ARCHIVE_FILES})
    write_json(output / "inventory.json", entries)


def load_version(version: str, entry: dict, root: Path = HISTORY) -> dict[str, bytes]:
    state_version_int(version)
    if entry["status"] != "available":
        raise ValueError(f"Historical version {version} is blocked")
    data = (root / f"{version}.zip").read_bytes()
    if digest(data) != entry["archiveSha256"]:
        raise ValueError(f"Historical archive checksum mismatch for {version}")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != list(ARCHIVE_FILES):
            raise ValueError(f"Unexpected archive contents for {version}")
        files = {name: archive.read(name) for name in ARCHIVE_FILES}
    if set(entry["files"]) != set(ARCHIVE_FILES):
        raise ValueError(f"Incomplete historical file checksums for {version}")
    for name, data in files.items():
        if digest(data) != entry["files"][name]:
            raise ValueError(f"Historical file checksum mismatch for {version}: {name}")
        if name in FILES:
            validate_data(name, json.loads(data))
    if b"MIT License" not in files["LICENSE"]:
        raise ValueError(f"Unrecognized historical license for {version}")
    return files


def verify_inventory(root: Path = HISTORY) -> dict:
    inventory = read_json(root / "inventory.json")
    if inventory["schemaVersion"] != 1 or inventory["upstream"] != UPSTREAM:
        raise ValueError("Invalid historical inventory")
    for version, entry in inventory["versions"].items():
        state_version_int(version)
        if not re.fullmatch(r"[0-9a-f]{40}", entry.get("commit", "")):
            raise ValueError(f"Invalid historical commit for {version}")
        if entry["status"] == "available":
            load_version(version, entry, root)
        elif entry["status"] != "blocked" or not entry.get("missing"):
            raise ValueError(f"Invalid historical status for {version}")
    return inventory


def stage_reviewed(output: Path, reviews_path: Path, base_url: str, root: Path = HISTORY) -> None:
    """Add only versions with separate, archive-bound behavioral reviews."""
    inventory = verify_inventory(root)
    reviews = read_json(reviews_path)
    if reviews.get("schemaVersion") != 1 or not isinstance(reviews.get("versions"), dict):
        raise ValueError("Invalid historical review record")
    index = read_json(output / "dataRepo.json")
    current = index["latest"]["state-version"]
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for version, review in reviews["versions"].items():
            entry = inventory["versions"][version]
            if state_version_int(version) >= current:
                raise ValueError("Historical versions must precede the current version")
            files = load_version(version, entry, root)
            if (review.get("archiveSha256") != entry["archiveSha256"]
                    or not isinstance(review.get("targets"), dict)
                    or not all(isinstance(review["targets"].get(k), str)
                               and re.fullmatch(r"[0-9a-f]{40}", review["targets"][k])
                               for k in ("axolotlPm", "easyEdit"))
                    or any(review.get("checks", {}).get(k) is not True for k in CHECKS)
                    or not review.get("reviewer") or not review.get("evidence")
                    or "limitations" not in review):
                raise ValueError(f"Historical review is incomplete or mismatched for {version}")
            source = work / version
            source.mkdir()
            for name, data in files.items():
                (source / name).write_bytes(data)
            metadata = {"schemaVersion": 1, "kind": "upstream-historical",
                        "stateVersion": version, "stateVersionInt": state_version_int(version),
                        "upstream": {"url": UPSTREAM, "commit": entry["commit"],
                                     "archiveSha256": entry["archiveSha256"]},
                        "files": entry["files"]}
            write_json(source / "source.json", metadata)
            bundle = work / (version + "-export")
            build(source, bundle, base_url, allow_unverified=True, approval=review)
            history_index = read_json(bundle / "dataRepo.json")
            index[version] = history_index[version]
            shutil.copytree(bundle / "versions", output / "versions", dirs_exist_ok=True)
    index["version"] = digest(json.dumps({k: v for k, v in index.items() if k != "version"},
                                         sort_keys=True).encode())
    validate_index(index)
    write_json(output / "dataRepo.json", index)


def check_target(server: Path, plugin: Path, php: str, lock_path: Path) -> None:
    """Check historical data against the pinned target's PHP constructors."""
    targets = read_json(lock_path)["targets"]
    for path, key in ((server, "axolotlPm"), (plugin, "easyEdit")):
        revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if revision != targets[key]:
            raise ValueError(f"{key} checkout does not match the source lock")
    inventory = verify_inventory()
    failures = []
    with tempfile.TemporaryDirectory() as temp:
        for version, entry in inventory["versions"].items():
            if entry["status"] != "available":
                continue
            target = Path(temp) / version
            target.mkdir()
            for name, data in load_version(version, entry).items():
                (target / name).write_bytes(data)
            result = subprocess.run(
                [php, "-d", "memory_limit=1G", str(ROOT / "tests/easyedit/verify_history.php"),
                 str(server), str(plugin), str(target), str(state_version_int(version))], capture_output=True, text=True)
            if result.returncode:
                failures.append(version)
                print(f"{version} failed to load: {result.stderr[:1000]}")
            else:
                print(f"{version} passed the constructor and representative behavior checks.")
    if failures:
        raise ValueError("Historical target checks failed for " + ", ".join(failures))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify")
    capture_parser = sub.add_parser("capture")
    for name in ("repository", "spec", "output"):
        capture_parser.add_argument("--" + name, type=Path, required=True)
    target_parser = sub.add_parser("check-target")
    target_parser.add_argument("--server", type=Path, required=True)
    target_parser.add_argument("--plugin", type=Path, required=True)
    target_parser.add_argument("--php", default="php")
    target_parser.add_argument("--lock", type=Path, default=ROOT / "sources/easyedit/geyser-26.3-1.26.70.json")
    args = parser.parse_args()
    try:
        if args.command == "capture":
            capture(args.repository, args.spec, args.output)
        elif args.command == "check-target":
            check_target(args.server.resolve(), args.plugin.resolve(), args.php, args.lock)
        else:
            inventory = verify_inventory()
            print(f"Verified {len(inventory['versions'])} historical inventory entries.")
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Historical data check failed: {error}\n")


if __name__ == "__main__":
    main()
