"""Check actual responses through the mesh, not just configured route weights."""

import collections
import json
import sys
import urllib.request

URL = "http://app-stable.rollback-rollouts.svc.cluster.local:8080/version"


def sample(mode, expected_revision):
    if mode not in {"stable", "canary"}:
        raise ValueError(f"Unknown sample mode: {mode}")
    counts = collections.Counter()
    for _ in range(100):
        with urllib.request.urlopen(URL, timeout=3) as response:
            payload = json.load(response)
        version = payload["version"]
        if version not in {"v1", "v2"}:
            raise ValueError(f"Unexpected version: {version}")
        if payload.get("source_revision") != expected_revision:
            raise ValueError("Unexpected running source revision")
        counts[version] += 1
    print(dict(counts), flush=True)
    if mode == "stable" and counts["v1"] != 100:
        raise ValueError("Expected 100 stable v1 responses")
    if mode == "canary" and not 1 <= counts["v2"] <= 45:
        raise ValueError("Expected some canary v2 responses and mostly stable v1")
    return counts


if __name__ == "__main__":
    sample(sys.argv[1], sys.argv[2])
