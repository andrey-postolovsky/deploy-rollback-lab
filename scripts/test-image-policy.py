#!/usr/bin/env python3
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

CHECK = Path(__file__).with_name("check-image-policy.py")
REVISION = "a" * 40
IMAGE = "sha256:" + "b" * 64


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)

    def reports(self, findings, *, omit_findings=False):
        target = {"Class": "os-pkgs", "Packages": [{"Name": "libc", "Version": "1"}]}
        if not omit_findings:
            target["Vulnerabilities"] = findings
        report = {"Metadata": {"ImageID": IMAGE}, "Results": [target]}
        raw = json.dumps(report).encode()
        (self.out / "vulnerabilities.json").write_bytes(raw)
        summary = {
            "git_revision": REVISION, "image_id": IMAGE,
            "vulnerability_report_sha256": hashlib.sha256(raw).hexdigest(),
            "os_packages": 1, "vulnerability_findings": len(findings),
            "findings_by_severity": dict(Counter(v["Severity"] for v in findings)),
        }
        (self.out / "summary.json").write_text(json.dumps(summary))

    def run_policy(self, *flags, revision=REVISION):
        return subprocess.run(
            ["python3", str(CHECK), str(self.out), revision, *flags],
            capture_output=True, text=True, timeout=5)

    def assert_decision(self, result, code, blocked, fixable_high=0):
        self.assertEqual(result.returncode, code, result.stderr)
        decision = json.loads(result.stdout)
        self.assertEqual(decision["decision"], "block" if code else "pass")
        self.assertEqual(decision["blocking_findings"], blocked)
        self.assertEqual(decision["high_with_fixed_version"], fixable_high)

    def test_clean_report_can_omit_findings(self):
        self.reports([], omit_findings=True)
        self.assert_decision(self.run_policy(), 0, 0)

    def test_default_reports_high_even_when_fix_exists(self):
        self.reports([{"Severity": "HIGH", "FixedVersion": "2"},
                      {"Severity": "MEDIUM"}, {"Severity": "UNKNOWN"}])
        self.assert_decision(self.run_policy(), 0, 0, 1)

    def test_critical_blocks_without_fix_in_both_policies(self):
        self.reports([{"Severity": "CRITICAL", "FixedVersion": ""}])
        self.assert_decision(self.run_policy(), 1, 1)
        self.assert_decision(self.run_policy("--block-fixable-high"), 1, 1)

    def test_stricter_policy_blocks_fixable_high(self):
        self.reports([{"Severity": "HIGH", "FixedVersion": "2"},
                      {"Severity": "HIGH"}, {"Severity": "MEDIUM", "FixedVersion": "2"}])
        self.assert_decision(self.run_policy("--block-fixable-high"), 1, 1, 1)

    def test_stricter_policy_reports_unfixed_high(self):
        self.reports([{"Severity": "HIGH", "FixedVersion": ""}])
        self.assert_decision(self.run_policy("--block-fixable-high"), 0, 0)

    def test_missing_report_is_input_error(self):
        self.assertEqual(self.run_policy().returncode, 2)

    def test_changed_report_is_input_error(self):
        self.reports([])
        (self.out / "vulnerabilities.json").write_text("{}")
        result = self.run_policy()
        self.assertEqual(result.returncode, 2)
        self.assertIn("checksum", result.stderr)

    def test_wrong_revision_is_input_error(self):
        self.reports([])
        self.assertEqual(self.run_policy(revision="c" * 40).returncode, 2)

    def test_malformed_report_with_matching_digest_is_input_error(self):
        self.reports([])
        raw = b"not-json"
        (self.out / "vulnerabilities.json").write_bytes(raw)
        path = self.out / "summary.json"
        summary = json.loads(path.read_text())
        summary["vulnerability_report_sha256"] = hashlib.sha256(raw).hexdigest()
        path.write_text(json.dumps(summary))
        self.assertEqual(self.run_policy().returncode, 2)

    def test_unrecognized_severity_is_input_error(self):
        self.reports([{"Severity": "UNEXPECTED"}])
        self.assertEqual(self.run_policy().returncode, 2)

    def test_mismatching_summary_counts_are_input_error(self):
        self.reports([{"Severity": "CRITICAL"}])
        path = self.out / "summary.json"
        summary = json.loads(path.read_text())
        summary.update(vulnerability_findings=0, findings_by_severity={})
        path.write_text(json.dumps(summary))
        self.assertEqual(self.run_policy().returncode, 2)


if __name__ == "__main__":
    unittest.main()
