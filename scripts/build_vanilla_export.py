#!/usr/bin/env python3
"""Create stable, provenance-preserving exports from BDS vanilla data modules."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path


DATA_TYPE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read {path}: {error}") from error
    if not isinstance(value, dict):
        raise RuntimeError(f"Expected a JSON object at {path}")
    return value


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(root: Path) -> dict:
    root = root.resolve()
    source_root = root / "docs" / "vanilladata_modules"
    output_root = root / "vanilla"
    if not source_root.is_dir():
        raise RuntimeError(f"BDS vanilla data modules are missing: {source_root}")

    datasets = []
    seen_types: set[str] = set()
    for source_path in sorted(source_root.glob("*.json")):
        module = read_json(source_path)
        if module.get("module_type") != "vanilla_data":
            continue
        data_type = module.get("vanilla_data_type")
        records = module.get("data_items")
        if not isinstance(data_type, str) or not DATA_TYPE_PATTERN.fullmatch(data_type):
            raise RuntimeError(f"Invalid vanilla_data_type in {source_path}")
        if data_type in seen_types:
            raise RuntimeError(f"Duplicate vanilla data type {data_type!r}")
        if not isinstance(records, list):
            raise RuntimeError(f"Module {source_path} has no data_items array")
        seen_types.add(data_type)

        relative_source = source_path.relative_to(root).as_posix()
        output_name = f"{data_type}.json"
        output_path = output_root / output_name
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        metadata = {
            key: value
            for key, value in module.items()
            if key not in {"data_items", "vanilla_data_type"}
        }
        export = {
            "schemaVersion": 1,
            "vanillaDataType": data_type,
            "sourceVersion": module.get("minecraft_version"),
            "source": {"file": relative_source, "sha256": source_hash},
            "metadata": metadata,
            "records": records,
        }
        write_json(output_path, export)
        datasets.append(
            {
                "vanillaDataType": data_type,
                "file": output_name,
                "sourceFile": relative_source,
                "sha256": source_hash,
                "recordCount": len(records),
            }
        )

    if not datasets:
        raise RuntimeError(f"No BDS vanilla data modules were found in {source_root}")
    catalog = {
        "schemaVersion": 1,
        "sourceDirectory": "docs/vanilladata_modules",
        "datasetCount": len(datasets),
        "recordCount": sum(dataset["recordCount"] for dataset in datasets),
        "datasets": datasets,
    }
    write_json(output_root / "catalog.json", catalog)
    return catalog


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: build_vanilla_export.py <snapshot-directory>", file=sys.stderr)
        return 2
    catalog = build(Path(sys.argv[1]))
    print(
        f"Exported {catalog['datasetCount']} BDS vanilla data modules "
        f"with {catalog['recordCount']} records to {Path(sys.argv[1]) / 'vanilla'}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
