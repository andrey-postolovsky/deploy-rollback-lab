# Kubernetes rollback drill

The chart packages the same HTTP service as the Compose lab and points its readiness probe at `/readyz`. It uses local images (`imagePullPolicy: Never`).

With Docker, kind, Helm 3, kubectl, jq, curl, and Python 3 installed, run from the repository root:

```bash
helm lint --strict kubernetes/chart
bash scripts/demo-kind.sh
```

Keep local port 8080 free for the smoke checks. The script creates a temporary kind cluster with its own kubeconfig, loads the three local images, and removes that cluster on exit.

The drill installs `v1`, attempts an unready upgrade, checks that revision 2 failed and Helm created a deployed revision 3 with the `v1` image, and tests the recovered app through a fresh port-forward to the Ready, non-terminating pod of the active ReplicaSet with the expected image. The script waits for actual HTTP connectivity (bounded startup only), then checks health, readiness, version and source revision without retrying assertion failures. On failure it prints the forwarding target and log alongside Kubernetes diagnostics. Then the drill deploys and verifies `v2`. This is a pod-level verification, not a Service routing or downtime measurement. A successful response from an old pod on its own does not prove rollback.

Compose uses `scripts/deploy.sh` to restore the previous image. Here Kubernetes reports failed readiness, while Helm 3's `--atomic` upgrade initiates rollback.
