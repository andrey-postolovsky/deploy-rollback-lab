#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
for tool in docker kind kubectl istioctl jq python3 git curl sha256sum; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done

lab_dir=$(mktemp -d)
cluster="rollback-rollouts-$$-$RANDOM"
export KUBECONFIG="$lab_dir/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker
source_revision=$(git rev-parse --verify HEAD)
k() { kubectl -n rollback-rollouts "$@"; }

cleanup() {
  local rc=$?
  if (( rc != 0 )) && [[ -s $KUBECONFIG ]]; then
    k --request-timeout=8s get rollout,analysisrun,rs,pods,svc,virtualservice -o wide || true
    k --request-timeout=8s get events --sort-by=.lastTimestamp || true
    k --request-timeout=8s get rollout app -o yaml || true
    k --request-timeout=8s get analysisrun -o yaml || true
    k --request-timeout=8s logs deployment/rollout-prometheus --tail=80 || true
    timeout 15s istioctl proxy-config routes traffic-client -n rollback-rollouts || true
  fi
  kind delete cluster --name "$cluster" || true
  rm -rf -- "$lab_dir"
}
trap cleanup EXIT
kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
test "$(kubectl config current-context)" = "kind-$cluster"

istioctl install --set profile=minimal --readiness-timeout=180s -y
kubectl create namespace argo-rollouts
rollouts_version=v1.10.2
curl -fsSL --retry 3 "https://github.com/argoproj/argo-rollouts/releases/download/$rollouts_version/install.yaml" -o "$lab_dir/rollouts.yaml"
printf '%s  %s\n' b8280994791eaee7eb91c8b84450efcc6e0292fca5aafc18c1b0ebc5d18dbefe "$lab_dir/rollouts.yaml" | sha256sum -c
kubectl apply -n argo-rollouts --server-side -f "$lab_dir/rollouts.yaml"
kubectl wait crd/rollouts.argoproj.io crd/analysisruns.argoproj.io crd/analysistemplates.argoproj.io --for=condition=Established --timeout=90s
kubectl -n argo-rollouts rollout status deployment/argo-rollouts --timeout=180s

kubectl create namespace rollback-rollouts
kubectl label namespace rollback-rollouts istio-injection=enabled
for version in v1 v2; do
  docker build --build-arg APP_VERSION="$version" --build-arg APP_SOURCE_REVISION="$source_revision" -t "deploy-rollback-lab:$version" .
  kind load docker-image "deploy-rollback-lab:$version" --name "$cluster"
done
k apply -f kubernetes/rollouts/prometheus.yaml
k rollout status deployment/rollout-prometheus --timeout=180s
k apply -f kubernetes/rollouts/canary.yaml
k wait rollout/app --for=jsonpath='{.status.phase}'=Healthy --timeout=180s

k run traffic-client --image=deploy-rollback-lab:v1 --image-pull-policy=Never \
  --restart=Never --command -- python -c 'import time; time.sleep(3600)'
k wait pod/traffic-client --for=condition=Ready --timeout=120s
k get pod traffic-client -o json |
  jq -e 'any((.status.containerStatuses // []) + (.status.initContainerStatuses // []) | .[];
    .name == "istio-proxy" and .ready)' >/dev/null

assert_weights() {
  k get virtualservice app -o json | jq -e --argjson stable "$1" --argjson canary "$2" '
    .spec.http[] | select(.name == "primary") | .route |
    length == 2 and
    any(.[]; .destination.host == "app-stable" and .weight == $stable) and
    any(.[]; .destination.host == "app-canary" and .weight == $canary)
  ' >/dev/null
}
check_traffic() {
  local mode=$1 attempt
  for attempt in 1 2 3 4 5; do
    if k exec -i traffic-client -c traffic-client -- python - "$mode" "$source_revision" < scripts/sample-rollouts-traffic.py; then
      return 0
    fi
    echo "Waiting for $mode traffic to converge ($attempt/5)" >&2
    sleep 4
  done
  return 1
}
assert_weights 100 0
check_traffic stable
check_traffic work-stable

# Change the pod template only; the controller owns the route weights.
# v2 remains Ready but the synthetic /work endpoint returns HTTP 503.
k patch rollout app --type=json -p '[{"op":"replace","path":"/spec/template/spec/containers/0/image","value":"deploy-rollback-lab:v2"},{"op":"replace","path":"/spec/template/spec/containers/0/env/0/value","value":"1"}]'
k wait rollout/app --for=jsonpath='{.status.phase}'=Paused --timeout=240s

status=$(k get rollout app -o json)
stable=$(jq -er '.status.stableRS | select(length > 0)' <<< "$status")
canary=$(jq -er '.status.currentPodHash | select(length > 0)' <<< "$status")
test "$stable" != "$canary"
for pair in "app-stable:$stable:v1" "app-canary:$canary:v2"; do
  IFS=: read -r service hash version <<< "$pair"
  test "$(k get service "$service" -o 'jsonpath={.spec.selector.rollouts-pod-template-hash}')" = "$hash"
  k get rs -l "rollouts-pod-template-hash=$hash" -o json |
    jq -e --arg image "deploy-rollback-lab:$version" '
      .items | length == 1 and (.[0].status.availableReplicas // 0) >= 1 and
      .[0].spec.template.spec.containers[0].image == $image
    ' >/dev/null
done
# No manual route update: assert the controller performed setWeight: 20.
assert_weights 80 20
check_traffic canary
echo 'Verified the paused canary: controller-managed 80/20 route, distinct ready ReplicaSets, and real v1/v2 responses.'
check_traffic work-canary

# Wait for the timed pause to elapse and the controller to make the decision.
# Never call abort, patch weights, or revert the image in this drill.
k wait rollout/app --for=jsonpath='{.status.abort}'=true --timeout=240s
uid=$(jq -er '.metadata.uid' <<< "$status")
run=$(k get analysisrun -o json | jq -cer --arg uid "$uid" --arg hash "$canary" '
  [.items[] | select(any(.metadata.ownerReferences[]?; .uid == $uid)) |
    select(any(.spec.args[]?; .name == "canary-hash" and .value == $hash))] |
  select(length == 1) | .[0]')
python3 scripts/assert-rollouts-analysis.py <<< "$run"

for attempt in {1..30}; do
  if assert_weights 100 0; then break; fi
  sleep 2
done
assert_weights 100 0
status=$(k get rollout app -o json)
jq -e --arg stable "$stable" '.status.abort == true and .status.stableRS == $stable' <<< "$status" >/dev/null
test "$(k get service app-stable -o 'jsonpath={.spec.selector.rollouts-pod-template-hash}')" = "$stable"
check_traffic stable
check_traffic work-stable
echo 'Verified automatic abort: failed measured analysis, 100/0 route, same stable ReplicaSet, 100 fresh successful v1 work responses.'
