"""Offline regression checks for application errors and analysis result validation."""
import importlib.util
import json
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


analysis = load("analysis", Path(__file__).with_name("assert-rollouts-analysis.py"))
app = load("lab_app", Path(__file__).resolve().parents[1] / "app.py")


class AnalysisTests(unittest.TestCase):
    def run_result(self, value, phase="Failed", failed=1, metric_phase="Failed"):
        return analysis.require_failed_measurement({
            "status": {"phase": phase, "metricResults": [{
                "name": "canary-error-ratio",
                "failed": failed,
                "measurements": [{"phase": metric_phase, "value": value}],
            }]}
        })

    def test_failed_ratio(self):
        self.assertEqual(self.run_result("[1]"), 1)

    def test_reject_empty_nonfinite_and_nonfailing_values(self):
        for value in ("[]", "[NaN]", "[Infinity]", "[0.1]", "[0]", "[1.2]", "[0.2,0.3]", "bad", "[true]"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_result(value)

    def test_reject_provider_error(self):
        with self.assertRaises(ValueError):
            self.run_result("[1]", phase="Error")
        with self.assertRaises(ValueError):
            self.run_result("[1]", metric_phase="Error")
        with self.assertRaises(ValueError):
            self.run_result("[1]", failed=0)


class AppMetricTests(unittest.TestCase):
    def test_work_error_is_independent_of_readiness(self):
        with patch.dict(os.environ, {"APP_VERSION": "v2", "APP_READY": "1", "APP_WORK_FAIL": "1"}), \
                patch.object(app, "WORK_REQUESTS", {200: 0, 503: 0}), \
                patch.object(app.Handler, "log_message"):
            with app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{server.server_port}"
                try:
                    for path in ("/readyz", "/version", "/healthz"):
                        with urlopen(base + path, timeout=2) as response:
                            self.assertEqual(response.status, 200)
                    with self.assertRaises(HTTPError) as error:
                        urlopen(base + "/work", timeout=2)
                    with error.exception as response:
                        self.assertEqual(response.code, 503)
                        self.assertEqual(json.load(response)["version"], "v2")
                    with patch.dict(os.environ, {"APP_WORK_FAIL": "0"}):
                        with urlopen(base + "/work", timeout=2) as response:
                            self.assertEqual(response.status, 200)
                    with urlopen(base + "/metrics", timeout=2) as response:
                        body = response.read().decode()
                    self.assertIn('deploy_rollback_lab_ready{version="v2"} 1', body)
                    for status in (200, 503):
                        self.assertIn(f'deploy_rollback_lab_work_requests_total{{version="v2",status="{status}"}} 1\n', body)
                finally:
                    server.shutdown()
                    thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
