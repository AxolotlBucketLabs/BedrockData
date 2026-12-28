#!/usr/bin/env python3
"""Run a disposable loopback server for retail Bedrock acceptance."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from generate import FILES
from verify_golem import DEFAULT_LOCK, ROOT
from verify_schematics import export_server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("server", "plugin", "phar", "export", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--php", default="php")
    parser.add_argument("--mode", choices=("offline", "online", "fallback"), default="offline")
    parser.add_argument("--port", type=int, default=19142)
    parser.add_argument("--xbox-auth", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    http = None
    serving = False
    try:
        if not 1 <= args.port <= 65535 or args.output.exists():
            raise ValueError("Use a valid port and a new output directory")
        for name in ("server", "plugin", "phar", "export", "output"):
            setattr(args, name, getattr(args, name).resolve())
        lock = json.loads(args.lock.read_text(encoding="utf-8"))
        for path, key in ((args.server, "axolotlPm"), (args.plugin, "easyEdit")):
            revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
            if revision != lock["targets"][key]:
                raise ValueError(f"{key} checkout does not match the source lock")
        check = r'''
$phar = new Phar($argv[1]);
foreach (array_slice($argv, 3) as $name) {
    $entry = $phar["resources/repo/" . $name] ?? null;
    if ($entry === null || hash("sha256", $entry->getContent()) !== hash_file("sha256", $argv[2] . "/" . $name)) {
        throw new RuntimeException("Bundled file mismatch: " . $name);
    }
}
'''
        subprocess.run([args.php, "-r", check, str(args.phar), str(args.export), "dataRepo.json", *FILES], check=True)
        config = (args.plugin / "resources/config.yml").read_text(encoding="utf-8")
        config, count = re.subn(r"^download-data:.*$", f"download-data: {'false' if args.mode == 'offline' else 'true'}",
                                config, flags=re.MULTILINE)
        if count != 1:
            raise ValueError("Cannot set the download option")
        pm_config = (args.server / "resources/pocketmine.yml").read_text(encoding="utf-8")
        pm_config, count = re.subn(r"^  name: nethernet,raknet[ \t]*$", "  name: raknet", pm_config, flags=re.MULTILINE)
        if count != 1:
            raise ValueError("Cannot restrict the server to RakNet")
        if args.mode != "offline":
            http, base, _ = export_server(args.export, args.mode)
            config, count = re.subn(r"^data-source:.*$", f'data-source: "{base}/dataRepo.json"', config, flags=re.MULTILINE)
            if count != 1:
                raise ValueError("Cannot set the data source")
        args.output.mkdir(parents=True)
        (args.output / "plugins").mkdir()
        data = args.output / "plugin_data/EasyEdit"
        (data / "schematics").mkdir(parents=True)
        shutil.copyfile(args.phar, args.output / "plugins/EasyEdit.phar")
        (data / "config.yml").write_text(config, encoding="utf-8")
        (args.output / "pocketmine.yml").write_text(pm_config, encoding="utf-8")
        (args.output / "server.properties").write_text(
            f"server-ip=127.0.0.1\nserver-port={args.port}\nenable-ipv6=off\nxbox-auth={'on' if args.xbox_auth else 'off'}\n"
            "gamemode=creative\nforce-gamemode=on\n", encoding="utf-8")
        fixture = ROOT / "tests/easyedit/schematic_fixture.php"
        for command, name in (("make", "fixture"), ("make-visual", "visual")):
            subprocess.run([args.php, str(fixture), str(args.server), command, str(data / "schematics" / (name + ".schem"))],
                           check=True)
        if http is not None:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            serving = True
        print(f"Join 127.0.0.1:{args.port} after startup. Use the server console to grant operator access.", flush=True)
        subprocess.run([args.php, str(args.server / "src/PocketMine.php"), "--no-wizard",
                        f"--data={args.output}", f"--plugins={args.output / 'plugins'}"], check=True)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not run the acceptance server: {error}\n")
    finally:
        if http is not None:
            if serving:
                http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
