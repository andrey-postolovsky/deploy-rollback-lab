#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
  echo "Usage: $0 <approved-image-directory>" >&2
  exit 2
fi
out=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
revision=$(git rev-parse --verify HEAD)
image_id=$(python3 scripts/verify-approved-image.py "$out" "$revision")
echo "Verified scanned archive checksum for $image_id"

docker image load -i "$out/image.tar"
loaded_id=$(docker image inspect --format '{{.Id}}' "$image_id")
[[ "$loaded_id" == "$image_id" ]]
echo "Loaded exact scanned image $loaded_id"

# No rebuild, remote pull, mutable tag, or environment override.
container=$(docker run --pull=never --detach --read-only --cap-drop=ALL \
  --security-opt no-new-privileges -p 127.0.0.1:8080:8080 "$image_id")
cleanup() {
  local status=$?
  if [[ $status != 0 ]]; then
    docker logs "$container" >&2 || true
  fi
  docker rm -f "$container" >/dev/null || true
}
trap cleanup EXIT
[[ "$(docker inspect --format '{{.Image}}' "$container")" == "$image_id" ]]

# Wait only for startup; the real smoke check below must pass once ready.
for attempt in {1..30}; do
  if curl -fsS --max-time 1 -o /dev/null http://127.0.0.1:8080/healthz 2>/dev/null; then
    break
  fi
  sleep 1
done
bash scripts/smoke.sh v1
actual_revision=$(curl -fsS --max-time 5 http://127.0.0.1:8080/version | jq -er '.source_revision')
[[ "$actual_revision" == "$revision" ]] || {
  echo "Expected running revision $revision, got $actual_revision" >&2
  exit 1
}
echo "Approved image smoke checks passed: $image_id (revision $revision)"
