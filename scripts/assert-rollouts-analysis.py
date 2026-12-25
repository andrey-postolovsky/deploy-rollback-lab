"""Reject aborts caused by provider errors, missing data or unrelated metrics."""
import json
import math
import sys


def require_failed_measurement(run):
    if run["status"]["phase"] != "Failed":
        raise ValueError("Expected AnalysisRun phase Failed")
    metrics = [m for m in run["status"].get("metricResults", [])
               if m["name"] == "canary-error-ratio"]
    if len(metrics) != 1 or metrics[0].get("failed", 0) < 1:
        raise ValueError("Expected a failed canary error-ratio metric")
    for measurement in metrics[0].get("measurements", []):
        if measurement["phase"] != "Failed":
            continue
        try:
            # The pinned Prometheus provider serializes the vector as a string.
            values = json.loads(measurement["value"])
            if (isinstance(values, list) and len(values) == 1
                    and type(values[0]) in {int, float}
                    and math.isfinite(values[0]) and 0.1 < values[0] <= 1):
                return values[0]
        except (KeyError, TypeError, ValueError):
            continue
    raise ValueError("No finite measured error ratio above threshold")


if __name__ == "__main__":
    run = json.load(sys.stdin)
    value = require_failed_measurement(run)
    print(f"AnalysisRun {run['metadata']['name']}: Failed, measured canary error ratio={value}", flush=True)
