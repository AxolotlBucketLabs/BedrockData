#!/usr/bin/env python3
"""Compile item, legacy, tag and reviewed rotation candidates for EasyEdit."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path

from compile_blocks import parse_state, raw_state, read, sha256, state_key, string_states


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.json")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def item_map(items: dict) -> dict:
    result = {}
    for java, item in sorted(items.items()):
        name, damage = item.get("bedrock_identifier"), item.get("bedrock_data", 0)
        if not java.startswith("minecraft:") or not isinstance(name, str) or not name.startswith("minecraft:"):
            raise ValueError(f"Invalid item identifier for {java}")
        if type(damage) is not int or not 0 <= damage <= 32767:
            raise ValueError(f"Invalid item damage for {java}")
        result[java] = {"name": name, "damage": damage}
    return result


def add_item_aliases(items: dict, aliases: dict) -> dict:
    """Put canonical names last so the target's reverse map resolves collisions consistently."""
    for old, entry in sorted(aliases.items()):
        target = entry["target"]
        if old in items or target not in items or old == target or not entry.get("reason"):
            raise ValueError(f"Invalid item alias {old} to {target}")
        items[old] = dict(items[target])
    return dict(sorted(items.items(), key=lambda pair: (pair[0] == pair[1]["name"], pair[0])))


def item_coverage(items: dict, addon: dict) -> dict:
    observed = {item["id"] for item in addon["itemTypes"]} | {block["id"] for block in addon["blockTypes"]}
    names = collections.Counter(item["name"] for item in items.values())
    return {"sharedBedrockNames": sum(count > 1 for count in names.values()),
            "itemNamesNotObserved": {java: item["name"] for java, item in items.items()
                                     if item["name"] not in observed}}


def block_lookup(geyser: dict, palette: list) -> tuple[dict, dict]:
    states = {(block["name"], raw_state(block["states"])): block["states"] for block in palette}
    result = {}
    names = collections.defaultdict(set)
    for java, entry in sorted(geyser.items()):
        name, _ = parse_state(java)
        bedrock = "minecraft:" + entry.get("bedrock_identifier", name.removeprefix("minecraft:"))
        properties = states.get((bedrock, raw_state(entry.get("state", {}))))
        if properties is None:
            raise ValueError(f"Missing Bedrock palette state for {java}")
        result[java] = state_key(bedrock, string_states(properties))
        names[name].add(bedrock)
    return result, names


def legacy_map(legacy: dict, java: dict, mappings: dict) -> tuple[dict, list]:
    defaults = {name: next(string_states(state.get("properties", {})) for state in block["states"] if state.get("default"))
                for name, block in java.items()}
    result, missing = {}, []
    for identifier, state in sorted(legacy["blocks"].items()):
        name, properties = parse_state(state.replace("persistent=false", "persistent=true"))
        if name not in defaults:
            missing.append(identifier)
            continue
        full = dict(defaults[name], **properties)
        target = mappings.get(state_key(name, full))
        if target is None:
            missing.append(identifier)
        else:
            result[identifier] = target
    return result, missing


def fill_legacy_from_seed(result: dict, missing: list, seed: dict, palette: list) -> tuple[list, list]:
    """Reuse exact, still valid Bedrock states for IDs absent from the Java report."""
    valid = {state_key(block["name"], string_states(block["states"])) for block in palette}
    remaining, reused = [], []
    for identifier in missing:
        value = seed.get(identifier)
        if isinstance(value, str):
            name, properties = parse_state(value)
            if state_key(name, properties) in valid:
                result[identifier] = value
                reused.append(identifier)
                continue
        remaining.append(identifier)
    return remaining, reused


