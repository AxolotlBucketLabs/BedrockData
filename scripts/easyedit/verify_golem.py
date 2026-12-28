#!/usr/bin/env python3
"""Exercise a review PHAR with the Golem network client on loopback."""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import shutil
import socket
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from generate import FILES
from suite_evidence import SUITE_SHA256, SUITE_VERSION, bundle_identity

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCK = ROOT / "sources/easyedit/geyser-26.3-1.26.70.json"


def free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def check_client(suite: Path, port: int) -> dict:
    scenario = '{"op":"stability","duration":"2s"}\n{"op":"report"}\n{"op":"quit"}\n'
    for attempt in range(1, 4):
        result = subprocess.run(
            [str(suite), "golem", "network", "--server", f"127.0.0.1:{port}", "--auth", "none",
             "--name", "BedrockDataTest", "--follow-transfers=false", "--connect-timeout", "45s", "--timeout", "20s"],
            input=scenario, text=True, capture_output=True, timeout=80
        )
        if not result.returncode or "decode batch: packet length" not in result.stderr or attempt == 3:
            break
        time.sleep(2)
    if result.returncode:
        raise RuntimeError(f"Golem failed with exit code {result.returncode}: {result.stderr[-1000:]}")
    responses = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if len(responses) != 4 or not all(response.get("ok") for response in responses):
        raise RuntimeError("Golem returned incomplete or failed responses")
    stable, report, closed = (response["result"] for response in responses[1:])
    if not report.get("spawned") or stable.get("client_input_packets", 0) <= 0 or not closed.get("closed"):
        raise RuntimeError("Golem did not spawn, send input and close cleanly")
    return {"spawned": True, "clientInputPackets": stable["client_input_packets"],
            "transport": responses[0]["result"].get("transport"), "closed": True, "attempts": attempt}


