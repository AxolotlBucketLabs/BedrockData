#!/usr/bin/env python3
"""Compile a review candidate from matching Java, Geyser and Bedrock inputs.

The candidate needs tile-data and collision review before publication.
"""

from __future__ import annotations

import argparse
import collections
import copy
import hashlib
import json
from pathlib import Path


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text_value(value) -> str:
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) in (str, int):
        return str(value)
    raise ValueError(f"Unsupported state value {value!r}")


def state_key(name: str, properties: dict) -> str:
    suffix = ",".join(f"{k}={v}" for k, v in sorted(properties.items()))
    return name + (f"[{suffix}]" if suffix else "")


def parse_state(value: str) -> tuple[str, dict]:
    name, bracket, suffix = value.partition("[")
    if not name.startswith("minecraft:") or (bracket and not suffix.endswith("]")):
        raise ValueError(f"Invalid Java state {value}")
    properties = {}
    if bracket:
        for pair in suffix[:-1].split(","):
            key, separator, item = pair.partition("=")
            if not separator or not key or not item or key in properties:
                raise ValueError(f"Invalid Java state {value}")
            properties[key] = item
    return name, properties


def raw_state(properties: dict) -> str:
    # Geyser's JSON represents NBT bytes as numbers.
    return json.dumps({k: int(v) if type(v) is bool else v for k, v in properties.items()}, sort_keys=True)


def string_states(properties: dict) -> dict:
    return {key: text_value(value) for key, value in properties.items()}


def leaf(source: dict, target_name: str, target: dict) -> dict:
    result = {"name": target_name}
    removed = [key for key, value in sorted(source.items()) if target.get(key) != value]
    added = {key: value for key, value in sorted(target.items()) if source.get(key) != value}
    if removed:
        result["removals"] = removed
    if added:
        result["additions"] = added
    return result


def compile_group(name: str, rows: list, defaults: dict) -> dict:
    keys = sorted(defaults)
    if not rows or any(set(source) != set(keys) for source, _, _ in rows):
        raise ValueError(f"Inconsistent source properties for {name}")
    if not keys:
        if len(rows) != 1:
            raise ValueError(f"Duplicate state for {name}")
        return leaf(*rows[0])
    mapping = {}
    for source, target_name, target in rows:
        node = mapping
        for key in keys[:-1]:
            node = node.setdefault(source[key], {})
        value = source[keys[-1]]
        if value in node:
            raise ValueError(f"Duplicate state for {name}")
        node[value] = leaf(source, target_name, target)
    return {"defaults": defaults, "identifier": keys, "mapping": mapping}


def add_tile_rules(forward: dict, reverse: dict, rules: dict) -> dict:
    """Apply the versioned color, flower pot and shulker tile conventions.

    The remaining tile conventions need separate behavioral validation.
    """
    old_forward = rules["tiles"]["forward"]
    old_reverse = rules["tiles"]["reverse"]
    targets = {"minecraft:bed", "minecraft:standing_banner", "minecraft:wall_banner", "minecraft:flower_pot"}
    applied = []

    def add_value(node: dict, key: str, value: str) -> None:
        if "identifier" in node:
            for child in node["mapping"].values():
                add_value(child, key, value)
        elif "name" in node:
            additions = node.setdefault("additions", {})
            if key in additions or key in node.get("removals", ()):
                raise ValueError(f"Conflicting tile field {key}")
            additions[key] = value
        else:
            for child in node.values():
                add_value(child, key, value)

    def target_names(node: dict) -> set:
        if "identifier" in node:
            return target_names(node["mapping"])
        if "name" in node:
            return {node["name"]}
        return set().union(*(target_names(child) for child in node.values()))

    for name, old in sorted(old_forward.items()):
        if not isinstance(old, dict):
            continue
        fields = old.get("tile_extra")
        target = old.get("name")
        current = forward.get(name)
        if (fields == ["facing"] and isinstance(target, str) and target.endswith("_shulker_box")
                and current is not None and target_names(current) == {target}):
            if target not in old_reverse or target not in reverse:
                raise ValueError(f"Missing reverse tile seed for {target}")
            forward[name] = old
            reverse[target] = old_reverse[target]
            applied.append(name)
            continue
        if target not in targets:
            continue
        if fields not in (["color"], ["type"]):
            continue
        key = fields[0]
        value = old.get("additions", {}).get(key)
        if not isinstance(value, str) or current is None:
            continue
        if target_names(current) != {old["name"]}:
            continue
        add_value(current, key, value)
        current["tile_extra"] = fields
        applied.append(name)
    for name in sorted(targets):
        if name not in reverse or name not in old_reverse:
            raise ValueError(f"Missing reverse tile seed for {name}")
        reverse[name] = old_reverse[name]
    return {"seedRevision": rules["provenance"]["revision"], "forwardBlocks": applied,
            "reverseBlocks": sorted(targets | {old_forward[name]["name"] for name in applied
                                               if old_forward[name].get("tile_extra") == ["facing"]}),
            "requiresReview": ["Other tile conventions and new blocks without seed entries"]}


