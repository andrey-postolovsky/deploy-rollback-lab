#!/usr/bin/env python3
"""Evaluate a small CI policy on the already-validated Trivy report."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def evaluate(out, revision, block_fixable_high):
    summary = json.loads((out / "summary.json").read_text())
    raw = (out / "vulnerabilities.json").read_bytes()
    require(re.fullmatch(r"[0-9a-f]{40,64}", revision), "Invalid expected revision")
    require(summary["git_revision"] == revision, "Report is from a different Git revision")
    require(hashlib.sha256(raw).hexdigest() == summary["vulnerability_report_sha256"],
            "Vulnerability report checksum differs from validated summary")
    report = json.loads(raw)
    image_id = summary["image_id"]
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", image_id), "Invalid image ID")
    require(report["Metadata"]["ImageID"] == image_id, "Report image ID does not match summary")
    results = report["Results"]
    require(isinstance(results, list) and results, "Missing scan results")
    counts = Counter()
    fixable_high = 0
    os_packages = 0
    for result in results:
        packages = result.get("Packages") or []
        if result.get("Class") == "os-pkgs":
            os_packages += len(packages)
        # Trivy omits Vulnerabilities for a target with no findings.
        findings = result.get("Vulnerabilities")
        if findings is None:
            findings = []
        require(isinstance(findings, list), "Invalid vulnerability list")
        for finding in findings:
            severity = finding["Severity"]
            require(severity in SEVERITIES, "Invalid vulnerability severity")
            counts[severity] += 1
            if severity == "HIGH" and (finding.get("FixedVersion") or "").strip():
                fixable_high += 1

    require(os_packages > 0 and os_packages == summary["os_packages"],
            "Missing or inconsistent scanned OS packages")
    require(sum(counts.values()) == summary["vulnerability_findings"]
            and dict(counts) == summary["findings_by_severity"],
            "Finding counts differ from validated summary")
    blocked = counts["CRITICAL"] + (fixable_high if block_fixable_high else 0)
    return {
        "git_revision": revision,
        "image_id": image_id,
        "policy": "critical-or-fixable-high" if block_fixable_high else "critical-only",
        "findings": {severity: counts[severity] for severity in sorted(SEVERITIES)},
        "high_with_fixed_version": fixable_high,
        "blocking_findings": blocked,
        "decision": "block" if blocked else "pass",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("revision", help="Expected checked-out Git commit SHA")
    parser.add_argument("--block-fixable-high", action="store_true",
                        help="Also block HIGH findings with a recorded fixed version")
    args = parser.parse_args()
    try:
        decision = evaluate(args.reports, args.revision, args.block_fixable_high)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        print(f"Policy input error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(decision, indent=2))
    return 1 if decision["decision"] == "block" else 0


if __name__ == "__main__":
    sys.exit(main())
