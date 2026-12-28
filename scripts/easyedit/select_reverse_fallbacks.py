#!/usr/bin/env python3
"""Select explicitly lossy reverse mappings from a same-version runtime comparison."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from compile_blocks import parse_state, read, sha256, state_key, string_states


def normalized(properties: dict) -> dict:
    return {key: "1" if value == "true" else "0" if value == "false" else value
            for key, value in properties.items()}


def select(comparison: dict, java: dict, geyser: dict, palette: list) -> dict:
    defaults = {name: next(string_states(state.get("properties", {})) for state in block["states"]
                           if state.get("default")) for name, block in java.items()}
    palette_keys = {state_key(block["name"], string_states(block["states"])) for block in palette}
    result = {}
    for key, difference in comparison["reverse"]["differences"].items():
        if "error" not in difference["candidate"] or "value" not in difference["reference"]:
            continue
        name, properties = difference["reference"]["value"]
        if name not in defaults:
            continue
        properties = properties if isinstance(properties, dict) else {}
        values = {key: ("true" if tag[1] == 1 else "false") if tag[0].endswith("ByteTag") else str(tag[1])
                  for key, tag in properties.items()}
        java_state = state_key(name, {**defaults[name], **{k: v for k, v in values.items() if k in defaults[name]}})
        if java_state not in geyser:
            continue
        source_name, source_properties = parse_state(key)
        source_key = state_key(source_name, source_properties)
        if source_key not in palette_keys:
            raise ValueError(f"Comparison state is absent from the palette: {source_key}")
        mapping = geyser[java_state]
        target_name = "minecraft:" + mapping.get("bedrock_identifier", name.removeprefix("minecraft:"))
        target_properties = normalized(string_states(mapping.get("state", {})))
        source_properties = normalized(source_properties)
        different = sorted(k for k in set(source_properties) | set(target_properties)
                           if source_properties.get(k) != target_properties.get(k))
        if target_name != source_name or len(different) != 1:
            continue
        result[source_key] = {"javaState": java_state, "differentBedrockProperty": different[0],
                              "droppedJavaProperties": sorted(set(values) - set(defaults[name]))}
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("comparison", "inputs", "lock", "reference", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        lock = read(args.lock)
        comparison = read(args.comparison)
        reference = read(args.reference / "source.json")
        if (comparison["referenceManifestSha256"] != sha256(args.reference / "source.json")
                or reference["stateVersion"] != lock["blockStateVersion"]):
            raise ValueError("Reference does not match the comparison and lock")
        for file, key in (("java-report.json", "javaReport"), ("geyser-blocks.json", "geyserBlocks"),
                          ("palette.json", "palette")):
            if sha256(args.inputs / file) != lock["sha256"][key]:
                raise ValueError(f"Input checksum mismatch for {file}")
        states = select(comparison, read(args.inputs / "java-report.json"),
                        read(args.inputs / "geyser-blocks.json"), read(args.inputs / "palette.json")["blocks"])
        result = {"schemaVersion": 1, "stateVersion": lock["blockStateVersion"],
                  "referenceRevision": reference["revision"],
                  "referenceManifestSha256": comparison["referenceManifestSha256"],
                  "comparisonCandidateSha256": comparison["candidateManifestSha256"],
                  "selection": "Reference outputs projected onto valid current Java states. The Bedrock name must match and exactly one property may differ.",
                  "states": states}
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(result, output, indent=2, sort_keys=True, ensure_ascii=False)
            output.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not select reverse fallbacks: {error}\n")
    print(f"Selected {len(states)} intentional reverse fallbacks.")


if __name__ == "__main__":
    main()
