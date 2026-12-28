#!/usr/bin/env python3
"""Promote a reviewed candidate with recorded BedrockEngineeringSuite evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from generate import build
from history import stage_reviewed

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_REVIEW = ROOT / "docs/easyedit-differential.json"
PATCHES = ("canonical-tile-names.patch", "coherent-dataset.patch", "legacy-item-name.patch")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_approval(source: Path, approval_path: Path, reference_report: Path = REFERENCE_REVIEW,
                    suite_report: Path | None = None) -> dict:
    from suite_evidence import SUITE_REPORT, verify_report

    suite_report = suite_report or SUITE_REPORT
    metadata = json.loads((source / "source.json").read_text(encoding="utf-8"))
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    if metadata.get("kind") != "generated-candidate" or approval.get("schemaVersion") != 1:
        raise ValueError("Expected a generated candidate and a version 1 review record")
    if approval.get("sourceManifestSha256") != sha256(source / "source.json"):
        raise ValueError("Review does not match the candidate manifest")
    for name, expected in metadata["reports"].items():
        if name not in ("blocks.json", "other.json") or sha256(source / "reports" / name) != expected:
            raise ValueError("Candidate report checksum mismatch")
    if set(metadata["reports"]) != {"blocks.json", "other.json"}:
        raise ValueError("Candidate reports are incomplete")
    for name in PATCHES:
        if approval.get("patchSha256", {}).get(name) != sha256(ROOT / "integration/easyedit" / name):
            raise ValueError(f"Review does not match integration patch {name}")
    comparison = json.loads(reference_report.read_text(encoding="utf-8"))
    reference_review = approval.get("referenceReview", {})
    if (comparison.get("candidateManifestSha256") != approval["sourceManifestSha256"]
            or reference_review.get("reportSha256") != sha256(reference_report)
            or reference_review.get("reviewed") is not True or not reference_review.get("notes")):
        raise ValueError("The matching reference comparison requires an explicit review")
    if approval.get("suiteReportSha256") != sha256(suite_report):
        raise ValueError("BedrockEngineeringSuite evidence does not match the review")
    verify_report(json.loads(suite_report.read_text(encoding="utf-8")), source)
    if not approval.get("reviewer") or not approval.get("scope") or "limitations" not in approval:
        raise ValueError("Review must identify its reviewer, scope and limitations")
    return approval


def attach_reports(source: Path, output: Path, provenance: dict, reference_report: Path = REFERENCE_REVIEW) -> None:
    from suite_evidence import SUITE_REPORT

    directory = output / "versions" / provenance["stateVersion"] / provenance["revision"] / "reports"
    directory.mkdir()
    for name, expected in provenance["source"]["reports"].items():
        if name not in ("blocks.json", "other.json") or sha256(source / "reports" / name) != expected:
            raise ValueError("Candidate report checksum mismatch")
        shutil.copyfile(source / "reports" / name, directory / name)
    if sha256(reference_report) != provenance["review"]["referenceReview"]["reportSha256"]:
        raise ValueError("Reference comparison checksum mismatch")
    shutil.copyfile(reference_report, directory / "reference.json")
    if sha256(SUITE_REPORT) != provenance["review"]["suiteReportSha256"]:
        raise ValueError("Suite report checksum mismatch")
    shutil.copyfile(SUITE_REPORT, directory / "suite.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "approval", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--public-base-url", required=True)
    parser.add_argument("--previous-index", type=Path)
    parser.add_argument("--history-reviews", type=Path)
    args = parser.parse_args()
    try:
        approval = verify_approval(args.source, args.approval)
        result = build(args.source, args.output, args.public_base_url, args.previous_index,
                       allow_unverified=True, approval=approval)
        attach_reports(args.source, args.output, result)
        if args.history_reviews is not None:
            stage_reviewed(args.output, args.history_reviews, args.public_base_url)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not promote candidate: {error}\n")
    print(f"Prepared reviewed export {result['revision']}")


if __name__ == "__main__":
    main()