def tag_map(root: Path, names: dict) -> tuple[dict, list]:
    tags = {path.relative_to(root).with_suffix("").as_posix(): read(path)["values"]
            for path in sorted(root.rglob("*.json"))}
    missing = set()

    def expand(tag: str, stack: tuple[str, ...]) -> set[str]:
        if tag in stack:
            raise ValueError(f"Circular Java block tag: {' -> '.join((*stack, tag))}")
        result = set()
        for entry in tags[tag]:
            value = entry if isinstance(entry, str) else entry["id"]
            required = True if isinstance(entry, str) else entry.get("required", True)
            if value.startswith("#minecraft:"):
                nested = value.removeprefix("#minecraft:")
                if nested in tags:
                    result.update(expand(nested, (*stack, tag)))
                elif required:
                    missing.add(f"{tag}: {value}")
            elif value in names:
                result.update(names[value])
            elif required:
                missing.add(f"{tag}: {value}")
        return result

    return {tag: sorted(expand(tag, ())) for tag in sorted(tags)}, sorted(missing)


def merge_legacy_tags(tags: dict, seed: dict, palette: list) -> tuple[dict, dict]:
    """Retain existing EasyEdit tag members that still exist in the target palette."""
    valid = {block["name"] for block in palette}
    merged = {tag: set(members) for tag, members in tags.items()}
    added_tags, retained, rejected = [], {}, {}
    for tag, members in sorted(seed.items()):
        if not isinstance(members, list) or not all(isinstance(name, str) for name in members):
            raise ValueError(f"Invalid seed tag {tag}")
        usable = set(members) & valid
        dropped = sorted(set(members) - valid)
        if dropped:
            rejected[tag] = dropped
        if tag not in merged and usable:
            added_tags.append(tag)
        extra = usable - merged.get(tag, set())
        if extra:
            retained[tag] = sorted(extra)
            merged.setdefault(tag, set()).update(extra)
    return {tag: sorted(members) for tag, members in sorted(merged.items())}, {
        "addedTags": added_tags, "retainedMembers": retained, "rejectedMembers": rejected}


def rotation_candidates(seed: dict, palette: list) -> tuple[dict, list]:
    def mapping_value(mapping, key, default):
        if isinstance(mapping, list):
            return mapping[int(key)] if key.isdecimal() and int(key) < len(mapping) else default
        return mapping.get(key, default)

    by_name = collections.defaultdict(list)
    for block in palette:
        by_name[block["name"]].append(string_states(block["states"]))
    result, rejected = {}, []
    for name, operations in sorted(seed.items()):
        if name not in by_name:
            rejected.append(name)
            continue
        valid_states = {json.dumps(state, sort_keys=True) for state in by_name[name]}
        valid = True
        for operation, rules in operations.items():
            if operation not in ("rotate", "flip-x", "flip-y", "flip-z") or not isinstance(rules, dict):
                valid = False
                break
            for state in by_name[name]:
                changed = dict(state)
                for key, mapping in rules.items():
                    if key != "__rename" and key in changed:
                        changed[key] = mapping_value(mapping, changed[key], changed[key])
                original = dict(changed)
                for old, new in rules.get("__rename", {}).items():
                    if old in original:
                        changed[new] = original[old]
                if json.dumps(changed, sort_keys=True) not in valid_states:
                    valid = False
                    break
        if valid:
            result[name] = operations
        else:
            rejected.append(name)
    return result, rejected


