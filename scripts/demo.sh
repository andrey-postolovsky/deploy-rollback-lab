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
output=$(bash scripts/deploy.sh deploy-rollback-lab:bad 2>&1) || status=$?
printf '%s\n' "$output"
if [[ $status != 1 || $output != *"Deployment failed. Previous version restored: "* ]]; then
  echo 'Expected the unready release to fail and restore the previous image.' >&2
  exit 1
fi
printf 'Failed release exited with status %s\n' "$status"
bash scripts/smoke.sh v1

printf '\n$ bash scripts/deploy.sh deploy-rollback-lab:v2\n'
bash scripts/deploy.sh deploy-rollback-lab:v2
bash scripts/smoke.sh v2
