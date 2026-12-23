# Argo Rollouts: controller-driven canary traffic

This exercise builds on the [manual Istio traffic drill](istio-traffic-rollback.md). Here a Rollout controller manages the stable and canary Services and the Istio VirtualService; the script never patches traffic weights. Both application versions are healthy. The first step is to prove that a new release receives a limited amount of real traffic and stops at a pause.

```mermaid
flowchart TD
    Rollout["Rollout: setWeight 20, pause"] --> Controller["Argo Rollouts controller"]
    Controller -->|Select ReplicaSet hashes| Services["Stable and canary Services"]
    Controller -->|Configure 80/20| Route["Istio VirtualService"]
    Client["In-mesh client"] --> Proxy["Envoy"]
    Route -.-> Proxy
    Proxy -->|80%| Stable["Stable v1"]
    Proxy -->|20%| Canary["Canary v2"]
    Services -.-> Stable
    Services -.-> Canary
```

## Run

From the repository root, with Docker, kind, kubectl, istioctl 1.32.1, jq, Python 3, Git, curl and sha256sum:

```bash
python3 scripts/test-rollouts-traffic.py -v
bash scripts/demo-rollouts.sh
```

The drill creates a temporary kind cluster with its own kubeconfig, installs Istio and the pinned Argo Rollouts v1.10.2 controller, loads local images, then applies `kubernetes/rollouts/canary.yaml` in the lab namespace. It deletes the cluster on exit. The controller installation manifest is checked against its published release checksum.

## What the assertions prove

1. Initial rollout is Healthy, the route is 100/0, and a sample of 100 requests through the injected client returns v1.
2. Updating only the Rollout's image starts a canary. The controller pauses at 20% canary traffic.
3. The two Services select distinct ReplicaSets by hash, each available with the expected image. The VirtualService reports 80/20.
4. A new 100-request batch to the stable Service hostname sees both versions, mostly v1. Without mesh routing, that Service selects only v1, so a plain Kubernetes Service cannot explain the mixed result. Every response reports the expected source revision. An exact 80/20 sample is not required: the weights are probabilities.

The output of this test is a canary baseline, not an automatic rollback. No analysis gate, promotion, or abort is performed. The next exercise will use actual metrics to fail an AnalysisRun and verify that the controller returns traffic to stable.

**Interview question:** What does Argo Rollouts change that a plain Kubernetes Deployment cannot do by itself? Why does checking the VirtualService alone not prove that the route works?

[Istio integration](https://argo-rollouts.readthedocs.io/en/stable/features/traffic-management/istio/) · [Controller release v1.10.2](https://github.com/argoproj/argo-rollouts/releases/tag/v1.10.2)
