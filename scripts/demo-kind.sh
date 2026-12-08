#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
for tool in docker kind helm kubectl jq curl python3; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done

tmp=$(mktemp -d)
cluster="rollback-lab-$$-$RANDOM"
export KUBECONFIG="$tmp/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker
release=rollback-lab
chart=kubernetes/chart
image=deploy-rollback-lab
forward_pid=
cleanup() {
  local status=$?
  if [[ -n $forward_pid ]]; then
    kill "$forward_pid" 2>/dev/null || true
    wait "$forward_pid" 2>/dev/null || true
  fi
  if (( status != 0 )) && [[ -s $KUBECONFIG ]]; then
    kubectl get deployments,pods -o wide || true
    kubectl get events --sort-by=.lastTimestamp || true
    helm history "$release" || true
  fi
  kind delete cluster --name "$cluster" || true
  rm -rf -- "$tmp"
}
trap cleanup EXIT

smoke() {
  local tag=$1
  kubectl rollout status "deployment/$release" --timeout=90s
  kubectl port-forward --address 127.0.0.1 "deployment/$release" 8080:8080 >"$tmp/forward.log" 2>&1 &
  forward_pid=$!
  for ((i=0; i<50; i++)); do
    if grep -Fq 'Forwarding from 127.0.0.1:8080' "$tmp/forward.log"; then
      bash scripts/smoke.sh "$tag"
      kill "$forward_pid"
      wait "$forward_pid" 2>/dev/null || true
      forward_pid=
      return 0
    fi
    if ! kill -0 "$forward_pid" 2>/dev/null; then break; fi
    sleep 0.2
  done
  cat "$tmp/forward.log" >&2
  return 1
}

kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
for tag in v1 bad v2; do
  ready=1
  if [[ $tag == bad ]]; then ready=0; fi
  docker build --build-arg APP_VERSION="$tag" --build-arg APP_READY="$ready" -t "$image:$tag" .
done
kind load docker-image "$image:v1" "$image:bad" "$image:v2" --name "$cluster"

helm install "$release" "$chart" --atomic --timeout 90s
smoke v1

# Give the bad pod time to start and fail readiness. --atomic then restores v1.
if helm upgrade "$release" "$chart" --set-string image.tag=bad --atomic --timeout 45s; then
  echo 'Expected the unready Helm upgrade to fail.' >&2
  exit 1
fi
kubectl get events -o json | jq -er '
  [.items[] | select(.reason == "Unhealthy" and
    (.message | contains("Readiness probe failed")) and
    (.message | contains("503"))) | .message] |
  if length > 0 then .[] else error("No HTTP 503 readiness event") end
'
helm history "$release"
helm history "$release" -o json | jq -e '
  length == 3 and
  .[1].revision == 2 and .[1].status == "failed" and
  .[2].revision == 3 and .[2].status == "deployed" and
  (.[2].description | startswith("Rollback to 1"))
' >/dev/null
test "$(kubectl get deployment "$release" -o 'jsonpath={.spec.template.spec.containers[0].image}')" = "$image:v1"
# Use a fresh port-forward and check the version in the live response.
smoke v1
echo 'Verified Helm rollback: revision 2 failed, revision 3 restored v1.'

helm upgrade "$release" "$chart" --set-string image.tag=v2 --atomic --timeout 90s
smoke v2
