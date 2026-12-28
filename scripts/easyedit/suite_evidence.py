"""Bind BedrockEngineeringSuite runs to the candidate and patched PHAR."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from generate import FILES
from promote import PATCHES, ROOT, sha256

SUITE_SHA256 = "63c00ea9eb0780d4f698ec8bd146128a10445b0a2f605474b9cba94fdb1ed081"
SUITE_VERSION = "BedrockEngineeringSuite v0.10.0"
PATCHED_FILES = (
    "convert/TileConvertor.php",
    "convert/ItemConvertor.php",
    "utils/RepoManager.php",
    "utils/RepoDataset.php",
)
SUITE_REPORT = ROOT / "docs/easyedit-suite-validation.json"
MODES = ("offline", "online", "fallback")


def bundle_identity(source: Path, export: Path, plugin: Path, phar: Path, suite: Path, php: str) -> dict:
    if sha256(suite) != SUITE_SHA256:
        raise ValueError("Suite executable does not match the pinned release")
    metadata = json.loads((source / "source.json").read_text(encoding="utf-8"))
    provenance = json.loads((export / "provenance.json").read_text(encoding="utf-8"))
    if metadata.get("kind") != "generated-candidate" or provenance.get("source") != metadata:
        raise ValueError("Export does not match the generated candidate")
    for name in (*FILES, "LICENSE", "NOTICE.md"):
        if sha256(source / name) != metadata["files"][name] or sha256(export / name) != metadata["files"][name]:
            raise ValueError(f"Candidate or export checksum mismatch for {name}")
    for name in ("blocks.json", "other.json"):
        if sha256(source / "reports" / name) != metadata["reports"][name]:
            raise ValueError(f"Candidate report checksum mismatch for {name}")
    for patch in PATCHES:
        subprocess.run(["git", "-C", str(plugin), "apply", "--reverse", "--check",
                        str(ROOT / "integration/easyedit" / patch)], check=True, capture_output=True)
    code = r'''
$phar = new Phar($argv[1]);
foreach (array_slice($argv, 3) as $name) {
    $entry = $phar[$name] ?? null;
    if ($entry === null || hash("sha256", $entry->getContent()) !== hash_file("sha256", $argv[2] . "/" . $name)) {
        throw new RuntimeException("PHAR source mismatch: " . $name);
    }
}
'''
    paths = ["src/platz1de/EasyEdit/" + name for name in PATCHED_FILES]
    subprocess.run([php, "-r", code, str(phar), str(plugin), *paths], check=True, capture_output=True)
    # The index in the PHAR must be the same one used for the local HTTP test.
    code = r'''
$phar = new Phar($argv[1]);
foreach (array_slice($argv, 3) as $name) {
    if (hash("sha256", $phar[$name]->getContent()) !== hash_file("sha256", $argv[2] . "/" . basename($name))) {
        throw new RuntimeException("PHAR export mismatch: " . $name);
    }
}
'''
    subprocess.run([php, "-r", code, str(phar), str(export), "resources/repo/dataRepo.json",
                    *("resources/repo/" + name for name in FILES)], check=True, capture_output=True)
    return {"sourceManifestSha256": sha256(source / "source.json"), "targets": metadata["sourceLock"]["targets"],
            "patchSha256": {name: sha256(ROOT / "integration/easyedit" / name) for name in PATCHES},
            "pharSha256": sha256(phar), "suite": SUITE_VERSION, "suiteSha256": SUITE_SHA256}


def verify_report(report: dict, source: Path) -> None:
    from verify_schematics import canonical_state, validate_results

    metadata = json.loads((source / "source.json").read_text(encoding="utf-8"))
    identity = report["identity"]
    if (report.get("schemaVersion") != 1 or identity.get("sourceManifestSha256") != sha256(source / "source.json")
            or identity.get("targets") != metadata["sourceLock"]["targets"]
            or identity.get("suite") != SUITE_VERSION or identity.get("suiteSha256") != SUITE_SHA256
            or not re.fullmatch(r"[0-9a-f]{64}", identity.get("pharSha256", ""))
            or identity.get("patchSha256") != {name: sha256(ROOT / "integration/easyedit" / name) for name in PATCHES}):
        raise ValueError("Suite evidence does not match the candidate and patches")
    golem = report["golem"]
    if golem.get("schemaVersion") != 2 or golem.get("identity") != identity or golem.get("suite") != SUITE_VERSION:
        raise ValueError("Golem evidence identity mismatch")
    if set(golem["results"]) != set(MODES) or set(report["schematics"]) != set(MODES):
        raise ValueError("Suite evidence must cover all data modes")
    tags = json.loads((source / "block-tags.json").read_text(encoding="utf-8"))
    visual_names = ["minecraft:oak_stairs", "minecraft:red_bed", "minecraft:red_bed", "minecraft:red_banner",
                    "minecraft:red_wall_banner", "minecraft:blue_shulker_box", "minecraft:potted_dandelion",
                    "minecraft:chest"]
    for mode in MODES:
        clients = golem["results"][mode]["clients"]
        paths = golem["results"][mode]["httpPaths"]
        if len(clients) != 2 or any(c.get("spawned") is not True or c.get("closed") is not True
                                    or c.get("transport") != "raknet" or c.get("clientInputPackets", 0) <= 0
                                    or c.get("attempts", 0) not in (1, 2, 3) for c in clients):
            raise ValueError(f"Incomplete Golem connection evidence for {mode}")
        if (mode == "offline" and paths) or (mode != "offline" and len(set(paths)) != 8):
            raise ValueError(f"Unexpected Golem HTTP evidence for {mode}")
        schematic = report["schematics"][mode]
        if (schematic.get("schemaVersion") != 2 or schematic.get("suite") != SUITE_VERSION
                or schematic.get("identity") != identity or schematic.get("mode") != mode
                or schematic.get("httpRequests") != (0 if mode == "offline" else 8)):
            raise ValueError(f"Schematic evidence identity or mode mismatch for {mode}")
        results = schematic["schematics"]
        validate_results(results)
        visual = results["visual"]
        if ([canonical_state(block)[0] for block in visual["blocks"]] != visual_names
                or visual["items"] != [["minecraft:diamond", 3]]
                or visual["tilePositions"] != [[1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0], [5, 0, 0], [7, 0, 0]]):
            raise ValueError(f"Visual fixture serialization mismatch for {mode}")
        tag = results["tag"]["blocks"]
        if len(tag) != 1 or canonical_state(tag[0])[0] not in tags["chests"]:
            raise ValueError(f"Tag lookup evidence mismatch for {mode}")


def collect(source: Path, golem: Path, schematics: dict[str, Path]) -> dict:
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    network = read(golem)
    report = {"schemaVersion": 1, "identity": network["identity"], "golem": network,
              "schematics": {mode: read(schematics[mode]) for mode in MODES},
              "limitations": ["Golem verifies protocol and serialized schematic data. It does not render the game or verify in-world persistence."]}
    verify_report(report, source)
    return report
