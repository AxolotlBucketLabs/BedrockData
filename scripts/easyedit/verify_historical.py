#!/usr/bin/env python3
"""Check archived datasets with the matching historical server libraries."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from generate import state_version_int
from history import load_version, verify_inventory
from promote import PATCHES, ROOT, sha256

SERVERS = ROOT / "sources/easyedit/history/servers.json"
LOCK = ROOT / "sources/easyedit/geyser-26.3-1.26.70.json"


def command(*args: str, cwd: Path | None = None) -> bytes:
    result = subprocess.run([str(arg) for arg in args], cwd=cwd, capture_output=True)
    if result.returncode:
        message = (result.stdout + result.stderr).decode(errors="replace")[-1500:]
        raise ValueError(f"{args[0]} failed with exit code {result.returncode}: {message}")
    return result.stdout


def prepare(path: Path, repository: str, commit: str, composer: str) -> None:
    if not path.exists():
        command("git", "init", "--quiet", str(path))
        command("git", "-C", str(path), "remote", "add", "origin", repository)
        command("git", "-C", str(path), "fetch", "--quiet", "--depth", "1", "origin", commit)
        command("git", "-C", str(path), "checkout", "--quiet", "--detach", "FETCH_HEAD")
    if command("git", "-C", str(path), "rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError(f"Existing server checkout does not match {commit}")
    if not (path / "vendor/autoload.php").is_file():
        executable = shutil.which(composer)
        if executable is None:
            raise ValueError("Composer was not found")
        command(executable, "install", "--no-interaction", "--prefer-dist", "--no-scripts",
                "--no-plugins", "--ignore-platform-reqs", cwd=path)


def verify(servers: Path, plugin: Path, php: str, should_prepare: bool, composer: str) -> dict:
    pins = json.loads(SERVERS.read_text(encoding="utf-8"))
    inventory = verify_inventory()["versions"]
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    available = {version for version, entry in inventory.items() if entry["status"] == "available"}
    if set(pins["versions"]) != available:
        raise ValueError("Historical server pins do not match the available inventory")
    if command("git", "-C", str(plugin), "rev-parse", "HEAD").decode().strip() != lock["targets"]["easyEdit"]:
        raise ValueError("EasyEdit checkout does not match the source lock")
    for patch in PATCHES:
        command("git", "-C", str(plugin), "apply", "--reverse", "--check", str(ROOT / "integration/easyedit" / patch))
    results = {}
    with tempfile.TemporaryDirectory(prefix="easyedit-history-") as temp:
        for version, pin in sorted(pins["versions"].items()):
            server = servers / ("pm-historical-" + version)
            if should_prepare:
                servers.mkdir(parents=True, exist_ok=True)
                prepare(server, pins["repository"], pin["commit"], composer)
            head = command("git", "-C", str(server), "rev-parse", "HEAD").decode().strip()
            source = command("git", "-C", str(server), "show", "HEAD:src/data/bedrock/block/BlockStateData.php")
            if head != pin["commit"] or hashlib.sha256(source).hexdigest() != pin["blockStateSourceSha256"]:
                raise ValueError(f"Server source does not match the pin for {version}")
            code = r"require $argv[1]; echo \pocketmine\data\bedrock\block\BlockStateData::CURRENT_VERSION;"
            actual = command(php, "-r", code, str(server / "vendor/autoload.php")).decode().strip()
            if actual != str(state_version_int(version)):
                raise ValueError(f"Server block state version does not match {version}")
            dataset = Path(temp) / version
            dataset.mkdir()
            for name, data in load_version(version, inventory[version]).items():
                (dataset / name).write_bytes(data)
            command(php, "-d", "memory_limit=1G", str(ROOT / "tests/easyedit/verify_history.php"),
                    str(server), str(plugin), str(dataset), actual)
            diagnostics = json.loads(command(
                php, "-d", "memory_limit=1G", str(ROOT / "tests/easyedit/audit_historical.php"),
                str(server), str(plugin), str(dataset), actual))
            results[version] = {"serverCommit": head, "archiveSha256": inventory[version]["archiveSha256"],
                                "representativeChecksPassed": True, "diagnostics": diagnostics}
    return {"schemaVersion": 1, "serverPinsSha256": sha256(SERVERS), "easyEdit": lock["targets"]["easyEdit"],
            "patchSha256": {patch: sha256(ROOT / "integration/easyedit" / patch) for patch in PATCHES},
            "testSha256": sha256(ROOT / "tests/easyedit/verify_history.php"),
            "auditSha256": sha256(ROOT / "tests/easyedit/audit_historical.php"),
            "scope": "Historical server libraries with pinned current EasyEdit translators. Diagnostic differences and errors require review. No live historical server or client was tested.",
            "versions": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("servers", "plugin", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--php", default="php")
    parser.add_argument("--composer", default="composer")
    parser.add_argument("--prepare", action="store_true", help="Fetch missing pinned checkouts and install test dependencies")
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("Output already exists")
        result = verify(args.servers.resolve(), args.plugin.resolve(), args.php, args.prepare, args.composer)
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(result, output, indent=2, sort_keys=True)
            output.write("\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Historical verification failed: {error}\n")
    print(f"Historical checks passed for {len(result['versions'])} versions.")


if __name__ == "__main__":
    main()
