# Istio traffic rollback on kind

Helm and Argo CD change the desired workload version. This drill keeps both versions running and changes only which version gets requests.

To run the same drill as CI, use `bash scripts/demo-istio.sh`. For a step-by-step walkthrough, follow the commands below instead.

## Prepare a disposable mesh

Use Docker, kind, kubectl, Helm, Python 3, and istioctl 1.32.1. Run from the repository root. Start in a fresh shell and use only the disposable kubeconfig below.

```bash
lab_dir=$(mktemp -d)
export KUBECONFIG="$lab_dir/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker
kind create cluster --name rollback-mesh --kubeconfig "$KUBECONFIG" --wait 120s
test "$(kubectl config current-context)" = kind-rollback-mesh
istioctl install --set profile=minimal -y
kubectl create namespace rollback-mesh
kubectl label namespace rollback-mesh istio-injection=enabled
k() { kubectl -n rollback-mesh "$@"; }

for version in v1 v2; do
  docker build --build-arg APP_VERSION="$version" -t "deploy-rollback-lab:$version" .
  kind load docker-image "deploy-rollback-lab:$version" --name rollback-mesh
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
k get pod traffic-client -o 'jsonpath={.status.containerStatuses[*].name}{"\n"}{.status.initContainerStatuses[*].name}{"\n"}'
```

Confirm that the client lists `istio-proxy` before continuing. Kubernetes may report a native sidecar under `initContainerStatuses` rather than `containerStatuses`. Requests go through that proxy, not a direct pod port-forward.

## Change route weights and measure responses

```bash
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

route 90 10
# Wait a few seconds for the route to reach the client proxy.
sample canary

route 100 0
# Wait for the updated route before sampling.
sample rollback
k get deployments app-v1 app-v2
kind delete cluster --name rollback-mesh
```

A 90/10 route should yield mostly v1 and some v2. One batch need not have exactly ten v2 responses. If a batch fails, inspect the client's routes with istioctl proxy-config routes traffic-client -n rollback-mesh. After rollback, the sample should return only v1 while both deployments are still available.

**Interview question:** What did the traffic rollback change, and what stayed running?

[Istio traffic shifting](https://istio.io/latest/docs/tasks/traffic-management/traffic-shifting/) · [Sidecar injection](https://istio.io/latest/docs/setup/additional-setup/sidecar-injection/)
