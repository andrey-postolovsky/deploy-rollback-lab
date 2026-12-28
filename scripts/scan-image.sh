#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ($# -eq 2 && $2 != --keep-archive) ]]; then
  echo "Usage: $0 <new-output-directory> [--keep-archive]" >&2
  exit 2
fi
# Keep the requested output path relative to the caller, not the repo.
mkdir -- "$1"
out=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

revision=$(git rev-parse --verify HEAD)
docker build --iidfile "$tmp/iid" --build-arg APP_VERSION=v1 \
  --build-arg APP_READY=1 --build-arg APP_SOURCE_REVISION="$revision" .
image_id=$(docker image inspect --format '{{.Id}}' "$(cat "$tmp/iid")")
printf 'Built image %s from Git revision %s\n' "$image_id" "$revision"
# Both reports read the same local archive. No fallback to a remote image/tag.
docker image save -o "$tmp/image.tar" "$image_id"

trivy image --timeout 10m --input "$tmp/image.tar" --format cyclonedx \
  --output "$out/sbom.cdx.json"
# Report findings without failing on their severity. Operational errors still fail.
trivy image --timeout 10m --input "$tmp/image.tar" --scanners vuln \
  --list-all-pkgs --format json --exit-code 0 --output "$out/vulnerabilities.json"
trivy --version > "$out/trivy-version.txt"

python3 scripts/verify-image-security.py "$tmp/image.tar" "$image_id" "$revision" "$out"

# CI promotion keeps the exact archive only after both reports validate.
if [[ ${2:-} == --keep-archive ]]; then
  mv -- "$tmp/image.tar" "$out/image.tar"
fi
