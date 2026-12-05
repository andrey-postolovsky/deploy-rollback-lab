#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

docker build --build-arg APP_VERSION=v1 -t deploy-rollback-lab:v1 .
docker build --build-arg APP_VERSION=bad --build-arg APP_READY=0 -t deploy-rollback-lab:bad .
docker build --build-arg APP_VERSION=v2 -t deploy-rollback-lab:v2 .

printf '\n$ bash scripts/deploy.sh deploy-rollback-lab:v1\n'
bash scripts/deploy.sh deploy-rollback-lab:v1
bash scripts/smoke.sh v1

printf '\n$ bash scripts/deploy.sh deploy-rollback-lab:bad\n'
status=0
rollback_started_ns=$(python3 -c 'from time import monotonic_ns; print(monotonic_ns())')
output=$(bash scripts/deploy.sh deploy-rollback-lab:bad 2>&1) || status=$?
printf '%s\n' "$output"
if [[ $status != 1 || $output != *"Deployment failed. Previous version restored: "* ]]; then
  echo 'Expected the unready release to fail and restore the previous image.' >&2
  exit 1
fi
printf 'Failed release exited with status %s\n' "$status"
bash scripts/smoke.sh v1

recovery_seconds=$(python3 - "$rollback_started_ns" <<'PY'
import sys
from time import monotonic_ns

elapsed = monotonic_ns() - int(sys.argv[1])
print(f"{elapsed / 1_000_000_000:.2f}")
PY
)
printf 'Verified rollback recovery: %s seconds (bad rollout start to v1 smoke checks passing)\n' "$recovery_seconds"
if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
  printf '### Rollback recovery\n\nBad rollout start to verified `v1` recovery: **%s s**. Includes failure detection, rollback, and smoke checks; not measured downtime.\n' \
    "$recovery_seconds" >> "$GITHUB_STEP_SUMMARY"
fi

printf '\n$ bash scripts/deploy.sh deploy-rollback-lab:v2\n'
bash scripts/deploy.sh deploy-rollback-lab:v2
bash scripts/smoke.sh v2
