#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
for tool in docker kind helm kubectl jq curl python3 git; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done

tmp=$(mktemp -d)
cluster="rollback-lab-$$-$RANDOM"
export KUBECONFIG="$tmp/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker
release=rollback-lab
chart=kubernetes/chart
image=deploy-rollback-lab
source_revision=$(git rev-parse --verify HEAD)
forward_pid=
forward_pod=
source scripts/kind-forward.sh
cleanup() {
  local status=$?
  if [[ -n $forward_pid ]]; then
    kill "$forward_pid" 2>/dev/null || true
    wait "$forward_pid" 2>/dev/null || true
  fi
  if (( status != 0 )) && [[ -s $KUBECONFIG ]]; then
    printf 'Last port-forward target: %s\n' "${forward_pod:-none}" >&2
    if [[ -f $tmp/forward.log ]]; then
      cat "$tmp/forward.log" >&2
    fi
    kubectl get deployments,replicasets,pods -o wide || true
    kubectl get events --sort-by=.lastTimestamp || true
    helm history "$release" || true
  fi
  kind delete cluster --name "$cluster" || true
  rm -rf -- "$tmp"
}
trap cleanup EXIT

assert_source_revision() {
  local expected=$1 payload actual
  payload=$(curl -fsS --max-time 5 http://127.0.0.1:8080/version) || return 1
  actual=$(jq -er '.source_revision | select(type == "string" and length > 0)' <<< "$payload") || {
    echo 'No source revision in /version' >&2
    return 1
  }
  if [[ $actual != "$expected" ]]; then
    printf 'Expected source revision %s, got %s\n' "$expected" "$actual" >&2
    return 1
  fi
}

smoke() {
  local tag=$1 check_mismatch=${2:-} wrong output
  kubectl rollout status "deployment/$release" --timeout=90s
  forward_pod=$(select_ready_pod "$release" "$image:$tag")
  printf 'Forwarding Ready pod %s (expected image %s:%s)\n' "$forward_pod" "$image" "$tag"
  kubectl port-forward --address 127.0.0.1 "pod/$forward_pod" 8080:8080 >"$tmp/forward.log" 2>&1 &
  forward_pid=$!
  wait_for_kind_forward "$forward_pid" "$tmp/forward.log"
  bash scripts/smoke.sh "$tag"
  assert_source_revision "$source_revision"
  if [[ $check_mismatch == check-mismatch ]]; then
    # The endpoint is healthy and has the right release name, but the
    # build revision it reports does not match this test expectation.
    wrong="0${source_revision:1}"
    if [[ $wrong == "$source_revision" ]]; then wrong="1${source_revision:1}"; fi
    if output=$(assert_source_revision "$wrong" 2>&1); then
      echo 'Expected source revision check to fail.' >&2
      return 1
    fi
    if [[ $output != "Expected source revision $wrong, got $source_revision" ]]; then
      printf 'Unexpected result from revision check: %s\n' "$output" >&2
      return 1
    fi
    echo 'Verified that a healthy same-version response fails the wrong-revision check.'
  fi
  kill "$forward_pid" 2>/dev/null || true
  wait "$forward_pid" 2>/dev/null || true
  forward_pid=
}

kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
for tag in v1 bad v2; do
  ready=1
  if [[ $tag == bad ]]; then ready=0; fi
  docker build --build-arg APP_VERSION="$tag" --build-arg APP_READY="$ready" \
    --build-arg APP_SOURCE_REVISION="$source_revision" -t "$image:$tag" .
done
kind load docker-image "$image:v1" "$image:bad" "$image:v2" --name "$cluster"

helm install "$release" "$chart" --atomic --timeout 90s
smoke v1 check-mismatch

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
