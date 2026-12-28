#!/usr/bin/env python3
"""Report which collected Bedrock versions have pinned EasyEdit inputs."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from generate import read_json
from history import HISTORY, verify_inventory

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "sources/easyedit/geyser-26.3-1.26.70.json"
CODE = chr(96)


def report(catalog: dict, lock: dict, inventory: dict) -> tuple[bool, str]:
    channels = catalog["channels"]
    stable = channels["stable"]["version"]
    preview = channels["preview"]["version"]
    covered = stable == lock["bdsVersion"]
    targets = lock["targets"]
    lines = [
        "## EasyEdit coverage",
        "",
        f"- Collected stable BDS {CODE}{stable}{CODE}.",
        f"- Collected preview BDS {CODE}{preview}{CODE} has no approved mapping set.",
        f"- Pinned stable BDS {CODE}{lock['bdsVersion']}{CODE} uses Java {CODE}{lock['javaVersion']}{CODE} "
        f"and block state version {CODE}{lock['blockStateVersion']}{CODE}.",
        f"- Axolotl-PM {CODE}{targets['axolotlPm']}{CODE} and EasyEdit {CODE}{targets['easyEdit']}{CODE}.",
        "- Stable inputs match the collection." if covered else
        "- Stable inputs do not match the collection. Update the source lock and verify a new candidate.",
        "",
        "### Historical inventory",
        "",
    ]
    for version, entry in sorted(inventory["versions"].items(), key=lambda item: tuple(map(int, item[0].split("."))), reverse=True):
        lines.append(f"- {CODE}{version}{CODE} at {CODE}{entry['commit']}{CODE} has "
                     + ("a pinned archive awaiting behavioral review." if entry["status"] == "available"
                        else "blocked source files or license information."))
    lines.extend(["", "Generated candidates require review and matching BedrockEngineeringSuite evidence before publication.", ""])
    return covered, "\n".join(lines)


def candidate_report(candidate: Path) -> str:
    from generate import digest

    metadata = read_json(candidate / "source.json")
    reports = {}
    for name in ("blocks.json", "other.json"):
        path = candidate / "reports" / name
        if digest(path.read_bytes()) != metadata["reports"][name]:
            raise ValueError(f"Report checksum mismatch: {name}")
        reports[name] = read_json(path)
    blocks, other = reports["blocks.json"], reports["other.json"]
    lines = [
        "## Candidate mapping coverage",
        "",
        f"- Java states checked by the compiler: {blocks['javaStateCount']}.",
        f"- Distinct Bedrock blocks: {blocks['bedrockBlockCount']}.",
        f"- Reverse mapping collisions: {blocks['reverseCollisionCount']}.",
        f"- Intentional reverse fallbacks requiring review: {len(blocks.get('intentionalReverseFallbacks', {}))}.",
        f"- Legacy Java block aliases: {len(blocks.get('javaBlockAliases', []))}.",
        f"- Legacy entries reused from the seed: {len(other['reusedLegacy'])}.",
        f"- Missing legacy entries: {len(other['missingLegacy'])}.",
        f"- Legacy Java item aliases: {len(other.get('itemAliases', []))}.",
        f"- Inferred rotation blocks: {len(other['inferredRotationBlocks'])}.",
        f"- Blocks without rotation rules: {len(other['rotationBlocksWithoutRules'])}.",
        f"- Rejected rotation seeds: {len(other['rejectedRotationBlocks'])}.",
        f"- Item names absent from the BDS snapshot: {len(other['itemCoverage']['itemNamesNotObserved'])}.",
        f"- Additional legacy tag names: {len(other.get('tagCompatibility', {}).get('addedTags', []))}.",
        f"- Legacy tag members absent from the palette: "
        f"{sum(map(len, other.get('tagCompatibility', {}).get('rejectedMembers', {}).values()))}.",
        "",
        "### Review requirements",
        "",
    ]
    lines.extend(f"- {item}." for item in dict.fromkeys(blocks["requiresReview"] + other["requiresReview"]))
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--catalog", type=Path)
    source.add_argument("--candidate", type=Path)
    parser.add_argument("--lock", type=Path, default=LOCK)
    args = parser.parse_args()
    try:
        if args.candidate:
            covered, summary = True, candidate_report(args.candidate)
        else:
            covered, summary = report(read_json(args.catalog), read_json(args.lock), verify_inventory(HISTORY))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not report coverage: {error}\n")
    print(summary)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            output.write(summary)
    if args.catalog and "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"covered={str(covered).lower()}\n")
    if not covered:
        print("::warning::The collected stable version has no matching EasyEdit source lock.")


if __name__ == "__main__":
    main()
