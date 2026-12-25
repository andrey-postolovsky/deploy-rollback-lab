#!/usr/bin/env python3
"""Offline regression checks for pod selection and tunnel startup."""
import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = Path(__file__).with_name("kind-forward.sh")
IMAGE = "deploy-rollback-lab:v1"


def owner(kind, uid):
    return [{"kind": kind, "uid": uid, "controller": True}]


def template(image):
    return {"spec": {"containers": [{"name": "app", "image": image}]}}


def resources():
    return [
        {"kind": "Deployment", "metadata": {"name": "rollback-lab", "uid": "d1"},
         "spec": {"template": template(IMAGE)}},
        {"kind": "ReplicaSet", "metadata": {"name": "stable", "uid": "rs1", "ownerReferences": owner("Deployment", "d1")},
         "spec": {"replicas": 1, "template": template(IMAGE)}},
        {"kind": "Pod", "metadata": {"name": "stable-pod", "ownerReferences": owner("ReplicaSet", "rs1")},
         "spec": template(IMAGE)["spec"], "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}]}},
    ]


class ForwardTest(unittest.TestCase):
    def select(self, items, image=IMAGE):
        return subprocess.run(
            ["bash", "-o", "pipefail", "-c",
             'source "$1"; kubectl() { cat; }; select_ready_pod rollback-lab "$2"',
             "_", str(HELPER), image], input=json.dumps({"items": items}),
            capture_output=True, text=True, timeout=5)

    def test_selects_ready_expected_pod(self):
        items = resources()
        old = copy.deepcopy(items[2])
        old["metadata"].update(name="terminating-pod", deletionTimestamp="2026-01-01T00:00:00Z")
        items.append(old)
        wrong = copy.deepcopy(items[2])
        wrong["metadata"].update(name="unrelated", ownerReferences=owner("ReplicaSet", "foreign"))
        items.append(wrong)
        self.assertEqual(self.select(items).stdout.strip(), "stable-pod")

    def test_rejects_unready_terminating_or_wrong_image(self):
        for mutation in ("unready", "terminating", "wrong-image", "inactive", "foreign-rs"):
            with self.subTest(mutation=mutation):
                items = resources()
                if mutation == "unready":
                    items[2]["status"]["conditions"][0]["status"] = "False"
                elif mutation == "terminating":
                    items[2]["metadata"]["deletionTimestamp"] = "2026-01-01T00:00:00Z"
                elif mutation == "wrong-image":
                    items[2]["spec"]["containers"][0]["image"] = "deploy-rollback-lab:bad"
                elif mutation == "inactive":
                    items[1]["spec"]["replicas"] = 0
                else:
                    items[1]["metadata"]["ownerReferences"] = owner("Deployment", "foreign")
                self.assertNotEqual(self.select(items).returncode, 0)

    def test_rejects_ambiguous_pods(self):
        items = resources()
        duplicate = copy.deepcopy(items[2])
        duplicate["metadata"]["name"] = "also-ready"
        self.assertNotEqual(self.select(items + [duplicate]).returncode, 0)

    def test_rejects_wrong_deployment_image(self):
        self.assertNotEqual(self.select(resources(), "deploy-rollback-lab:v2").returncode, 0)

    def wait(self, responses):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "forward.log"
            log.write_text("Forwarding from 127.0.0.1:8080 -> 8080\n")
            calls = Path(tmp) / "calls"
            calls.write_text("0")
            reply = Path(tmp) / "responses"
            reply.write_text("\n".join(responses) + "\n")
            result = subprocess.run(
                ["bash", "-c", '''
source "$1"
curl() {
  local n item
  n=$(cat "$CALLS")
  n=$((n+1))
  echo "$n" > "$CALLS"
  item=$(sed -n "${n}p" "$RESPONSES")
  case "$item" in
      refused) return 7 ;;
      timeout) return 28 ;;
      "") return 7 ;;
      *) printf '%s' "$item" ;;
  esac
}
sleep() { :; }
wait_for_kind_forward "$$" "$2"
''', "_", str(HELPER), str(log)], env={**os.environ, "CALLS": str(calls), "RESPONSES": str(reply)},
                capture_output=True, text=True, timeout=10)
            return result, int(calls.read_text())

    def test_wait_retries_only_connection_refusal(self):
        result, calls = self.wait(["refused", "200"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, 2)

    def test_http_failure_is_not_retried(self):
        result, calls = self.wait(["503", "200"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HTTP 503", result.stderr)
        self.assertEqual(calls, 1)

    def test_non_connection_error_is_not_retried(self):
        result, calls = self.wait(["timeout", "200"])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, 1)

    def test_wait_is_bounded(self):
        result, calls = self.wait([])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Timed out", result.stderr)
        self.assertEqual(calls, 50)


if __name__ == "__main__":
    unittest.main()
