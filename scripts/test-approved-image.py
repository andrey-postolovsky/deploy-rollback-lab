#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

CHECK = Path(__file__).with_name("verify-approved-image.py")
REVISION = "a" * 40
IMAGE = "sha256:" + "b" * 64


class PromotionInputTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        raw = b"fixture archive bytes"
        (self.out / "image.tar").write_bytes(raw)
        self.summary = {"git_revision": REVISION, "image_id": IMAGE,
                        "archive_sha256": hashlib.sha256(raw).hexdigest()}
        self.write_summary()

    def write_summary(self):
        (self.out / "summary.json").write_text(json.dumps(self.summary))

    def verify(self, revision=REVISION):
        return subprocess.run(["python3", str(CHECK), str(self.out), revision],
                              capture_output=True, text=True, timeout=5)

    def test_exact_archive(self):
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), IMAGE)

    def test_rejects_modified_archive(self):
        (self.out / "image.tar").write_bytes(b"changed")
        self.assertNotEqual(self.verify().returncode, 0)

    def test_rejects_wrong_revision(self):
        self.assertNotEqual(self.verify("c" * 40).returncode, 0)

    def test_rejects_invalid_image_id(self):
        self.summary["image_id"] = "python:latest"
        self.write_summary()
        self.assertNotEqual(self.verify().returncode, 0)

    def test_rejects_missing_archive(self):
        (self.out / "image.tar").unlink()
        self.assertNotEqual(self.verify().returncode, 0)


if __name__ == "__main__":
    unittest.main()
