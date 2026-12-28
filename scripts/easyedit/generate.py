#!/usr/bin/env python3
"""Build a versioned EasyEdit compatibility export from verified inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[2]
FILES = (
    "java-to-bedrock.json",
    "bedrock-to-java.json",
    "legacy-conversion-map.json",
    "item-conversion-map.json",
    "bedrock-defaults.json",
    "manipulation-data.json",
    "block-tags.json",
)
STATE_VERSION = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z")
HISTORICAL_FIXTURE = ROOT / "sources/easyedit/1.21.60.33"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def state_version_int(version: str) -> int:
    if not isinstance(version, str) or not STATE_VERSION.fullmatch(version):
        raise ValueError("Invalid block state version")
    parts = [int(part) for part in version.split(".")]
    if any(part > 255 for part in parts):
        raise ValueError("Block state version components must fit in a byte")
    return sum(part << (24 - 8 * index) for index, part in enumerate(parts))


def validate_data(name: str, data) -> None:
    if not isinstance(data, dict) or not data:
        raise ValueError(f"{name} must contain a nonempty object")
    for key, value in data.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"{name} contains an invalid key")
        if name == "legacy-conversion-map.json":
            valid = re.fullmatch(r"\d+:\d+", key) and isinstance(value, str) and value.startswith("minecraft:")
        elif name == "item-conversion-map.json":
            valid = (isinstance(value, dict) and isinstance(value.get("name"), str)
                     and type(value.get("damage")) is int)
        elif name == "bedrock-defaults.json":
            valid = isinstance(value, dict) and all(isinstance(v, str) for v in value.values())
        elif name == "block-tags.json":
            valid = isinstance(value, list) and all(isinstance(v, str) for v in value)
        elif name == "manipulation-data.json":
            valid = isinstance(value, dict) and all(k in ("rotate", "flip-x", "flip-y", "flip-z") for k in value)
        else:
            valid = value == [] or isinstance(value, dict) and ("identifier" not in value or (
                isinstance(value["identifier"], list) and bool(value["identifier"])
                and all(isinstance(v, str) for v in value["identifier"])
                and isinstance(value.get("mapping"), (dict, list))))
        if not valid:
            raise ValueError(f"Invalid {name} entry: {key}")


def validate_index(index: dict) -> None:
    if not isinstance(index, dict) or not isinstance(index.get("version"), str) or not re.fullmatch(
        r"[a-zA-Z0-9._-]{1,128}", index["version"]
    ) or not isinstance(index.get("latest"), dict):
        raise ValueError("Invalid EasyEdit index")
    for key, entry in index.items():
        if key == "version":
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid index entry: {key}")
        if key != "latest":
            state_version_int(key)
        version = entry.get("state-version")
        if type(version) is not int or not 0 < version <= 0xffffffff:
            raise ValueError(f"Invalid state version in {key}")
        if key != "latest" and version != state_version_int(key):
            raise ValueError(f"State version does not match {key}")
        if set(entry) != {"state-version", *(name[:-5] for name in FILES)}:
            raise ValueError(f"Incomplete file list in {key}")
        for name in FILES:
            url = entry[name[:-5]]
            if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
                raise ValueError(f"Invalid URL for {name} in {key}")


def build(source: Path, output: Path, public_base_url: str, previous_index: Path | None = None,
          allow_unverified: bool = False, approval: dict | None = None) -> dict:
    url = urlsplit(public_base_url)
    if url.scheme != "https" or not url.netloc or url.query or url.fragment or url.username:
        raise ValueError("The public base URL must be an HTTPS directory URL")
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    metadata = read_json(source / "source.json")
    if metadata.get("kind") == "generated-candidate" and not allow_unverified:
        raise ValueError("Generated candidates require review before publication")
    version = metadata.get("stateVersion")
    number = state_version_int(version)
    if metadata.get("stateVersionInt") != number:
        raise ValueError("Source state version does not match its integer encoding")
    hashes = metadata.get("files")
    if not isinstance(hashes, dict) or not all(name in hashes for name in (*FILES, "LICENSE")):
        raise ValueError("Source manifest must list all data files and the license")
    contents = {}
    extra_files = ("NOTICE.md",) if "NOTICE.md" in hashes else ()
    for name in (*FILES, "LICENSE", *extra_files):
        data = (source / name).read_bytes()
        if digest(data) != hashes[name]:
            raise ValueError(f"Source checksum mismatch: {name}")
        if name in FILES:
            validate_data(name, json.loads(data))
        contents[name] = data

    revision_input = {"source": metadata, "approval": approval} if approval is not None else metadata
    revision = digest(json.dumps(revision_input, sort_keys=True, separators=(",", ":")).encode())
    relative = f"versions/{version}/{revision}"
    base = public_base_url.rstrip("/")
    entry = {"state-version": number, **{name[:-5]: f"{base}/{relative}/{name}" for name in FILES}}
    index = {"version": "pending", "latest": entry, version: entry}
    if previous_index is not None:
        previous = read_json(previous_index)
        validate_index(previous)
        index.update({key: value for key, value in previous.items() if key not in ("version", "latest", version)})
    index["version"] = digest(json.dumps({k: v for k, v in index.items() if k != "version"}, sort_keys=True).encode())
    validate_index(index)
    provenance = {
        "schemaVersion": 1, "stateVersion": version, "stateVersionInt": number,
        "revision": revision, "source": metadata,
        "outputSha256": {name: digest(contents[name]) for name in FILES},
    }
    if approval is not None:
        provenance["review"] = approval
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "export"
        immutable = stage / relative
        immutable.mkdir(parents=True)
        for name, data in contents.items():
            (stage / name).write_bytes(data)
            (immutable / name).write_bytes(data)
        write_json(stage / "dataRepo.json", index)
        write_json(stage / "provenance.json", provenance)
        write_json(immutable / "provenance.json", provenance)
        os.replace(stage, output)
    return provenance


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--public-base-url", required=True)
    parser.add_argument("--previous-index", type=Path)
    parser.add_argument("--allow-unverified", action="store_true", help="Build a local review export only")
    args = parser.parse_args()
    try:
        result = build(args.source, args.output, args.public_base_url, args.previous_index, args.allow_unverified)
    except (OSError, ValueError, TypeError) as error:
        parser.exit(1, f"Could not build EasyEdit export: {error}\n")
    print(f"Built EasyEdit export for {result['stateVersion']} at revision {result['revision']}")


if __name__ == "__main__":
    main()
