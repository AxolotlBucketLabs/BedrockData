#!/usr/bin/env python3
"""Prepare a wall-connection rule correction for review without publishing it."""

from __future__ import annotations

import argparse
import collections
import copy
import hashlib
import json
from pathlib import Path

from compile_blocks import string_states

DIRECTIONS = ("north", "east", "south", "west")
KEYS = tuple("wall_connection_type_" + direction for direction in DIRECTIONS)
TRANSFORMS = {
    "rotate": ("east", "south", "west", "north"),
    "flip-x": ("north", "west", "south", "east"),
    "flip-z": ("south", "east", "north", "west"),
}


def state_key(properties: dict) -> tuple:
    return tuple(sorted(properties.items()))


def review(rules: dict, palette: list) -> tuple[dict, dict]:
    result = copy.deepcopy(rules)
    states = collections.defaultdict(list)
    for block in palette:
        states[block["name"]].append(string_states(block["states"]))
    changed, checked, count = [], [], 0
    for name, variants in sorted(states.items()):
        if not any(all(key in variant for key in KEYS) for variant in variants):
            continue
        if not all(all(key in variant for key in KEYS) for variant in variants):
            raise ValueError(f"Inconsistent wall connection properties for {name}")
        valid = {state_key(variant) for variant in variants}
        for variant in variants:
            for destinations in TRANSFORMS.values():
                transformed = variant.copy()
                for source, destination in zip(KEYS, destinations):
                    transformed["wall_connection_type_" + destination] = variant[source]
                if state_key(transformed) not in valid:
                    raise ValueError(f"Wall transform leaves the palette for {name}")
        original = result.get(name, {})
        updated = copy.deepcopy(original)
        for operation, destinations in TRANSFORMS.items():
            mapping = updated.setdefault(operation, {})
            renames = mapping.setdefault("__rename", {})
            if any((key in KEYS) != (value in KEYS) for key, value in renames.items()):
                raise ValueError(f"Conflicting wall property rename for {name}")
            for key in KEYS:
                mapping.pop(key, None)
                renames.pop(key, None)
            for key, destination in zip(KEYS, destinations):
                destination_key = "wall_connection_type_" + destination
                if key != destination_key:
                    renames[key] = destination_key
            if not renames:
                mapping.pop("__rename")
        if updated != original:
            changed.append(name)
            result[name] = updated
        checked.append(name)
        count += len(variants)
    if not checked:
        raise ValueError("The palette contains no wall connection states")
    return result, {"schemaVersion": 1, "wallBlocksChecked": len(checked), "wallStatesChecked": count,
                    "changedBlocks": changed, "scope": "Wall connection property permutations only"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "palette", "output", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        paths = [p.resolve() for p in (args.input, args.palette, args.output, args.report)]
        if len(set(paths)) != len(paths) or args.output.exists() or args.report.exists():
            raise ValueError("Use distinct input paths and new output files")
        raw_rules, raw_palette = args.input.read_bytes(), args.palette.read_bytes()
        rules, report = review(json.loads(raw_rules), json.loads(raw_palette)["blocks"])
        output = (json.dumps(rules, sort_keys=True, separators=(",", ":")) + "\n").encode()
        report["sha256"] = {"input": sha256(raw_rules), "palette": sha256(raw_palette), "output": sha256(output)}
        with args.output.open("xb") as file:
            file.write(output)
        with args.report.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(report, file, indent=2, sort_keys=True)
            file.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Could not review wall rules: {error}\n")
    print(f"Reviewed {report['wallBlocksChecked']} wall blocks; {len(report['changedBlocks'])} require changes.")


if __name__ == "__main__":
    main()
