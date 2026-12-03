#!/usr/bin/env python3
"""Refresh latest Windows BDS metadata and report snapshots that need collection."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import re
import sys
import tempfile
import uuid
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
INDEX_URL = "https://raw.githubusercontent.com/Bedrock-OSS/BDS-Versions/main/versions.json"
METADATA_ROOTS = {
    "stable": "https://raw.githubusercontent.com/Bedrock-OSS/BDS-Versions/main/windows",
    "preview": "https://raw.githubusercontent.com/Bedrock-OSS/BDS-Versions/main/windows_preview",
}
VERSION_PATTERN = re.compile(r"^\d+(?:\.\d+){2,3}$")
SHA1_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AxolotlBucketLabs-BedrockData/0.1", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Could not fetch {url}: {error}") from error
    try:
        decoded = json.loads(payload)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Invalid JSON at {url}: {error}") from error
    if not isinstance(decoded, dict):
        raise RuntimeError(f"Expected a JSON object at {url}")
    return decoded


def build_metadata(channel: str, version: str) -> dict:
    if not VERSION_PATTERN.fullmatch(version):
        raise RuntimeError(f"Invalid {channel} version value: {version!r}")
    metadata_url = f"{METADATA_ROOTS[channel]}/{version}.json"
    metadata = fetch_json(metadata_url)
    download_url = metadata.get("download_url")
    sha1 = metadata.get("sha1")
    size = metadata.get("size_in_bytes")
    parsed_url = urlparse(download_url if isinstance(download_url, str) else "")
    if parsed_url.scheme != "https" or parsed_url.hostname != "www.minecraft.net":
        raise RuntimeError(f"Unexpected BDS download URL for {version}: {download_url!r}")
    if metadata.get("platform") != "windows" or metadata.get("version") != version:
        raise RuntimeError(f"BDS metadata does not match Windows build {version}")
    if not isinstance(sha1, str) or not SHA1_PATTERN.fullmatch(sha1):
        raise RuntimeError(f"Missing or invalid SHA-1 for {version}")
    if not isinstance(size, int) or size <= 0:
        raise RuntimeError(f"Missing or invalid archive size for {version}")
    return {
        "version": version,
        "downloadUrl": download_url,
        "sha1": sha1.lower(),
        "sizeInBytes": size,
        "buildId": metadata.get("build_id"),
        "publishedAt": metadata.get("date"),
        "releaseNotesUrl": metadata.get("release_notes"),
        "metadataUrl": metadata_url,
    }


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    os.replace(temporary, path)


def existing_snapshot_matches(channel: str, build: dict) -> bool:
    path = ROOT / "data" / "versions" / channel / build["version"] / "manifest.json"
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    source = snapshot.get("source", {})
    if snapshot.get("version") != build["version"] or source.get("sha1") != build["sha1"]:
        return False
    registry = snapshot.get("registry", {})
    addon = snapshot.get("addon", {})
    if registry.get("status") == "complete" and addon.get("status") == "complete":
        return True
    if registry.get("status") not in {"complete", "unavailable"} or addon.get("status") not in {"complete", "unavailable"}:
        return False
    try:
        collected_at = datetime.fromisoformat(snapshot["collectedAt"].replace("Z", "+00:00"))
    except (KeyError, ValueError, TypeError):
        return False
    return datetime.now(timezone.utc) - collected_at < timedelta(days=7)


def write_github_output(name: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8", newline="\n") as output:
            output.write(f"{name}={value}\n")


def write_github_multiline_output(name: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        delimiter = f"BEDROCKDATA_{uuid.uuid4().hex}"
        with open(output_path, "a", encoding="utf-8", newline="\n") as output:
            output.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Rebuild latest stable and preview snapshots")
    args = parser.parse_args()

    index = fetch_json(INDEX_URL)
    windows = index.get("windows")
    if not isinstance(windows, dict):
        raise RuntimeError("The BDS version index has no Windows channel")
    stable_versions = windows.get("versions")
    preview_versions = windows.get("preview_versions")
    for channel, versions in (("stable", stable_versions), ("preview", preview_versions)):
        if not isinstance(versions, list) or not all(isinstance(item, str) for item in versions):
            raise RuntimeError(f"The BDS version index has an invalid Windows {channel} version list")

    channels = {}
    available = {"stable": [], "preview": []}
    pending = []
    for channel in ("stable", "preview"):
        version = windows.get(channel)
        if not isinstance(version, str):
            raise RuntimeError(f"The BDS version index has no Windows {channel} build")
        build = build_metadata(channel, version)
        channels[channel] = build
        versions = stable_versions if channel == "stable" else preview_versions
        if version not in versions:
            raise RuntimeError(f"Latest {channel} build {version} is missing from the Windows version list")
        available[channel] = versions.copy()
        if args.force or not existing_snapshot_matches(channel, build):
            pending.append({"channel": channel, "version": version})

    manifest = {
        "schemaVersion": 1,
        "platform": "windows",
        "source": {"name": "Bedrock-OSS/BDS-Versions", "url": INDEX_URL},
        "channels": channels,
        "availableVersions": available,
    }
    catalog_path = ROOT / "catalog" / "versions.json"
    catalog_data = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    try:
        catalog_changed = catalog_path.read_text(encoding="utf-8") != catalog_data
    except OSError:
        catalog_changed = True
    atomic_json(catalog_path, manifest)
    matrix = json.dumps({"include": pending}, separators=(",", ":"))
    write_github_output("matrix", matrix)
    write_github_output("has_pending", "true" if pending else "false")
    write_github_output("has_data", "true" if pending or catalog_changed else "false")
    artifact_paths = ["catalog/versions.json"] + [
        f"data/versions/{build['channel']}/{build['version']}/**" for build in pending
    ]
    write_github_multiline_output("artifact_paths", "\n".join(artifact_paths))
    print(f"Latest Windows builds: stable {channels['stable']['version']}, preview {channels['preview']['version']}")
    print(f"Snapshots to collect: {len(pending)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
