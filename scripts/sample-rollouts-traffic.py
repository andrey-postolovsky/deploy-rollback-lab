"""Check actual responses through the mesh, not just configured route weights."""

import collections
import json
import sys
import urllib.error
import urllib.request

BASE = "http://app-stable.rollback-rollouts.svc.cluster.local:8080"


def sample(mode, expected_revision):
    if mode not in {"stable", "canary", "work-stable", "work-canary"}:
        raise ValueError(f"Unknown sample mode: {mode}")
    work = mode.startswith("work-")
    mixed = mode.endswith("canary")
    counts = collections.Counter()
    for _ in range(100):
        try:
            response = urllib.request.urlopen(BASE + ("/work" if work else "/version"), timeout=3)
        except urllib.error.HTTPError as error:
            if not work or error.code != 503:
                raise
            response = error
        with response:
            payload = json.load(response)
            status = response.code
        version = payload["version"]
        if version not in {"v1", "v2"}:
            raise ValueError(f"Unexpected version: {version}")
        if payload.get("source_revision") != expected_revision:
            raise ValueError("Unexpected running source revision")
        expected_status = 503 if work and version == "v2" else 200
        if status != expected_status:
            raise ValueError(f"Unexpected status for {version}: {status}, expected {expected_status}")
        counts[version] += 1
    print(f"{mode}: {dict(counts)}", flush=True)
    if not mixed and counts["v1"] != 100:
        raise ValueError("Expected 100 stable v1 responses")
    if mixed and not (5 if work else 1) <= counts["v2"] <= 45:
        raise ValueError("Expected some canary v2 responses and mostly stable v1")
    return counts


if __name__ == "__main__":
    sample(sys.argv[1], sys.argv[2])