def run_mode(mode: str, args: argparse.Namespace, http_url: str, requests: list) -> dict:
    directory = args.output / mode
    (directory / "plugins").mkdir(parents=True)
    (directory / "plugin_data/EasyEdit").mkdir(parents=True)
    shutil.copyfile(args.phar, directory / "plugins/EasyEdit.phar")
    config = (args.plugin / "resources/config.yml").read_text(encoding="utf-8")
    config, count = re.subn(r"^download-data:.*$", f"download-data: {'false' if mode == 'offline' else 'true'}",
                            config, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Could not set the EasyEdit download option")
    config, count = re.subn(r"^data-source:.*$", f'data-source: "{http_url}/{mode}/dataRepo.json"',
                            config, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Could not set the EasyEdit data source")
    (directory / "plugin_data/EasyEdit/config.yml").write_text(config, encoding="utf-8")
    pm_config = (args.server / "resources/pocketmine.yml").read_text(encoding="utf-8")
    pm_config, count = re.subn(r"^  name: nethernet,raknet[ \t]*$", "  name: raknet", pm_config, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Could not restrict the server to RakNet")
    (directory / "pocketmine.yml").write_text(pm_config, encoding="utf-8")
    port = free_udp_port()
    (directory / "server.properties").write_text(
        f"server-ip=127.0.0.1\nserver-port={port}\nenable-ipv6=off\nxbox-auth=off\n", encoding="utf-8")
    log_path = directory / "server.log"
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [args.php, str(args.server / "src/PocketMine.php"), "--no-wizard", "--disable-ansi",
             f"--data={directory}", f"--plugins={directory / 'plugins'}"],
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, text=True
        )
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError(f"Server exited in {mode} mode. See {log_path}")
                if "Done (" in log_path.read_text(encoding="utf-8", errors="replace"):
                    break
                time.sleep(1)
            else:
                raise RuntimeError(f"Server startup timed out in {mode} mode")
            clients = [check_client(args.suite, port)]
            time.sleep(3)
            clients.append(check_client(args.suite, port))
        finally:
            if proc.poll() is None:
                try:
                    proc.stdin.write("stop\n")
                    proc.stdin.flush()
                    proc.wait(timeout=30)
                except (BrokenPipeError, subprocess.TimeoutExpired):
                    proc.kill()
                    proc.wait()
    observed = [path for path, status in requests if path.startswith(f"/{mode}/")]
    logs = log_path.read_text(encoding="utf-8", errors="replace")
    if mode == "offline" and observed:
        raise RuntimeError("Offline mode made an HTTP request")
    if mode == "online" and len(set(observed)) != len(FILES) + 1:
        raise RuntimeError("Online mode did not request the index and every data file")
    if mode == "fallback" and "Using bundled conversion data" not in logs:
        raise RuntimeError("The incomplete remote dataset did not trigger bundled fallback")
    if "Loading EasyEdit" not in logs or "Enabling EasyEdit" not in logs:
        raise RuntimeError("EasyEdit did not load")
    return {"clients": clients, "httpPaths": sorted(set(observed))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("server", "plugin", "phar", "export", "suite", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--php", default="php")
    args = parser.parse_args()
    for name in ("server", "plugin", "phar", "export", "suite", "source", "output"):
        setattr(args, name, getattr(args, name).resolve())
    if args.output.exists():
        parser.error("Output must be a new directory")
    lock = json.loads(args.lock.read_text(encoding="utf-8"))
    for path, key in ((args.server, "axolotlPm"), (args.plugin, "easyEdit")):
        revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if revision != lock["targets"][key]:
            parser.error(f"{key} checkout does not match the source lock")
    if hashlib.sha256(args.suite.read_bytes()).hexdigest() != SUITE_SHA256:
        parser.error("Suite executable does not match the pinned Windows release")
    phar_check = r'''
$phar = new Phar($argv[1]);
foreach (array_slice($argv, 3) as $name) {
    $entry = $phar["resources/repo/" . $name] ?? null;
    if ($entry === null || hash("sha256", $entry->getContent()) !== hash_file("sha256", $argv[2] . "/" . $name)) {
        fwrite(STDERR, "Bundled file mismatch: " . $name . PHP_EOL);
        exit(1);
    }
}
'''
    subprocess.run([args.php, "-r", phar_check, str(args.phar), str(args.export), "dataRepo.json", *FILES], check=True)
    identity = bundle_identity(args.source, args.export, args.plugin, args.phar, args.suite, args.php)
    args.output.mkdir(parents=True)
    index = json.loads((args.export / "dataRepo.json").read_text(encoding="utf-8"))
    requests = []
    base = ""

    class Handler(SimpleHTTPRequestHandler):
        def send_response(self, code, message=None):
            requests.append((getattr(self, "original_path", self.path), code))
            super().send_response(code, message)

        def log_message(self, format, *values):
            pass

        def do_GET(self):
            self.original_path = self.path
            parts = self.path.split("/", 2)
            if len(parts) != 3 or parts[1] not in ("online", "fallback"):
                self.send_error(404)
                return
            mode, relative = parts[1:]
            if relative == "dataRepo.json":
                document = json.loads(json.dumps(index))
                for key, entry in document.items():
                    if key == "version":
                        continue
                    for name in FILES:
                        suffix = entry[name[:-5]].split("/versions/", 1)[1]
                        entry[name[:-5]] = f"{base}/{mode}/versions/{suffix}"
                    if mode == "fallback":
                        entry["block-tags"] = f"{base}/{mode}/missing.json"
                data = json.dumps(document).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)
                return
            self.path = "/" + relative
            super().do_GET()

    http = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(args.export)))
    base = f"http://127.0.0.1:{http.server_port}"
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        results = {mode: run_mode(mode, args, base, requests) for mode in ("offline", "online", "fallback")}
    finally:
        http.shutdown()
        http.server_close()
    summary = {"schemaVersion": 2, "suite": SUITE_VERSION, "identity": identity, "results": results,
               "limitations": ["Golem does not render the game or verify visual appearance."]}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Loopback Golem checks passed. Evidence: {args.output / 'summary.json'}")


if __name__ == "__main__":
    main()
