# Argo Rollouts: metric-driven canary abort on Istio

This exercise builds on the [manual Istio traffic drill](istio-traffic-rollback.md). The Rollout controller manages stable and canary Services and the Istio VirtualService. A new release remains Ready, but its synthetic business endpoint `/work` returns HTTP 503. Prometheus records real work requests, and an inline AnalysisRun automatically aborts when the canary error ratio exceeds 10%.

```mermaid
flowchart TD
    Rollout["Rollout: 20% canary, pause, analysis"] --> Controller["Argo Rollouts controller"]
    Controller -->|Select ReplicaSet hashes| Services["Stable and canary Services"]
    Controller -->|Configure 80/20| Route["Istio VirtualService"]
    Client["In-mesh client"] --> Proxy["Envoy"]
    Route -.-> Proxy
    Proxy -->|80%| Stable["Stable v1: work 200"]
    Proxy -->|20%| Canary["Canary v2: work 503, Ready"]
    Services -.-> Stable
    Services -.-> Canary
    Stable -->|Per-pod counters| Metrics["Prometheus"]
    Canary -->|Per-pod counters| Metrics
    Metrics -->|Exact canary hash: error ratio| Analysis["AnalysisRun Failed"]
    Analysis --> Controller
    Controller -->|Abort: 100/0| Route
```

## Run

From the repository root, with Docker, kind, kubectl, istioctl 1.32.1, jq, Python 3, Git, curl and sha256sum:

```bash
python3 scripts/test-rollouts-traffic.py -v
python3 scripts/test-rollouts-analysis.py -v
bash scripts/demo-rollouts.sh
```

The drill creates a temporary kind cluster with its own kubeconfig, installs Istio and the pinned Argo Rollouts v1.10.2 controller, loads local images, and starts Prometheus v3.16.0 and the Rollout in the lab namespace. It deletes the cluster on exit. The controller installation manifest is checked against its published release checksum.

## What the assertions prove

1. Initial Rollout is Healthy, route 100/0; 100 version and 100 work requests go to v1.
2. Updating the Rollout pod template starts a canary. The controller configures 80/20 and pauses for 90 seconds. Both ReplicaSets are available and the Services select their distinct hashes.
3. Requests through the injected client see both versions. `/version` is healthy for both, but `/work` returns 200 for v1 and 503 for v2. Each response identifies the expected source revision. An exact traffic split is not required: weights are probabilities.
4. Prometheus discovers app pods individually and relabels the controller-managed pod-template hash as `rollout_hash`. The AnalysisTemplate receives the latest hash and computes the cumulative 503 / total work-request ratio for that hash, with at least five actual canary requests. No readiness probes or stable traffic enter the metric; no request is counted twice by mesh reporters. The temporary cluster and single rollout make this cumulative ratio useful for a deterministic drill, not a production SLO window.
5. The script waits for `status.abort`; requires a Failed AnalysisRun belonging to the same Rollout and hash; verifies a finite measured ratio in (0.1, 1]; and rejects missing data, provider errors, or unrelated analysis. No manual abort, weight patch, or image revert is issued.
6. The controller returns weights to 100/0. The stable hash and Service selector are unchanged. Fresh batches of 100 version and 100 work requests through the same stable hostname return only healthy v1 from the expected source revision.

This is automatic **traffic recovery**, not a Git revert or proof of zero downtime. The desired pod template still points to v2 and the aborted Rollout is not a successful deployment. In a real service, use a suitable time window and sufficient traffic volume, and decide how to reconcile the desired state.

**Interview question:** Why is a healthy readiness probe not enough to promote a canary? How do we know that the rollback is caused by measured errors rather than an unavailable metric provider?

[Istio integration](https://argo-rollouts.readthedocs.io/en/stable/features/traffic-management/istio/) · [Inline analysis](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/#inline-analysis) · [Prometheus metric provider](https://argo-rollouts.readthedocs.io/en/stable/analysis/prometheus/) · [Prometheus pod discovery](https://prometheus.io/docs/prometheus/latest/configuration/configuration/#kubernetes_sd_config) · [Controller release v1.10.2](https://github.com/argoproj/argo-rollouts/releases/tag/v1.10.2)
