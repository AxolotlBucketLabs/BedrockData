#!/usr/bin/env python3
"""Reject incomplete or mismatched BDS snapshots before they are committed."""

from __future__ import annotations

import json
import hashlib
import sys
from pathlib import Path


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read {path}: {error}") from error


def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: validate_snapshot.py <snapshot-directory> <channel> <version>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1])
    channel, version = sys.argv[2:]
    manifest = read_json(root / "manifest.json")
    if manifest.get("channel") != channel or manifest.get("version") != version:
        raise RuntimeError("Snapshot manifest does not match its requested channel and version")
    if not manifest.get("source", {}).get("sha1"):
        raise RuntimeError("Snapshot is missing the downloaded BDS checksum")

    docs = root / "docs"
    alternate_docs = root / "documentation"
    schemas = root / "json_schemas"
    documentation_count = sum(
        sum(1 for path in directory.rglob("*") if path.is_file())
        for directory in (docs, alternate_docs)
        if directory.exists()
    )
    schema_count = sum(
        sum(1 for path in directory.rglob("*") if path.is_file())
        for directory in (docs / "json_schemas", root / "json_schemas")
        if directory.exists()
    )
    if documentation_count < 1 or schema_count < 1:
        raise RuntimeError("Snapshot is missing generated documentation or JSON schemas")
    if manifest.get("documentationFileCount") != documentation_count:
        raise RuntimeError("Snapshot documentation file count does not match its manifest")
    if manifest.get("schemaFileCount") != schema_count:
        raise RuntimeError("Snapshot schema file count does not match its manifest")

    vanilla_catalog = read_json(root / "vanilla" / "catalog.json")
    vanilla_sources = root / "docs" / "vanilladata_modules"
    expected_modules = {}
    for source_path in sorted(vanilla_sources.glob("*.json")):
        module = read_json(source_path)
        if module.get("module_type") == "vanilla_data":
            data_type = module.get("vanilla_data_type")
            if not isinstance(data_type, str) or data_type in expected_modules:
                raise RuntimeError(f"Invalid or duplicate BDS vanilla data type in {source_path}")
            expected_modules[data_type] = (source_path, module)
    datasets = vanilla_catalog.get("datasets")
    if not isinstance(datasets, list) or len(datasets) != len(expected_modules):
        raise RuntimeError("Vanilla export catalog does not match BDS vanilla data modules")
    if vanilla_catalog.get("datasetCount") != len(expected_modules):
        raise RuntimeError("Vanilla export dataset count does not match its catalog")
    record_count = 0
    for dataset in datasets:
        data_type = dataset.get("vanillaDataType")
        expected = expected_modules.get(data_type)
        if expected is None:
            raise RuntimeError(f"Vanilla export references unknown data type {data_type!r}")
        expected_file = f"{data_type}.json"
        if dataset.get("file") != expected_file:
            raise RuntimeError(f"Vanilla export has an unexpected path for data type {data_type!r}")
        source_path, module = expected
        exported_path = root / "vanilla" / expected_file
        exported = read_json(exported_path)
        records = module.get("data_items")
        if exported.get("records") != records:
            raise RuntimeError(f"Vanilla export records differ from the BDS source module {source_path}")
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        if dataset.get("sha256") != source_hash or exported.get("source", {}).get("sha256") != source_hash:
            raise RuntimeError(f"Vanilla export checksum does not match {source_path}")
        if dataset.get("recordCount") != len(records):
            raise RuntimeError(f"Vanilla export record count does not match {source_path}")
        record_count += len(records)
    if vanilla_catalog.get("recordCount") != record_count:
        raise RuntimeError("Vanilla export record count does not match its catalog")
    if manifest.get("vanillaDataTypeCount") != len(expected_modules):
        raise RuntimeError("Snapshot vanilla data type count does not match its manifest")
    if manifest.get("vanillaRecordCount") != record_count:
        raise RuntimeError("Snapshot vanilla record count does not match its manifest")

    addon = manifest.get("addon", {})
    if addon.get("status") == "complete":
        addon_data = read_json(root / "addon" / "game_data.json")
        if addon_data.get("sourceVersion") != version:
            raise RuntimeError("Addon game data version does not match its snapshot")
        addon_counts = {
            "blockStateCount": ("blockStates", addon_data.get("blockStates")),
            "blockTypeCount": ("blockTypes", addon_data.get("blockTypes")),
            "itemTypeCount": ("itemTypes", addon_data.get("itemTypes")),
            "entityTypeCount": ("entityTypes", addon_data.get("entityTypes")),
        }
        for manifest_key, (data_key, records) in addon_counts.items():
            if not isinstance(records, list) or not records:
                raise RuntimeError(f"Addon game data has no {data_key} records")
            if addon.get(manifest_key) != len(records):
                raise RuntimeError(f"Addon {manifest_key} does not match its data file")
        print(
            f"Addon data: {addon['blockStateCount']} block states, {addon['blockTypeCount']} block types, "
            f"{addon['itemTypeCount']} item types, and {addon['entityTypeCount']} entity types"
        )
    elif addon.get("status") == "unavailable" and addon.get("reason"):
        print(f"BDS Script API data is unavailable: {addon['reason']}")
    else:
        raise RuntimeError("Snapshot addon status is invalid or has no diagnostic reason")

    registry = manifest.get("registry", {})
    if registry.get("status") == "complete":
        extracted = root / "registry" / "Extracted_Data"
        items = read_json(extracted / "items_data.json")
        entities = read_json(extracted / "entities_data.json")
        customies_items = read_json(root / "customies" / "items.json")
        customies_blocks = read_json(root / "customies" / "blocks.json")
        if not isinstance(items, list) or not items:
            raise RuntimeError("Snapshot has no item registry records")
        if not isinstance(entities, dict) or not entities.get("idlist"):
            raise RuntimeError("Snapshot has no entity identifiers")
        if not customies_items.get("records"):
            raise RuntimeError("Snapshot has no item data records for Customies")
        if not isinstance(customies_blocks.get("records"), list):
            raise RuntimeError("Snapshot has no valid Customies block data export")
        print(f"Snapshot {channel}/{version} contains {len(items)} network items, {len(entities['idlist'])} entity identifiers, and {record_count} BDS vanilla records")
    elif registry.get("status") == "unavailable" and registry.get("reason"):
        print(f"Snapshot {channel}/{version} contains {record_count} BDS vanilla records. Registry: {registry['reason']}")
    else:
        raise RuntimeError("Snapshot registry status is invalid or has no diagnostic reason")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
