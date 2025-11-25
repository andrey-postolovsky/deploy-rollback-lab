#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ $# != 1 ]]; then
  echo "Usage: $0 <local-image:tag>" >&2
  exit 2
fi

export APP_IMAGE=$1
rollback_image=deploy-rollback-lab:rollback
if [[ $APP_IMAGE == "$rollback_image" ]]; then
  echo "The rollback tag is reserved by this script." >&2
  exit 2
fi
docker image inspect -- "$APP_IMAGE" >/dev/null

if ! mkdir .deploy-lock 2>/dev/null; then
  echo "Another deploy holds .deploy-lock." >&2
  exit 1
fi
trap 'rmdir .deploy-lock' EXIT

container=$(docker compose ps -aq app)
previous_image=
if [[ -n $container ]]; then
  health=$(docker inspect --format '{{.State.Health.Status}}' "$container")
  if [[ $health == healthy ]]; then
    previous_image=$(docker inspect --format '{{.Image}}' "$container")
    docker image tag "$previous_image" "$rollback_image"
  fi
fi

if docker compose up -d --pull never --wait --wait-timeout 30 app; then
  echo "Deployment healthy: $APP_IMAGE"
  exit 0
fi

docker compose logs --no-color --tail=30 app >&2 || true
if [[ -z $previous_image ]]; then
  echo "Deployment failed without a healthy previous version. Removing the failed container." >&2
  docker compose rm --stop --force app
elif APP_IMAGE=$rollback_image docker compose up -d --pull never --wait --wait-timeout 30 app; then
  echo "Deployment failed. Previous version restored: $previous_image" >&2
else
  echo "Deployment and rollback both failed." >&2
fi
exit 1
