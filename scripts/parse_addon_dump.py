#!/usr/bin/env python3
"""Reassemble Script API data chunks from a BDS content log."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile


CHUNK_PATTERN = re.compile(r"BEDROCKDATA_CHUNK (\d+)/(\d+):(.*)$")
COMPLETE_PATTERN = re.compile(r"BEDROCKDATA_COMPLETE (\d+)")
REQUIRED_ARRAYS = ("blockStates", "blockTypes", "itemTypes", "entityTypes")
MAX_CHUNKS = 50_000
MAX_PAYLOAD_BYTES = 64 * 1024 * 1024


def parse(log_path: Path) -> dict:
    chunks: dict[int, str] = {}
    expected_count = None
    completed_count = None
    total_bytes = 0

    try:
        log = log_path.open("r", encoding="utf-8", errors="replace")
    except OSError as error:
        raise RuntimeError(f"Could not open BDS content log {log_path}: {error}") from error

    with log:
        for line in log:
            chunk_match = CHUNK_PATTERN.search(line)
            if chunk_match:
                index = int(chunk_match.group(1))
                count = int(chunk_match.group(2))
                payload = chunk_match.group(3).rstrip("\r\n")
                if count <= 0 or count > MAX_CHUNKS or index <= 0 or index > count:
                    raise RuntimeError("BDS content log contains an invalid chunk index")
                if expected_count is not None and expected_count != count:
                    raise RuntimeError("BDS content log contains inconsistent chunk counts")
                expected_count = count
                if index in chunks:
                    raise RuntimeError(f"BDS content log contains duplicate chunk {index}")
                chunks[index] = payload
                total_bytes += len(payload.encode("utf-8"))
                if total_bytes > MAX_PAYLOAD_BYTES:
                    raise RuntimeError("BDS Script API data exceeds the 64 MiB collection limit")
                continue

            complete_match = COMPLETE_PATTERN.search(line)
            if complete_match:
                completed_count = int(complete_match.group(1))

    if expected_count is None or completed_count != expected_count:
        raise RuntimeError("BDS content log has no matching BEDROCKDATA_COMPLETE marker")
    if len(chunks) != expected_count or any(index not in chunks for index in range(1, expected_count + 1)):
        raise RuntimeError(f"BDS content log is missing chunks. Expected {expected_count}, found {len(chunks)}")

    serialized = "".join(chunks[index] for index in range(1, expected_count + 1))
    try:
        payload = json.loads(serialized)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"BDS Script API data is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise RuntimeError("BDS Script API data must be a JSON object")
    for key in REQUIRED_ARRAYS:
        if not isinstance(payload.get(key), list) or not payload[key]:
            raise RuntimeError(f"BDS Script API data has no {key} array")
    return payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    payload = parse(args.log)
    write_json(args.output, payload)
    counts = ", ".join(f"{key}={len(payload[key])}" for key in REQUIRED_ARRAYS)
    print(f"Parsed BDS Script API data: {counts}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
