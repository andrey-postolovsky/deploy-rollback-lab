#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
  echo "Usage: $0 <expected-version>" >&2
  exit 2
fi

base_url=http://127.0.0.1:8080
curl -fsS --max-time 5 "$base_url/healthz" >/dev/null
curl -fsS --max-time 5 "$base_url/readyz" >/dev/null
curl -fsS --max-time 5 "$base_url/version" | python3 -c '
import json, sys

actual = json.load(sys.stdin)["version"]
expected = sys.argv[1]
if actual != expected:
    sys.exit(f"Expected version {expected}, got {actual}")
print(f"Smoke check passed for version {actual}")
' "$1"
