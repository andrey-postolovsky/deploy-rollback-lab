#!/usr/bin/env python3
"""Verify the provisioned dashboard and metrics after scripts/demo.sh."""

import json
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen


GRAFANA = "http://127.0.0.1:3000"
PROMETHEUS = "http://127.0.0.1:9090"
DATASOURCE = "rollout-prometheus"
METRIC = "deploy_rollback_lab_ready"


def fetch_json(url):
    with urlopen(url, timeout=3) as response:
        return json.load(response)


def query(url, expression):
    response = fetch_json(f"{url}/api/v1/query?{urlencode({'query': expression})}")
    if response["status"] != "success":
        raise ValueError(f"Prometheus query failed: {expression}")
    return response["data"]["result"]


def verify():
    bad = query(PROMETHEUS, f'min_over_time({METRIC}{{version="bad"}}[5m])')
    if not any(sample["value"][1] == "0" for sample in bad):
        raise ValueError("Prometheus has no unready sample for the failed release.")

    dashboard = fetch_json(f"{GRAFANA}/api/dashboards/uid/deploy-rollback-lab")["dashboard"]
    if not dashboard["panels"] or any(
        panel["datasource"]["uid"] != DATASOURCE for panel in dashboard["panels"]
    ):
        raise ValueError("The dashboard panels do not use the provisioned data source.")

    proxy = f"{GRAFANA}/api/datasources/proxy/uid/{DATASOURCE}"
    current = query(proxy, dashboard["panels"][1]["targets"][0]["expr"])
    if [(sample["metric"]["version"], sample["value"][1]) for sample in current] != [("v2", "1")]:
        raise ValueError("The Grafana readiness query does not show v2 as ready.")


if __name__ == "__main__":
    deadline = time.monotonic() + 30
    while True:
        try:
            verify()
            break
        except (URLError, TimeoutError, ValueError, KeyError) as error:
            if time.monotonic() >= deadline:
                sys.exit(str(error))
            time.sleep(1)
    print("Prometheus recorded bad as unready, and the Grafana dashboard query shows v2 as ready.")
