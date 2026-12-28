#!/usr/bin/env python3
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

VERIFY = Path(__file__).with_name("verify-image-security.py")
REVISION = "a" * 40


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        self.archive = self.out / "image.tar"
        config = b'{"architecture":"amd64"}'
        self.image_id = "sha256:" + hashlib.sha256(config).hexdigest()
        with tarfile.open(self.archive, "w") as archive:
            for name, body in (("config.json", config),
                               ("manifest.json", b'[{"Config":"config.json","Layers":[]}]')):
                info = tarfile.TarInfo(name)
                info.size = len(body)
                archive.addfile(info, io.BytesIO(body))
        self.sbom = {"bomFormat": "CycloneDX",
                     "metadata": {"component": {"properties": [
                         {"name": "aquasecurity:trivy:ImageID", "value": self.image_id}]}},
                     "components": [{"name": "libc", "version": "1"}]}
        self.scan = {"Metadata": {"ImageID": self.image_id}, "Results": [
            {"Class": "os-pkgs", "Packages": [{"Name": "libc", "Version": "1"}],
             "Vulnerabilities": [{"Severity": "HIGH"}, {"Severity": "LOW"}]}]}

    def run_verify(self, image_id=None):
        (self.out / "sbom.cdx.json").write_text(json.dumps(self.sbom))
        (self.out / "vulnerabilities.json").write_text(json.dumps(self.scan))
        return subprocess.run(
            ["python3", str(VERIFY), str(self.archive), image_id or self.image_id, REVISION, str(self.out)],
            capture_output=True, text=True, timeout=5)

    def test_findings_report_only(self):
        result = self.run_verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(summary["vulnerability_findings"], 2)
        self.assertEqual(summary["image_id"], self.image_id)
        self.assertEqual(summary["sbom_components"], 1)
        self.assertEqual(summary["findings_by_severity"], {"HIGH": 1, "LOW": 1})

    def test_zero_findings_with_packages(self):
        self.scan["Results"][0]["Vulnerabilities"] = []
        self.assertEqual(self.run_verify().returncode, 0)

    def test_rejects_empty_sbom(self):
        self.sbom["components"] = []
        self.assertNotEqual(self.run_verify().returncode, 0)

    def test_rejects_empty_scan(self):
        self.scan["Results"] = []
        self.assertNotEqual(self.run_verify().returncode, 0)

    def test_rejects_wrong_sbom_identity(self):
        self.sbom["metadata"]["component"]["properties"][0]["value"] = "sha256:" + "b" * 64
        self.assertNotEqual(self.run_verify().returncode, 0)

    def test_rejects_wrong_report_identity(self):
        self.scan["Metadata"]["ImageID"] = "sha256:" + "b" * 64
        self.assertNotEqual(self.run_verify().returncode, 0)

    def test_rejects_wrong_archive_identity(self):
        self.assertNotEqual(self.run_verify("sha256:" + "b" * 64).returncode, 0)


if __name__ == "__main__":
    unittest.main()
