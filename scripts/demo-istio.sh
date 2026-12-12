#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
for tool in docker kind kubectl helm istioctl jq python3; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done

lab_dir=$(mktemp -d)
cluster="rollback-mesh-$$-$RANDOM"
export KUBECONFIG="$lab_dir/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker

cleanup() {
  local rc=$?
  if (( rc != 0 )) && [[ -s $KUBECONFIG ]]; then
    kubectl --request-timeout=8s get pods -A -o wide || true
    kubectl -n rollback-mesh --request-timeout=8s get events --sort-by=.lastTimestamp || true
    timeout 15s istioctl proxy-config routes traffic-client -n rollback-mesh || true
  fi
  kind delete cluster --name "$cluster" || true
  rm -rf -- "$lab_dir"
}
trap cleanup EXIT
kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
test "$(kubectl config current-context)" = "kind-$cluster"

istioctl install --set profile=minimal --readiness-timeout=180s -y
kubectl create namespace rollback-mesh
kubectl label namespace rollback-mesh istio-injection=enabled
k() { kubectl -n rollback-mesh "$@"; }

for version in v1 v2; do
  docker build --build-arg APP_VERSION="$version" -t "deploy-rollback-lab:$version" .
  kind load docker-image "deploy-rollback-lab:$version" --name "$cluster"
  helm upgrade --install "app-$version" kubernetes/chart -n rollback-mesh \
    --set-string "image.tag=$version" --wait --timeout 120s
done
# app is the stable hostname; the version-specific Services are routing targets.
for spec in app:app-v1 app-v1:app-v1 app-v2:app-v2; do
  service=${spec%:*}
  release=${spec#*:}
  k create service clusterip "$service" --tcp=8080:8080 --dry-run=client -o json |
    python3 -c 'import json,sys; s=json.load(sys.stdin); s["spec"]["selector"]={"app.kubernetes.io/instance":sys.argv[1]}; s["spec"]["ports"][0]["name"]="http"; json.dump(s,sys.stdout)' "$release" |
    k apply -f -
done

k run traffic-client --image=deploy-rollback-lab:v1 --image-pull-policy=Never \
  --restart=Never --command -- python -c 'import time; time.sleep(3600)'
k wait pod/traffic-client --for=condition=Ready --timeout=120s
k get pod traffic-client -o json |
  jq -e 'any((.status.containerStatuses // []) + (.status.initContainerStatuses // []) | .[];
    .name == "istio-proxy" and .ready)' >/dev/null
echo 'The traffic client has a ready Istio sidecar.'

route() {
  k apply -f - <<YAML
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: app
spec:
  hosts:
    - app.rollback-mesh.svc.cluster.local
  http:
    - route:
        - destination:
            host: app-v1.rollback-mesh.svc.cluster.local
            port: {number: 8080}
          weight: $1
        - destination:
            host: app-v2.rollback-mesh.svc.cluster.local
            port: {number: 8080}
          weight: $2
YAML
}

sample() {
  k exec -i traffic-client -c traffic-client -- python - "$1" <<'PY'
import collections
import json
import sys
import urllib.request

counts = collections.Counter()
url = "http://app.rollback-mesh.svc.cluster.local:8080/version"
for _ in range(100):
    with urllib.request.urlopen(url, timeout=3) as response:
        counts[json.load(response)["version"]] += 1
print(dict(counts))
if set(counts) - {"v1", "v2"}:
    raise SystemExit("Unexpected version")
if sys.argv[1] == "canary" and not 1 <= counts["v2"] <= 25:
    raise SystemExit("Expected some v2 responses and mostly v1")
if sys.argv[1] == "rollback" and counts["v1"] != 100:
    raise SystemExit("Expected only v1")
PY
}


check_traffic() {
  local mode=$1
  local attempt
  for attempt in 1 2 3 4 5; do
    if sample "$mode"; then return 0; fi
    echo "Waiting for the $mode route to take effect ($attempt/5)" >&2
    sleep 4
  done
  return 1
}

route 90 10
check_traffic canary
route 100 0
check_traffic rollback

# Traffic returned to v1 without removing either deployed version.
k get deployments app-v1 app-v2 -o json |
  jq -e '.items | length == 2 and all(.[]; .status.availableReplicas == 1)' >/dev/null
echo "Both versions stayed available after traffic returned to v1."
