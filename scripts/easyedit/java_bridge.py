#!/usr/bin/env python3
"""Review Java block-state transitions between two generated reports.

ViaVersion diff rules may supply explicit mappings. Results are review data,
not a guarantee of equivalent in-game behavior.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
from pathlib import Path


def identifier(value: str) -> str:
    if not isinstance(value, str) or not value or any(c in value for c in "[],= "):
        raise ValueError(f"Invalid block identifier: {value!r}")
    return value if ":" in value else "minecraft:" + value


def state(name: str, properties: dict[str, str]) -> str:
    suffix = ",".join(f"{key}={value}" for key, value in sorted(properties.items()))
    return name + (f"[{suffix}]" if suffix else "")


def parse_rule_state(value: str) -> tuple[str, dict[str, str]]:
    if not isinstance(value, str):
        raise ValueError(f"Invalid rule state: {value!r}")
    name, bracket, suffix = value.partition("[")
    # ViaVersion uses "block[" to copy all source properties.
    if bracket and not suffix:
        return identifier(name), {}
    if bracket and not suffix.endswith("]"):
        raise ValueError(f"Invalid rule state: {value}")
    properties = {}
    if bracket and suffix[:-1]:
        for pair in suffix[:-1].split(","):
            key, separator, item = pair.partition("=")
            if not separator or not key or not item or key in properties or any(c in key + item for c in "[]="):
                raise ValueError(f"Invalid rule state: {value}")
            properties[key] = item
    return identifier(name), properties


def read_report(report: dict) -> dict:
    """Index valid states and defaults without relying on version-specific numeric IDs."""
    blocks = {}
    for raw_name, block in sorted(report.items()):
        name = identifier(raw_name)
        if name in blocks:
            raise ValueError(f"Duplicate block: {name}")
        states, defaults = set(), []
        for entry in block["states"]:
            properties = entry.get("properties", {})
            if not isinstance(properties, dict) or any(
                not isinstance(k, str) or not isinstance(v, str) or not k or not v
                for k, v in properties.items()
            ):
                raise ValueError(f"Invalid properties for {name}")
            key = tuple(sorted(properties.items()))
            if key in states:
                raise ValueError(f"Duplicate state for {name}")
            states.add(key)
            if entry.get("default") is True:
                defaults.append(dict(key))
        if len(defaults) != 1:
            raise ValueError(f"Expected exactly one default state for {name}")
        blocks[name] = {"states": states, "default": defaults[0]}
    return blocks


def read_rules(diff: dict, source: dict) -> dict:
    """Read ViaVersion blockstates rules. Other registries are intentionally ignored."""
    rules = collections.defaultdict(list)
    for key, value in sorted(diff.get("blockstates", {}).items()):
        name, selector = parse_rule_state(key)
        if name not in source:
            raise ValueError(f"Rule refers to unknown source block: {key}")
        if not any(all(dict(s).get(k) == v for k, v in selector.items()) for s in source[name]["states"]):
            raise ValueError(f"Rule matches no source state: {key}")
        if isinstance(value, str):
            value = {"to": value}
        if not isinstance(value, dict) or set(value) - {"to", "rename", "remap"} or "to" not in value:
            raise ValueError(f"Unsupported rule for {key}")
        if value["to"] == "":
            if len(value) != 1:
                raise ValueError(f"Unmapped rule has extra fields: {key}")
            target = None
        else:
            target = parse_rule_state(value["to"])
        rename, remap = value.get("rename", {}), value.get("remap", {})
        if not isinstance(rename, dict) or not isinstance(remap, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in rename.items()
        ) or any(not isinstance(k, str) or not isinstance(v, dict) or any(
            not isinstance(a, str) or not isinstance(b, str) for a, b in v.items()
        ) for k, v in remap.items()):
            raise ValueError(f"Invalid property mapping for {key}")
        rules[name].append((selector, target, rename, remap))
    return rules


def read_materials(values: dict) -> list:
    """Read whole-word ViaVersion material substitutions."""
    if not isinstance(values, dict):
        raise ValueError("Invalid material substitutions")
    result = []
    for name, value in sorted(values.items()):
        if isinstance(value, str):
            value = {"to": value}
        if not isinstance(value, dict) or set(value) - {"to", "words"}:
            raise ValueError(f"Invalid material substitution: {name}")
        target, words = value.get("to"), value.get("words", {})
        if not name or not isinstance(target, str) or not target or not isinstance(words, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in words.items()
        ):
            raise ValueError(f"Invalid material substitution: {name}")
        result.append((name.split("_"), target, words))
    return result


def material_target(name: str, materials: list) -> str | None:
    """Return an unambiguous whole-word substitution, if one exists."""
    namespace, path = name.split(":", 1)
    parts = re.split(r"([_./])", path)
    words = parts[::2]
    matches = [(key, target, extra) for key, target, extra in materials
               if any(words[i:i + len(key)] == key for i in range(len(words)))]
    if not matches:
        return None
    longest = max(len(key) for key, _, _ in matches)
    matches = [entry for entry in matches if len(entry[0]) == longest]
    if len(matches) != 1:
        return None
    key, target, extra = matches[0]
    output, index = [], 0
    while index < len(words):
        if words[index:index + len(key)] == key:
            output.append(target)
            index += len(key)
        else:
            output.append(extra.get(words[index], words[index]))
            index += 1
        if index < len(words):
            output.append(parts[index * 2 - 1])
    return namespace + ":" + "".join(output)


def bridge(source: dict, target: dict, diff: dict) -> dict:
    rules = read_rules(diff, source)
    materials = read_materials(diff.get("materials", {}))
    results = {}
    for name, block in sorted(source.items()):
        replacement = material_target(name, materials) if name not in target and name not in rules else None
        for properties in sorted(block["states"]):
            original = dict(properties)
            substituted = False
            matches = [rule for rule in rules.get(name, ())
                       if all(original.get(k) == v for k, v in rule[0].items())]
            if matches:
                specificity = max(len(rule[0]) for rule in matches)
                matches = [rule for rule in matches if len(rule[0]) == specificity]
                if len(matches) != 1:
                    raise ValueError(f"Ambiguous rules for {state(name, original)}")
                _, destination, rename, remap = matches[0]
                if destination is None:
                    results[state(name, original)] = {"status": "unsupported", "reason": "explicitly unmapped"}
                    continue
                target_name, overrides = destination
                mapped = {}
                for key, value in original.items():
                    new_key = rename.get(key, key)
                    if new_key in mapped:
                        raise ValueError(f"Property rename collision for {name}: {new_key}")
                    mapped[new_key] = remap.get(key, {}).get(value, value)
                mapped.update(overrides)
            else:
                target_name, mapped = name, original.copy()
                if replacement in target:
                    target_name = replacement
                    substituted = True
            if target_name not in target:
                results[state(name, original)] = {"status": "unsupported", "reason": "target block missing"}
                continue
            target_block = target[target_name]
            target_keys = set(target_block["default"])
            dropped = sorted(set(mapped) - target_keys)
            mapped = {k: v for k, v in mapped.items() if k in target_keys}
            added = sorted(target_keys - set(mapped))
            for key in added:
                mapped[key] = target_block["default"][key]
            if tuple(sorted(mapped.items())) not in target_block["states"]:
                results[state(name, original)] = {"status": "unsupported", "reason": "target state missing"}
                continue
            destination = state(target_name, mapped)
            status = "lossy" if dropped or substituted else "exact" if destination == state(name, original) else "mapped"
            results[state(name, original)] = {"status": status, "target": destination,
                                               "droppedProperties": dropped, "defaultedProperties": added}
            if substituted:
                results[state(name, original)]["reason"] = "material substitution"
    # Distinct source states can converge after properties are removed or
    # remapped. Flag all such mappings even when one looks unchanged.
    destinations = collections.defaultdict(list)
    for origin, result in results.items():
        if "target" in result:
            destinations[result["target"]].append(origin)
    for origins in destinations.values():
        if len(origins) > 1:
            for origin in origins:
                results[origin]["status"] = "lossy"
                results[origin]["collisionCount"] = len(origins)
    return results


def compare_mcmeta(blocks: dict, snapshot: dict) -> list:
    """Compare mcmeta summary/blocks/data.json with a generated Java report."""
    normalized = {}
    for name, value in snapshot.items():
        key = identifier(name)
        if key in normalized or not isinstance(value, list) or len(value) != 2:
            raise ValueError(f"Invalid or duplicate mcmeta block: {name}")
        domains, defaults = value
        if not isinstance(domains, dict) or not isinstance(defaults, dict) or any(
            not isinstance(values, list) or not all(isinstance(v, str) for v in values)
            for values in domains.values()
        ):
            raise ValueError(f"Invalid mcmeta properties: {name}")
        normalized[key] = (domains, defaults)
    differences = []
    for name in sorted(set(blocks) | set(normalized)):
        if name not in blocks or name not in normalized:
            differences.append({"block": name, "reason": "missing from " +
                                ("report" if name not in blocks else "mcmeta")})
            continue
        properties, defaults = normalized[name]
        expected = blocks[name]["default"]
        domains = collections.defaultdict(set)
        for entry in blocks[name]["states"]:
            for key, value in entry:
                domains[key].add(value)
        if dict(domains) != {k: set(v) for k, v in properties.items()} or expected != defaults:
            differences.append({"block": name, "reason": "properties or defaults differ"})
    return differences


def attach_bedrock(mappings: dict, geyser: dict) -> dict:
    """Join target Java states to a pinned Geyser block mapping for review."""
    counts = collections.Counter()
    for result in mappings.values():
        if "target" not in result:
            continue
        target = result["target"]
        if target not in geyser:
            result["bedrockStatus"] = "missing"
        else:
            entry = geyser[target]
            if not isinstance(entry, dict) or not isinstance(entry.get("state", {}), dict):
                raise ValueError(f"Invalid Geyser mapping for {target}")
            name = target.partition("[")[0]
            result["bedrock"] = {"name": identifier(entry.get("bedrock_identifier", name.removeprefix("minecraft:"))),
                                 "state": entry.get("state", {})}
            result["bedrockStatus"] = "mapped"
        counts[result["bedrockStatus"]] += 1
    return dict(sorted(counts.items()))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-report", type=Path, required=True)
    parser.add_argument("--target-report", type=Path, required=True)
    parser.add_argument("--source-version", required=True)
    parser.add_argument("--target-version", required=True)
    parser.add_argument("--via-diff", type=Path, help="ViaVersion diff in source-to-target direction")
    parser.add_argument("--mcmeta-target", type=Path, help="Matching mcmeta summary blocks data.json")
    parser.add_argument("--target-geyser", type=Path, help="Geyser blocks_debug.json for the target Java version")
    parser.add_argument("--output", type=Path, required=True, help="Review summary JSON")
    parser.add_argument("--mappings", type=Path, help="Optional full state mapping JSON")
    parser.add_argument("--strict", action="store_true", help="Exit unsuccessfully for losses, gaps or mcmeta differences")
    args = parser.parse_args()
    try:
        source, target = read_report(load(args.source_report)), read_report(load(args.target_report))
        mappings = bridge(source, target, load(args.via_diff) if args.via_diff else {})
        inputs = {"sourceReport": digest(args.source_report), "targetReport": digest(args.target_report)}
        if args.via_diff:
            inputs["viaDiff"] = digest(args.via_diff)
        comparison = None
        if args.mcmeta_target:
            inputs["mcmetaTarget"] = digest(args.mcmeta_target)
            comparison = compare_mcmeta(target, load(args.mcmeta_target))
        bedrock_counts = None
        if args.target_geyser:
            inputs["targetGeyser"] = digest(args.target_geyser)
            bedrock_counts = attach_bedrock(mappings, load(args.target_geyser))
        counts = dict(sorted(collections.Counter(item["status"] for item in mappings.values()).items()))
        summary = {"schemaVersion": 1, "sourceVersion": args.source_version, "targetVersion": args.target_version,
                   "inputsSha256": inputs, "stateCounts": counts, "mcmetaDifferences": comparison,
                   "bedrockCounts": bedrock_counts,
                   "limitations": ["State validity does not establish equivalent behavior.",
                                   "Version labels and diff direction must be checked by the reviewer."]}
        outputs = [p.resolve() for p in (args.output, args.mappings) if p]
        inputs_paths = {p.resolve() for p in (args.source_report, args.target_report, args.via_diff,
                                               args.mcmeta_target, args.target_geyser) if p}
        if len(set(outputs)) != len(outputs) or any(p in inputs_paths for p in outputs):
            raise ValueError("Output paths must be distinct from each other and from inputs")
        if args.mappings:
            args.mappings.write_text(json.dumps(mappings, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        args.output.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(counts, sort_keys=True))
        if args.strict and (counts.get("lossy", 0) or counts.get("unsupported", 0)
                            or comparison or (bedrock_counts or {}).get("missing", 0)):
            parser.exit(1, "Review contains losses or differences. See the summary.\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not review Java transitions: {error}\n")


if __name__ == "__main__":
    main()