def add_block_aliases(forward: dict, aliases: dict) -> list:
    """Support renamed Java identifiers in older schematics."""
    for old, entry in sorted(aliases.items()):
        target = entry["target"]
        if old in forward or target not in forward or old == target or not entry.get("reason"):
            raise ValueError(f"Invalid block alias {old} to {target}")
        forward[old] = copy.deepcopy(forward[target])
        if "defaults" in entry:
            defaults = forward[old].get("defaults", {})
            if not set(entry["defaults"]).issubset(defaults):
                raise ValueError(f"Invalid alias defaults for {old}")
            defaults.update(entry["defaults"])
    return sorted(aliases)


def normalized_properties(properties: dict) -> dict:
    return {key: "1" if value == "true" else "0" if value == "false" else value
            for key, value in properties.items()}


def compile_data(java: dict, geyser: dict, palette: list, bds_blocks: list,
                 fallbacks: dict | None = None, recoveries: dict | None = None) -> tuple[dict, dict, dict, dict]:
    java_defaults = {}
    java_states = set()
    for name, block in java.items():
        defaults = [state for state in block["states"] if state.get("default")]
        if len(defaults) != 1:
            raise ValueError(f"Expected one Java default for {name}")
        java_defaults[name] = string_states(defaults[0].get("properties", {}))
        for state in block["states"]:
            java_states.add(state_key(name, string_states(state.get("properties", {}))))
    if java_states != set(geyser):
        raise ValueError("Java report and Geyser state sets differ")

    palette_lookup = {}
    by_name = collections.defaultdict(list)
    for block in palette:
        name, states = block["name"], block["states"]
        key = (name, raw_state(states))
        if key in palette_lookup:
            raise ValueError(f"Duplicate palette state for {name}")
        palette_lookup[key] = states
        by_name[name].append(states)
    observed_defaults = {block["id"]: block["defaultStates"] for block in bds_blocks}
    if len(observed_defaults) != len(bds_blocks):
        raise ValueError("Duplicate BDS block identifiers")
    bedrock_defaults = {}
    for name, states in by_name.items():
        observed = observed_defaults.get(name)
        if not isinstance(observed, dict):
            raise ValueError(f"Missing BDS default for {name}")
        matches = [state for state in states if all(
            key in observed and type(observed[key]) is type(value) and observed[key] == value
            for key, value in state.items()
        )]
        if len(matches) != 1:
            raise ValueError(f"BDS default cannot be projected uniquely onto the target palette for {name}")
        bedrock_defaults[name] = string_states(matches[0])

    forward = collections.defaultdict(list)
    reverse_candidates = collections.defaultdict(lambda: collections.defaultdict(list))
    for java_state, mapping in sorted(geyser.items()):
        java_name, java_properties = parse_state(java_state)
        bedrock_name = "minecraft:" + mapping.get("bedrock_identifier", java_name.removeprefix("minecraft:"))
        raw = raw_state(mapping.get("state", {}))
        if (bedrock_name, raw) not in palette_lookup:
            raise ValueError(f"Geyser state is absent from the target palette: {java_state}")
        bedrock_properties = string_states(palette_lookup[(bedrock_name, raw)])
        forward[java_name].append((java_properties, bedrock_name, bedrock_properties))
        reverse_candidates[bedrock_name][tuple(sorted(bedrock_properties.items()))].append((java_name, java_properties))

    palette_states = {state_key(block["name"], string_states(block["states"])): string_states(block["states"])
                      for block in palette}
    for source, entry in sorted((fallbacks or {}).items()):
        bedrock_name, source_properties = parse_state(source)
        java_state = entry["javaState"]
        java_name, java_properties = parse_state(java_state)
        if source not in palette_states or java_state not in geyser:
            raise ValueError(f"Unknown reverse fallback state: {source} to {java_state}")
        mapping = geyser[java_state]
        target_name = "minecraft:" + mapping.get("bedrock_identifier", java_name.removeprefix("minecraft:"))
        target_raw = palette_lookup.get((target_name, raw_state(mapping.get("state", {}))))
        if target_raw is None or target_name != bedrock_name:
            raise ValueError(f"Reverse fallback changes block name: {source}")
        before = normalized_properties(source_properties)
        after = normalized_properties(string_states(target_raw))
        different = sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))
        if different != [entry["differentBedrockProperty"]]:
            raise ValueError(f"Reverse fallback must differ by exactly its recorded property: {source}")
        key = tuple(sorted(palette_states[source].items()))
        if key in reverse_candidates[bedrock_name]:
            raise ValueError(f"Reverse fallback conflicts with an exact mapping: {source}")
        reverse_candidates[bedrock_name][key].append((java_name, java_properties))

    for source, entry in sorted((recoveries or {}).items()):
        bedrock_name, _ = parse_state(source)
        java_state = entry["javaState"]
        if source not in palette_states or java_state not in geyser or not entry.get("reason"):
            raise ValueError(f"Invalid reverse recovery: {source}")
        java_name, java_properties = parse_state(java_state)
        key = tuple(sorted(palette_states[source].items()))
        if key in reverse_candidates[bedrock_name]:
            raise ValueError(f"Reverse recovery conflicts with an existing mapping: {source}")
        reverse_candidates[bedrock_name][key].append((java_name, java_properties))

    reverse = {}
    collisions = []
    for bedrock_name, states in sorted(reverse_candidates.items()):
        rows = []
        for properties, candidates in sorted(states.items()):
            def rank(candidate):
                name, values = candidate
                defaults = java_defaults[name]
                distance = sum(defaults.get(key) != value for key, value in values.items())
                return distance, name, tuple(sorted(values.items()))

            name, values = min(candidates, key=rank)
            if len(candidates) > 1:
                collisions.append({"bedrock": state_key(bedrock_name, dict(properties)), "candidateCount": len(candidates),
                                   "javaNames": sorted({candidate[0] for candidate in candidates})})
            rows.append((dict(properties), name, values))
        entry = compile_group(bedrock_name, rows, bedrock_defaults[bedrock_name])
        # EasyEdit applies reverse defaults to the Java result, not the Bedrock input.
        entry.pop("defaults", None)
        values = collections.defaultdict(set)
        for _, _, properties in rows:
            for key, value in properties.items():
                values[key].add(value)
        if values:
            entry["values"] = {key: sorted(items) for key, items in sorted(values.items())}
        reverse[bedrock_name] = entry
    result = {name: compile_group(name, rows, java_defaults[name]) for name, rows in sorted(forward.items())}
    report = {
        "javaBlockCount": len(result), "javaStateCount": len(java_states), "bedrockBlockCount": len(reverse),
        "reverseCollisionCount": len(collisions), "reverseCollisions": collisions,
        "intentionalReverseFallbacks": fallbacks or {},
        "reverseRecoveries": recoveries or {},
        "requiresReview": ["Tile data and other mappings with information loss", "Rotation and mirroring rules",
                           "Java tag semantics and legacy mappings"],
    }
    return result, reverse, bedrock_defaults, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("java-report", "geyser-blocks", "palette", "snapshot", "lock", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--fallbacks", type=Path, required=True)
    parser.add_argument("--recoveries", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("Output already exists")
        lock = read(args.lock)
        inputs = {"javaReport": args.java_report, "geyserBlocks": args.geyser_blocks, "palette": args.palette,
                  "bdsAddon": args.snapshot / "addon/game_data.json"}
        for key, path in inputs.items():
            if sha256(path) != lock["sha256"][key]:
                raise ValueError(f"Checksum mismatch for {key}")
        manifest = read(args.snapshot / "manifest.json")
        addon = read(inputs["bdsAddon"])
        if manifest["version"] != lock["bdsVersion"] or addon["sourceVersion"] != lock["bdsVersion"]:
            raise ValueError("BDS version does not match the source lock")
        palette = read(args.palette)
        if palette["sourceSha256"] != lock["sha256"]["canonicalPalette"]:
            raise ValueError("Canonical palette does not match the source lock")
        if (sha256(args.rules) != lock["localRules"]["sha256"] or sha256(args.fallbacks) != lock["reverseFallbacks"]["sha256"]
                or sha256(args.recoveries) != lock["reverseRecoveries"]["sha256"]):
            raise ValueError("Compatibility rules do not match the source lock")
        rules = read(args.rules)
        fallbacks = read(args.fallbacks)
        recoveries = read(args.recoveries)
        if any(data["stateVersion"] != lock["blockStateVersion"] for data in (rules, fallbacks, recoveries)):
            raise ValueError("Rules state version mismatch")
        forward, reverse, defaults, report = compile_data(
            read(args.java_report), read(args.geyser_blocks), palette["blocks"], addon["blockTypes"],
            fallbacks["states"], recoveries["states"]
        )
        report["tileRules"] = add_tile_rules(forward, reverse, rules)
        report["javaBlockAliases"] = add_block_aliases(forward, rules["aliases"]["blocks"])
        report["sourceLock"] = lock
        args.output.mkdir(parents=True)
        for name, data in (("java-to-bedrock.json", forward), ("bedrock-to-java.json", reverse),
                           ("bedrock-defaults.json", defaults), ("report.json", report)):
            (args.output / name).write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
                                           encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not compile block candidate: {error}\n")
    print(f"Compiled {report['javaStateCount']} Java states. Review {report['reverseCollisionCount']} reverse collisions.")


if __name__ == "__main__":
    main()
