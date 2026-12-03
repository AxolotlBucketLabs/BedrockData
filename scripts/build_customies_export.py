#!/usr/bin/env python3
"""Create a loss-preserving Customies-oriented view of captured server item data."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read {path}: {error}") from error


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: build_customies_export.py <registry-output> <output-directory>", file=sys.stderr)
        return 2
    registry_root = Path(sys.argv[1])
    output_root = Path(sys.argv[2])
    extracted = registry_root / "Extracted_Data"
    items = load_json(extracted / "items_data.json")
    blocks = load_json(extracted / "blocks_data.json")
    if not isinstance(items, list) or not isinstance(blocks, list):
        raise RuntimeError("Registry exports must contain item and block arrays")

    item_records = []
    for item in items:
        if not isinstance(item, dict):
            raise RuntimeError("Unexpected item registry record")
        item_data = item.get("Data")
        if item.get("ComponentBased") or item_data:
            item_records.append({
                "name": item.get("Name"),
                "runtimeId": item.get("RuntimeID"),
                "componentBased": item.get("ComponentBased", False),
                "version": item.get("Version"),
                "itemData": item_data or {},
            })

    block_records = []
    for block in blocks:
        if not isinstance(block, dict):
            raise RuntimeError("Unexpected block registry record")
        block_records.append({
            "name": block.get("Name"),
            "properties": block.get("Properties", {}),
        })

    write_json(output_root / "items.json", {
        "schema": "../../schemas/customies-items.schema.json",
        "schemaVersion": 1,
        "source": "Gophertunnel-decoded item registry supplied by BDS",
        "records": item_records,
    })
    write_json(output_root / "blocks.json", {
        "schema": "../../schemas/customies-blocks.schema.json",
        "schemaVersion": 1,
        "source": "Gophertunnel-decoded custom block palette supplied by BDS",
        "records": block_records,
    })
    print(f"Wrote {len(item_records)} item data records and {len(block_records)} custom block records")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