def infer_rotations(seed: dict, palette: list) -> tuple[dict, list]:
    """Infer only unanimous property mappings and check palette closure.

    These candidates still require behavioral review. Property names alone do
    not establish that two block families use the same orientation convention.
    """
    blocks = collections.defaultdict(list)
    for block in palette:
        blocks[block["name"]].append(string_states(block["states"]))
    observations = collections.defaultdict(lambda: collections.defaultdict(set))
    support = collections.defaultdict(set)
    modes = ("rotate", "flip-x", "flip-y", "flip-z")
    for name, operations in seed.items():
        for state in blocks[name]:
            for mode in modes:
                rules = operations.get(mode, {})
                for key, value in state.items():
                    mapping = rules.get(key, {})
                    if isinstance(mapping, list):
                        target = mapping[int(value)] if value.isdecimal() and int(value) < len(mapping) else value
                    else:
                        target = mapping.get(value, value)
                    observations[(mode, key)][value].add(str(target))
                    support[(mode, key)].add(name)
    inferred = {}
    for name, states in sorted(blocks.items()):
        if name in seed or not states:
            continue
        valid = {json.dumps(state, sort_keys=True) for state in states}
        operations = {}
        for mode in modes:
            rules = {}
            for key in states[0]:
                observed = observations[(mode, key)]
                values = {state[key] for state in states}
                if len(support[(mode, key)]) < 2 or any(len(observed.get(value, ())) != 1 for value in values):
                    continue
                mapping = {value: next(iter(observed[value])) for value in sorted(values)}
                if any(value != target for value, target in mapping.items()):
                    rules[key] = mapping
            if rules and all(json.dumps({key: rules.get(key, {}).get(value, value) for key, value in state.items()},
                                        sort_keys=True) in valid for state in states):
                operations[mode] = rules
        if operations:
            inferred[name] = operations
    return inferred, sorted(inferred)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "lock", "rules", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("Output already exists")
        lock = read(args.lock)
        paths = {"geyserBlocks": args.inputs / "geyser-blocks.json", "geyserItems": args.inputs / "geyser-items.json",
                 "javaReport": args.inputs / "java-report.json", "palette": args.inputs / "palette.json",
                 "javaLegacy": args.inputs / "legacy.json", "bdsAddon": args.inputs / "snapshot/addon/game_data.json"}
        for key, path in paths.items():
            if sha256(path) != lock["sha256"][key]:
                raise ValueError(f"Checksum mismatch for {key}")
        if tree_hash(args.inputs / "java-tags") != lock["sha256"]["javaBlockTags"]:
            raise ValueError("Java block tag tree checksum mismatch")
        rules = read(args.rules)
        if rules["stateVersion"] != lock["blockStateVersion"]:
            raise ValueError("Rules state version mismatch")
        palette = read(paths["palette"])
        if palette["sourceSha256"] != lock["sha256"]["canonicalPalette"]:
            raise ValueError("Canonical palette checksum mismatch")
        mappings, names = block_lookup(read(paths["geyserBlocks"]), palette["blocks"])
        items = item_map(read(paths["geyserItems"]))
        items = add_item_aliases(items, rules["aliases"]["items"])
        addon = read(paths["bdsAddon"])
        if addon["sourceVersion"] != lock["bdsVersion"]:
            raise ValueError("BDS item snapshot version mismatch")
        legacy, missing_legacy = legacy_map(read(paths["javaLegacy"]), read(paths["javaReport"]), mappings)
        missing_legacy, reused_legacy = fill_legacy_from_seed(
            legacy, missing_legacy, rules["legacy"], palette["blocks"]
        )
        tags, missing_tags = tag_map(args.inputs / "java-tags", names)
        tags, tag_compatibility = merge_legacy_tags(
            tags, rules["tags"], palette["blocks"])
        rotations, rejected = rotation_candidates(rules["rotations"], palette["blocks"])
        rejected = sorted(set(rejected) | set(rules["excludedRotations"]))
        inferred, inferred_names = infer_rotations(rotations, palette["blocks"])
        rotations.update(inferred)
        report = {"sourceLock": lock, "seedRevision": rules["provenance"]["revision"], "missingLegacy": missing_legacy,
                  "reusedLegacy": reused_legacy, "itemAliases": sorted(rules["aliases"]["items"]),
                  "itemCoverage": item_coverage(items, addon),
                  "missingTags": missing_tags, "tagCompatibility": tag_compatibility,
                  "rejectedRotationBlocks": rejected, "inferredRotationBlocks": inferred_names,
                  "rotationBlocksWithoutRules": sorted({b["name"] for b in palette["blocks"]} - set(rotations)),
                  "requiresReview": ["Project-specific tags", "Rotation coverage and behavior", "Item exceptions"]}
        args.output.mkdir(parents=True)
        for name, value in (("item-conversion-map.json", items), ("legacy-conversion-map.json", legacy),
                            ("block-tags.json", tags), ("manipulation-data.json", rotations), ("other-report.json", report)):
            (args.output / name).write_text(json.dumps(value, sort_keys=name != "item-conversion-map.json",
                                                       separators=(",", ":")) + "\n",
                                           encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        parser.exit(1, f"Could not compile candidate: {error}\n")


if __name__ == "__main__":
    main()
