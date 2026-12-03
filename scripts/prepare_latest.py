#!/usr/bin/env python3
"""Assemble current channel branch trees and versioned release assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path


VERSION_PATTERN = re.compile(r"^\d+(?:\.\d+){2,3}$")
CHANNELS = ("stable", "preview")
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read {path}: {error}") from error
    if not isinstance(value, dict):
        raise RuntimeError(f"Expected a JSON object in {path}")
    return value


def channel_versions(catalog: dict) -> dict[str, str]:
    channels = catalog.get("channels")
    if not isinstance(channels, dict):
        raise RuntimeError("The version catalog has no channels object")
    versions = {}
    for channel in CHANNELS:
        build = channels.get(channel)
        version = build.get("version") if isinstance(build, dict) else None
        if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
            raise RuntimeError(f"The version catalog has an invalid {channel} version")
        versions[channel] = version
    return versions


def make_archive(snapshot: Path, destination: Path, channel: str, version: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    prefix = f"data/versions/{channel}/{version}"
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        files = sorted(path for path in snapshot.rglob("*") if path.is_file())
        if not files:
            raise RuntimeError(f"Snapshot {channel}/{version} has no files")
        for path in files:
            if path.is_symlink():
                raise RuntimeError(f"Snapshot contains a symbolic link: {path}")
            relative = path.relative_to(snapshot).as_posix()
            entry = zipfile.ZipInfo(f"{prefix}/{relative}", date_time=ZIP_TIMESTAMP)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def release_notes(channel: str, version: str, manifest: dict) -> str:
    registry = manifest.get("registry", {}).get("status", "unknown")
    addon = manifest.get("addon", {}).get("status", "unknown")
    source_sha1 = manifest.get("source", {}).get("sha1", "unavailable")
    return (
        f"# BedrockData {channel} {version}\n\n"
        f"This release contains the `data/versions/{channel}/{version}/` snapshot.\n\n"
        f"- BDS archive SHA-1: `{source_sha1}`.\n"
        f"- Script API add-on capture: `{addon}`.\n"
        f"- Network registry capture: `{registry}`. See `manifest.json` for details.\n\n"
        f"The rolling copy is available on the [`latest-{channel}` branch]("
        f"https://github.com/AxolotlBucketLabs/BedrockData/tree/latest-{channel}/"
        f"data/versions/{channel}/{version}).\n"
    )


def prepare(args: argparse.Namespace) -> list[dict]:
    current_catalog = read_json(args.catalog)
    current_versions = channel_versions(current_catalog)
    previous_catalog_path = args.previous_root / "catalog" / "versions.json"
    previous_catalog = read_json(previous_catalog_path) if previous_catalog_path.is_file() else None
    previous_versions = channel_versions(previous_catalog) if previous_catalog is not None else {}

    for output in (args.output_root, args.release_root):
        if output.exists():
            shutil.rmtree(output)
        output.mkdir(parents=True)

    catalog_output = args.output_root / "catalog" / "versions.json"
    catalog_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.catalog, catalog_output)
    shutil.copy2(ROOT / ".gitattributes", args.output_root / ".gitattributes")

    release_plan = []
    for channel, version in current_versions.items():
        destination = args.output_root / "data" / "versions" / channel / version
        artifact_snapshot = args.snapshot_root / channel / version
        previous_snapshot = args.previous_root / "data" / "versions" / channel / version
        if artifact_snapshot.is_dir():
            source_snapshot = artifact_snapshot
        elif previous_snapshot.is_dir():
            source_snapshot = previous_snapshot
        else:
            raise RuntimeError(f"No collected snapshot is available for {channel}/{version}")
        shutil.copytree(source_snapshot, destination)

        old_version = previous_versions.get(channel)
        if previous_catalog is None or old_version == version:
            continue

        manifest = read_json(destination / "manifest.json")
        if manifest.get("channel") != channel or manifest.get("version") != version:
            raise RuntimeError(f"Snapshot manifest does not match {channel}/{version}")
        tag = f"{channel}-{version}"
        archive_path = args.release_root / f"bedrockdata-{channel}-{version}.zip"
        make_archive(destination, archive_path, channel, version)
        checksum_path = args.release_root / f"bedrockdata-{channel}-{version}.zip.sha256"
        digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        checksum_path.write_text(f"{digest}  {archive_path.name}\n", encoding="utf-8")
        notes_path = args.release_root / f"{tag}.md"
        notes_path.write_text(release_notes(channel, version, manifest), encoding="utf-8")
        release_plan.append(
            {
                "channel": channel,
                "version": version,
                "tag": tag,
                "title": f"BedrockData {channel} {version}",
                "prerelease": channel == "preview",
                "archive": str(archive_path),
                "checksum": str(checksum_path),
                "notes": str(notes_path),
            }
        )

    plan_path = args.release_root / "release-plan.json"
    plan_path.write_text(json.dumps(release_plan, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared latest snapshots: stable {current_versions['stable']}, preview {current_versions['preview']}")
    print(f"New version releases: {len(release_plan)}")
    return release_plan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--snapshot-root", type=Path, required=True)
    parser.add_argument("--previous-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--release-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
