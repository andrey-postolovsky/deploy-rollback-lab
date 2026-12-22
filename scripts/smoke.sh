#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
  echo "Usage: $0 <expected-version>" >&2
  exit 2
fi

base_url=http://127.0.0.1:8080
probe() {
  local path=$1 response status
  if ! response=$(curl -sS --max-time 5 --write-out $'\n%{http_code}' "$base_url$path"); then
    printf 'Smoke check failed: %s could not be reached\n' "$path" >&2
    return 1
  fi
  status=${response##*$'\n'}
  if [[ $status != 200 ]]; then
    printf 'Smoke check failed: %s returned HTTP %s (expected 200)\n' "$path" "$status" >&2
    return 1
  fi
  printf '%s' "${response%$'\n'*}"
}

probe /healthz >/dev/null
probe /readyz >/dev/null
version_body=$(probe /version)
printf '%s' "$version_body" | python3 -c '
import json, sys

try:
    payload = json.load(sys.stdin)
except (ValueError, UnicodeError):
    sys.exit("Smoke check failed: /version did not return valid JSON")
if not isinstance(payload, dict) or not isinstance(payload.get("version"), str):
    sys.exit("Smoke check failed: /version did not return a version string")
actual = payload["version"]
expected = sys.argv[1]
if actual != expected:
    sys.exit(f"Expected version {expected}, got {actual}")
print(f"Smoke check passed for version {actual}")
' "$1"
