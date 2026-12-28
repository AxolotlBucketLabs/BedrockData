#!/usr/bin/env python3
"""Exercise EasyEdit schematic import, transforms and export through Golem."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from generate import FILES
from verify_golem import DEFAULT_LOCK, ROOT, SUITE_SHA256, free_udp_port
from suite_evidence import SUITE_VERSION, bundle_identity


def validate_results(results: dict) -> None:
    stairs = "minecraft:oak_stairs[facing={},half=bottom,shape=straight,waterlogged=false]"
    chest = "minecraft:chest[facing={},type=single,waterlogged=false]"
    expected = {
        "baseline": ([stairs.format("east"), chest.format("north"), "minecraft:stone"], [1, 0, 0], (3, 1)),
        "rotated": ([stairs.format("south"), chest.format("east"), "minecraft:stone"], [0, 0, 1], (1, 3)),
        "transformed": ([stairs.format("south"), chest.format("west"), "minecraft:stone"], [0, 0, 1], (1, 3)),
    }
    expected["restored"] = expected["baseline"]
    for name, (blocks, position, dimensions) in expected.items():
        result = results[name]
        if (result["blocks"] != blocks or result["tilePositions"] != [position]
                or result["items"] != [["minecraft:diamond", 3]]
                or (result["width"], result["length"]) != dimensions or result["height"] != 1):
            raise RuntimeError(f"Unexpected blocks, orientation or container data in {name}")
    if results["baseline"] != results["restored"]:
        raise RuntimeError("Inverse transformations did not restore the original schematic")


def canonical_state(state: str) -> tuple[str, tuple[str, ...]]:
    name, separator, properties = state.partition("[")
    return name, tuple(sorted(properties.rstrip("]").split(","))) if separator else ()


def validate_visual(actual: dict, expected: dict) -> None:
    if ([canonical_state(state) for state in actual["blocks"]]
            != [canonical_state(state) for state in expected["blocks"]]
            or actual["items"] != expected["items"]
            or actual["tilePositions"] != [[1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0], [5, 0, 0], [7, 0, 0]]):
        raise RuntimeError("Visual fixture did not preserve block states and container data")


def export_server(export: Path, mode: str):
    index = json.loads((export / "dataRepo.json").read_text(encoding="utf-8"))
    resources = {}
    requests = []
    for key, entry in index.items():
        if key == "version":
            continue
        for name in FILES:
            suffix = entry[name[:-5]].split("/versions/", 1)[1]
            route = "/versions/" + suffix
            entry[name[:-5]] = route
            resources[route] = (export / "versions" / suffix).read_bytes()
            if mode == "fallback" and name == "block-tags.json":
                entry[name[:-5]] = "/missing.json"
    resources["/dataRepo.json"] = json.dumps(index).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            data = resources.get(self.path)
            if data is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *values):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    base = f"http://127.0.0.1:{server.server_port}"
    # EasyEdit expects absolute URLs in the manifest.
    for key, entry in index.items():
        if key != "version":
            for name in FILES:
                entry[name[:-5]] = base + entry[name[:-5]]
    resources["/dataRepo.json"] = json.dumps(index).encode()
    return server, base, requests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("server", "plugin", "phar", "suite", "export", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--php", default="php")
    parser.add_argument("--mode", choices=("offline", "online", "fallback"), default="offline")
    args = parser.parse_args()
    for name in ("server", "plugin", "phar", "suite", "export", "source", "output"):
        setattr(args, name, getattr(args, name).resolve())
    if args.output.exists() or hashlib.sha256(args.suite.read_bytes()).hexdigest() != SUITE_SHA256:
        parser.error("Use a new output directory and the pinned Golem executable")
    lock = json.loads(args.lock.read_text(encoding="utf-8"))
    for path, key in ((args.server, "axolotlPm"), (args.plugin, "easyEdit")):
        revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if revision != lock["targets"][key]:
            parser.error(f"{key} checkout does not match the source lock")
    check_phar = r'''
$phar = new Phar($argv[1]);
foreach (array_slice($argv, 3) as $name) {
    $entry = $phar["resources/repo/" . $name] ?? null;
    if ($entry === null || hash("sha256", $entry->getContent()) !== hash_file("sha256", $argv[2] . "/" . $name)) {
        throw new RuntimeException("Bundled file mismatch: " . $name);
    }
}
'''
    subprocess.run([args.php, "-r", check_phar, str(args.phar), str(args.export), "dataRepo.json", *FILES], check=True)
    identity = bundle_identity(args.source, args.export, args.plugin, args.phar, args.suite, args.php)
    args.output.mkdir(parents=True)
    folder = args.output
    (folder / "plugins").mkdir()
    data = folder / "plugin_data/EasyEdit"
    (data / "schematics").mkdir(parents=True)
    shutil.copyfile(args.phar, folder / "plugins/EasyEdit.phar")
    config = (args.plugin / "resources/config.yml").read_text(encoding="utf-8")
    config, count = re.subn(r"^download-data:.*$", f"download-data: {'false' if args.mode == 'offline' else 'true'}",
                            config, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Cannot disable data downloads")
    pm_config = (args.server / "resources/pocketmine.yml").read_text(encoding="utf-8")
    pm_config, count = re.subn(r"^  name: nethernet,raknet[ \t]*$", "  name: raknet", pm_config, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Cannot restrict the server to RakNet")
    (folder / "pocketmine.yml").write_text(pm_config, encoding="utf-8")
    port = free_udp_port()
    (folder / "server.properties").write_text(
        f"server-ip=127.0.0.1\nserver-port={port}\nenable-ipv6=off\nxbox-auth=off\n"
        "gamemode=creative\nforce-gamemode=on\n", encoding="utf-8")
    fixture = ROOT / "tests/easyedit/schematic_fixture.php"
    subprocess.run([args.php, str(fixture), str(args.server), "make", str(data / "schematics/fixture.schem")], check=True)
    subprocess.run([args.php, str(fixture), str(args.server), "make-visual", str(data / "schematics/visual.schem")],
                   check=True)
    http, base, requests = export_server(args.export, args.mode)
    config, count = re.subn(r"^data-source:.*$", f'data-source: "{base}/dataRepo.json"', config, flags=re.MULTILINE)
    if count != 1:
        http.server_close()
        raise ValueError("Cannot set the data source")
    (data / "config.yml").write_text(config, encoding="utf-8")
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    log_path = folder / "server.log"
    with log_path.open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [args.php, str(args.server / "src/PocketMine.php"), "--no-wizard", "--disable-ansi",
             f"--data={folder}", f"--plugins={folder / 'plugins'}"],
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, text=True)
        try:
            for _ in range(180):
                if server.poll() is not None:
                    raise RuntimeError("Server exited before startup")
                if "Done (" in log_path.read_text(encoding="utf-8", errors="replace"):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Server startup timed out")
            server.stdin.write("op BedrockDataTest\n")
            server.stdin.flush()
            commands = ["//loadschematic fixture", "//saveschematic baseline", "//rotate",
                        "//saveschematic rotated", "//flip east", "//saveschematic transformed",
                        "//flip east", "//rotate", "//rotate", "//rotate", "//saveschematic restored",
                        "//loadschematic visual", "//saveschematic visual-result",
                        "//pos1 256 100 256", "//pos2 256 100 256", "//set #chests",
                        "//copy", "//saveschematic tag-result"]
            scenario = []
            for command in commands:
                scenario.extend([{"op": "chat", "message": command}, {"op": "wait", "duration": "4s"}])
            scenario.append({"op": "quit"})
            client = subprocess.Popen(
                [str(args.suite), "golem", "network", "--server", f"127.0.0.1:{port}", "--auth", "none",
                 "--name", "BedrockDataTest", "--follow-transfers=false", "--connect-timeout", "45s", "--timeout", "20s"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 60
                while "BedrockDataTest joined the game" not in log_path.read_text(encoding="utf-8", errors="replace"):
                    if client.poll() is not None or server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("Golem did not finish joining the world")
                    time.sleep(0.5)
                time.sleep(2)
                stdout, stderr = client.communicate("".join(json.dumps(item) + "\n" for item in scenario), timeout=180)
                result = subprocess.CompletedProcess(client.args, client.returncode, stdout, stderr)
            finally:
                if client.poll() is None:
                    client.kill()
                    client.communicate()
            if result.returncode:
                raise RuntimeError(f"Golem failed: {result.stderr[-1000:]}")
            responses = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            if not all(item.get("ok") for item in responses) or len(responses) != len(scenario) + 1:
                raise RuntimeError("Golem scenario did not complete")
        finally:
            if server.poll() is None:
                try:
                    server.stdin.write("stop\n")
                    server.stdin.flush()
                    server.wait(timeout=30)
                except (BrokenPipeError, subprocess.TimeoutExpired):
                    server.kill()
                    server.wait()
            http.shutdown()
            http.server_close()
            thread.join()
    logs = log_path.read_text(encoding="utf-8", errors="replace")
    if args.mode == "offline" and requests:
        raise RuntimeError("Offline mode requested remote data")
    if args.mode == "online" and "/dataRepo.json" not in requests:
        raise RuntimeError("Online mode did not request the index")
    if args.mode == "online" and len(set(requests)) != len(FILES) + 1:
        raise RuntimeError("Online mode did not request every data file")
    if args.mode == "fallback" and ("/missing.json" not in requests or "Using bundled conversion data" not in logs):
        raise RuntimeError("Incomplete data did not trigger bundled fallback")
    results = {}
    for name in ("baseline", "rotated", "transformed", "restored"):
        path = data / "schematics" / (name + ".schem")
        result = subprocess.check_output(
            [args.php, str(fixture), str(args.server), "inspect", str(path)], text=True)
        results[name] = json.loads(result)
    validate_results(results)
    visual = json.loads(subprocess.check_output(
        [args.php, str(fixture), str(args.server), "inspect", str(data / "schematics/visual-result.schem")], text=True))
    expected_visual = json.loads(subprocess.check_output(
        [args.php, str(fixture), str(args.server), "inspect", str(data / "schematics/visual.schem")], text=True))
    validate_visual(visual, expected_visual)
    results["visual"] = visual
    tag_result = json.loads(subprocess.check_output(
        [args.php, str(fixture), str(args.server), "inspect", str(data / "schematics/tag-result.schem")], text=True))
    tags = json.loads((args.export / "block-tags.json").read_text(encoding="utf-8"))
    if len(tag_result["blocks"]) != 1 or canonical_state(tag_result["blocks"][0])[0] not in tags["chests"]:
        raise RuntimeError("The legacy chests tag did not produce a matching block")
    results["tag"] = tag_result
    summary = {"schemaVersion": 2, "suite": SUITE_VERSION, "identity": identity,
               "mode": args.mode, "httpRequests": len(set(requests)), "schematics": results}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Schematic import, rotation, mirroring and export passed in {args.mode} mode.")


if __name__ == "__main__":
    main()
