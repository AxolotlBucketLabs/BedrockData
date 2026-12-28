#!/usr/bin/env python3
"""Prepare pinned inputs for a local EasyEdit mapping review candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from compile_other import tree_hash
from generate import state_version_int


def verify(path: Path, expected: str, algorithm: str = "sha256") -> None:
    digest = hashlib.new(algorithm, path.read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError(f"{algorithm} mismatch for {path.name}")


def download(url: str, path: Path, expected: str, algorithm: str = "sha256") -> None:
    if not url.startswith("https://"):
        raise ValueError("Source URLs must use HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": "BedrockData-EasyEdit"})
    with urllib.request.urlopen(request, timeout=120) as response, path.open("wb") as output:
        shutil.copyfileobj(response, output)
    verify(path, expected, algorithm)


def prepare(lock_path: Path, output: Path, java: str, php: str, server: Path) -> None:
    if output.exists():
        raise ValueError("Output already exists")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    sources, hashes = lock["sources"], lock["sha256"]
    revision = subprocess.check_output(["git", "-C", str(server), "rev-parse", "HEAD"], text=True).strip()
    if revision != lock["targets"]["axolotlPm"]:
        raise ValueError("Axolotl-PM checkout does not match the source lock")
    version = subprocess.check_output([
        php, "-r", "require $argv[1]; echo \\pocketmine\\data\\bedrock\\block\\BlockStateData::CURRENT_VERSION;",
        str((server / "vendor/autoload.php").resolve())
    ], text=True).strip()
    if version != str(state_version_int(lock["blockStateVersion"])):
        raise ValueError("Axolotl-PM block state version does not match the source lock")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        stage = work / "inputs"
        stage.mkdir()
        for key, file in (("geyserArchive", "geyser.zip"), ("bedrockArchive", "bds.zip"),
                          ("canonicalPalette", "canonical.nbt"), ("javaLegacy", "legacy.json")):
            hash_key = "bdsArchive" if key == "bedrockArchive" else key
            download(sources[key], work / file, hashes[hash_key])
        download(sources["javaServer"], work / "server.jar", sources["javaServerSha1"], "sha1")
        with zipfile.ZipFile(work / "geyser.zip") as archive:
            for member, name, key in (("data/blocks_debug.json", "geyser-blocks.json", "geyserBlocks"),
                                      ("mappings/items.json", "geyser-items.json", "geyserItems")):
                (stage / name).write_bytes(archive.read(member))
                verify(stage / name, hashes[key])
        snapshot = stage / "snapshot"
        (snapshot / "addon").mkdir(parents=True)
        prefix = f"data/versions/stable/{lock['bdsVersion']}"
        with zipfile.ZipFile(work / "bds.zip") as archive:
            for name in ("manifest.json", "addon/game_data.json"):
                (snapshot / name).write_bytes(archive.read(f"{prefix}/{name}"))
        verify(snapshot / "addon/game_data.json", hashes["bdsAddon"])
        shutil.copyfile(work / "legacy.json", stage / "legacy.json")
        palette_script = Path(__file__).resolve().with_name("read_palette.php")
        subprocess.run([php, "-d", "memory_limit=1G", str(palette_script), str(server.resolve()),
                        str(work / "canonical.nbt"), str(stage / "palette.json")], check=True)
        verify(stage / "palette.json", hashes["palette"])
        data_dir = work / "java-data"
        data_dir.mkdir()
        reports = work / "java-output"
        subprocess.run([java, "-DbundlerMainClass=net.minecraft.data.Main", "-jar", str(work / "server.jar"),
                        "--reports", "--server", "--output", str(reports.resolve())], cwd=data_dir, check=True)
        shutil.copyfile(reports / "reports/blocks.json", stage / "java-report.json")
        shutil.copytree(reports / "data/minecraft/tags/block", stage / "java-tags")
        verify(stage / "java-report.json", hashes["javaReport"])
        if tree_hash(stage / "java-tags") != hashes["javaBlockTags"]:
            raise ValueError("Java block tag tree checksum mismatch")
        stage.rename(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--java", required=True, help="Java 25 executable for the pinned Java server")
    parser.add_argument("--php", default="php")
    parser.add_argument("--axolotl-pm", type=Path, required=True, help="Pinned server checkout with Composer dependencies")
    args = parser.parse_args()
    try:
        prepare(args.lock, args.output.resolve(), args.java, args.php, args.axolotl_pm)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Could not prepare inputs: {error}\n")


if __name__ == "__main__":
    main()
