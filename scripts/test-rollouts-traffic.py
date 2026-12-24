"""Offline regression tests for the mesh traffic assertions."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
import urllib.error
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "traffic", Path(__file__).with_name("sample-rollouts-traffic.py")
)
traffic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(traffic)


class TrafficTests(unittest.TestCase):
    def run_sample(self, mode, versions, revision="test-sha", statuses=None):
        if statuses is None:
            statuses = [503 if mode.startswith("work-") and v == "v2" else 200 for v in versions]
        payloads = []
        for version, status in zip(versions, statuses, strict=True):
            stream = io.BytesIO(json.dumps({"version": version, "source_revision": revision}).encode())
            if status == 503:
                payloads.append(urllib.error.HTTPError(traffic.BASE, status, "Unavailable", {}, stream))
            else:
                stream.code = status
                payloads.append(stream)
        with patch.object(traffic.urllib.request, "urlopen", side_effect=payloads):
            with contextlib.redirect_stdout(io.StringIO()):
                return traffic.sample(mode, "test-sha")

    def test_stable_only(self):
        self.assertEqual(self.run_sample("stable", ["v1"] * 100)["v1"], 100)

    def test_mixed_canary(self):
        counts = self.run_sample("canary", ["v1"] * 80 + ["v2"] * 20)
        self.assertEqual(counts["v2"], 20)

    def test_no_canary_is_failure(self):
        with self.assertRaises(ValueError):
            self.run_sample("canary", ["v1"] * 100)

    def test_too_much_canary_is_failure(self):
        with self.assertRaises(ValueError):
            self.run_sample("canary", ["v1"] * 50 + ["v2"] * 50)

    def test_canary_during_stable_is_failure(self):
        with self.assertRaises(ValueError):
            self.run_sample("stable", ["v1"] * 99 + ["v2"])

    def test_work_canary_has_real_errors(self):
        counts = self.run_sample("work-canary", ["v1"] * 80 + ["v2"] * 20)
        self.assertEqual(counts["v2"], 20)

    def test_work_canary_requires_minimum_volume(self):
        with self.assertRaises(ValueError):
            self.run_sample("work-canary", ["v1"] * 98 + ["v2"] * 2)

    def test_stable_work_error_rejected(self):
        with self.assertRaises(ValueError):
            self.run_sample("work-stable", ["v1"], statuses=[503])

    def test_healthy_work_canary_rejected(self):
        with self.assertRaises(ValueError):
            self.run_sample("work-canary", ["v2"], statuses=[200])

    def test_wrong_version_rejected(self):
        with self.assertRaises(ValueError):
            self.run_sample("stable", ["unknown"])

    def test_wrong_source_revision_rejected(self):
        with self.assertRaises(ValueError):
            self.run_sample("stable", ["v1"], revision="old-sha")


if __name__ == "__main__":
    unittest.main()
