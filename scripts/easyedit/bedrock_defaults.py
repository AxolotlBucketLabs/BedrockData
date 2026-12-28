#!/usr/bin/env python3
"""Extract EasyEdit-style defaults from a verified BDS snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def state_string(value) -> str:
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) in (str, int):
        return str(value)
    raise ValueError(f"Unsupported block state value: {value!r}")


def extract(snapshot: Path) -> tuple[dict, dict]:
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    raw = (snapshot / "addon/game_data.json").read_bytes()
    data = json.loads(raw)
    version = manifest.get("version")
    if not isinstance(version, str) or data.get("sourceVersion") != version:
        raise ValueError("BDS snapshot and add-on versions do not match")
    if manifest.get("addon", {}).get("status") != "complete":
        raise ValueError("BDS add-on collection is incomplete")
    blocks = data.get("blockTypes")
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("BDS snapshot has no block types")
    defaults = {}
    for block in blocks:
        name = block.get("id")
        states = block.get("defaultStates")
        if not isinstance(name, str) or not name.startswith("minecraft:") or name in defaults:
            raise ValueError(f"Invalid or duplicate block identifier: {name}")
        if not isinstance(states, dict) or not all(isinstance(key, str) for key in states):
            raise ValueError(f"Missing default states for {name}")
        defaults[name] = {key: state_string(value) for key, value in sorted(states.items())}
    return dict(sorted(defaults.items())), {
        "schemaVersion": 1,
        "bdsVersion": version,
        "bdsArchiveSha1": manifest.get("source", {}).get("sha1"),
        "addonSha256": hashlib.sha256(raw).hexdigest(),
        "blockCount": len(defaults),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(1, "Output already exists\n")
    try:
        defaults, provenance = extract(args.snapshot)
        args.output.mkdir(parents=True)
        for name, value in (("bedrock-defaults.json", defaults), ("provenance.json", provenance)):
            (args.output / name).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    except (OSError, ValueError, TypeError, AttributeError) as error:
        parser.exit(1, f"Could not extract Bedrock defaults: {error}\n")


if __name__ == "__main__":
    main()
