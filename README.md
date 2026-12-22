# Deploy Rollback Lab

[![Deploy and rollback CI](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/workflows/ci.yml)

Four rollback drills for the same HTTP service. Docker Compose, Helm, and Argo CD recover from an unready release (`/readyz` returns HTTP 503). Istio instead redirects traffic between two healthy versions without replacing either deployment.

## Choose a rollback drill

| Drill | What starts recovery | How recovery is verified | Verified CI example |
| --- | --- | --- | --- |
| [Docker Compose](#run-the-rollout-drill) | The deploy script restores the saved image after the new release fails its health check. | Fresh checks on `/healthz`, `/readyz`, and `/version` confirm that `v1` is back. | [Job log](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/50081722559/job/154403996579) |
| [Helm on kind](kubernetes/README.md) | Helm 3 `--atomic` rolls back the upgrade if the workload doesn’t become ready before the upgrade timeout. | Helm records revision 2 as failed and revision 3 as deployed with the `v1` image; a fresh smoke test passes. | [Job log](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/50081722559/job/154403996337) |
| [Argo CD on kind](docs/argo-cd-rollback.md) | You revert the bad Git commit; Argo CD syncs the revert. | The app reports the exact revert commit, the deployment is healthy with the desired `v1` image, and a fresh smoke test passes. | [Job log](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/50081722528/job/154403996276) |
| [Istio on kind](docs/istio-traffic-rollback.md) | The lab changes VirtualService route weights from 90/10 to 100/0. | A fresh sample of 100 requests returns only `v1`, while both deployments stay available. | [Job log](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/48962020188/job/150593186518) |

The job links are recorded examples from tested revisions, not the current status of `main`. The badge tracks Compose and Helm; Argo CD and Istio have separate PR workflows. Compose and Helm initiate rollback automatically; Argo CD requires a Git revert, while Istio requires an explicit route change.

![Docker Compose terminal output showing a failed rollout, rollback to v1, and successful deployment of v2](docs/rollback-demo.gif)

Excerpt from a local Docker Compose run.

## Docker Compose architecture

```mermaid
flowchart LR
    CI["GitHub Actions"] -->|"Build images and run the drill"| Deploy["deploy.sh"]
    Deploy -->|"Tag the last healthy image"| Saved["Local rollback tag"]
    Deploy -->|"Start the new release and wait for health"| Compose["Docker Compose"]
    Compose -->|"Probe /readyz"| App["Python HTTP service"]
    Compose -->|"Unhealthy or timed out"| Rollback["Restore the saved image"]
    Saved --> Rollback
    Rollback -->|"Start the previous release"| Compose
    CI -->|"Verify /healthz, /readyz, /version"| App
    Prometheus -->|"Scrape /metrics every second"| App
    Grafana -->|"Query readiness and reachability"| Prometheus
```

## Kubernetes recovery paths

### Helm: restore the workload

```mermaid
flowchart TD
    Upgrade["Helm upgrade --atomic"] -->|Deploy bad image| Workload["Kubernetes Deployment"]
    Workload --> Probe["Readiness probe returns HTTP 503"]
    Probe --> Timeout["Upgrade fails at timeout"]
    Timeout --> Rollback["Helm restores revision 1 as revision 3"]
    Rollback --> Verify["Fresh smoke test verifies v1"]
```

Kubernetes reports readiness; Helm decides to roll back. The kind drill also checks the source revision reported by the running build.

### Argo CD: restore the desired state in Git

```mermaid
flowchart TD
    Desired["Git: bad image tag"] --> Sync["Argo CD syncs bad commit"]
    Sync --> Workload["Deployment: bad pod unready"]
    Workload -->|Operator sees HTTP 503| Revert["Operator reverts Git commit"]
    Revert --> Apply["Argo CD syncs revert commit"]
    Apply --> Ready["Healthy v1 deployment"]
    Ready --> Verify["Verify exact revert SHA and fresh smoke test"]
```

Argo CD applies the desired state. The revert is a separate operator action, not an automatic rollback on failed readiness.

### Istio: restore the route, not the workload

```mermaid
flowchart TD
    Client["Traffic client: /version"] --> Proxy["Client Envoy sidecar"]
    Route["VirtualService: 90/10 then 100/0"] -.-> Proxy
    Proxy -->|90% then 100%| Stable["Service app-v1"]
    Proxy -->|10% then 0%| Canary["Service app-v2"]
    Stable --> V1["v1 deployment: available"]
    Canary --> V2["v2 deployment: available"]
```

The existing drill changes the weights explicitly, then sends a new 100-request sample through the mesh. The configured weights are not measured percentages; the sample must return only v1 after rollback. Both deployments remain available.

## Run the rollout drill

You’ll need Docker Compose v2 or later with support for `up --wait`, plus Bash, curl, and Python 3. Compose publishes the app at `127.0.0.1:8080`.

```bash
# Optional monitoring. Start it before the drill to record the rollback.
docker compose --profile monitoring up -d prometheus grafana
curl --retry 20 --retry-delay 1 --retry-all-errors -fsS http://127.0.0.1:9090/-/ready

bash scripts/demo.sh
```

The deploy script returns exit code 1 for the failed rollout, even when rollback succeeds. Smoke tests check `/healthz`, `/readyz`, and `/version` after the initial deploy, the rollback, and the final deploy. To try a single local image, run `bash scripts/deploy.sh <local-image:tag>`.

| Endpoint | Purpose |
| --- | --- |
| `/healthz` | Confirms that the HTTP process responds |
| `/readyz` | Returns 503 for an unready release and gates deployment through the Compose health check |
| `/version` | Reports the running image version |
| `/metrics` | Exposes a Prometheus readiness gauge labeled by release version |

## Measure recovery time

The drill prints recovery time from the start of the unready deployment to the point when the previous release passes its smoke checks. GitHub Actions also records it in the run summary. The measurement includes failure detection, container replacement, and smoke checks; it is not user-visible downtime or a production recovery objective. Compare runs on the same runner or host when tuning the rollout.

### CI reference run

In the [December 4 Compose integration job](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/47387757512/job/145232578824), verified recovery took **32.18 seconds**. The restored `v1` passed smoke checks, then `v2` passed its smoke checks and the monitoring verification. Use this as a reference run, not a threshold: the job does not measure continuous availability.

### Troubleshoot an unready rollout

1. From the lab checkout, inspect the app before stopping the stack:

   ```bash
   docker compose ps --all app
   docker compose logs --no-color --tail=30 app
   ```

2. Check the deploy output. Exit code 1 means the requested deploy failed, not that rollback worked. Look for `Previous version restored`, then verify the expected version independently (use `v1` for this drill):

   ```bash
   bash scripts/smoke.sh v1
   ```

3. If both deploy and rollback failed, or if there was no healthy previous release, do not report recovery. Keep the deploy output for diagnosis: after a successful rollback, the current app logs may show only the restored container, not the failed one. In CI, check the deploy step and the failure diagnostics before reviewing the cleanup step.

## Watch the rollout in Grafana

Open the [Grafana dashboard](http://127.0.0.1:3000/d/deploy-rollback-lab) and look at **Readiness by release**. You should see `v1` ready, `bad` unready, `v1` ready again, then `v2` ready. **Application reachability** shows whether Prometheus can scrape the app. Expect brief gaps while Compose replaces the container. You can also check the [Prometheus target page](http://127.0.0.1:9090/targets).

Grafana loads the Prometheus data source and dashboard on startup. Anonymous users have Viewer access. Both tools bind to localhost. Run `python3 scripts/verify-monitoring.py` within five minutes of the drill to check that Prometheus recorded `bad` as unready and Grafana can query the ready `v2` release.

Stop the lab with `docker compose --profile monitoring down`. Add `--volumes` to remove its stored metrics.

## How rollback works

1. The deploy script acquires a lock in the checkout. If the running container is healthy, the script tags its image by ID for rollback.
2. Compose starts the new release and waits up to 30 seconds for its health check to pass. That check calls `/readyz`.
3. If the rollout fails, the script prints the container logs and restores the saved image. On a failed first deploy, it removes the failed container.

The app runs as a numeric non-root user with a read-only filesystem, all Linux capabilities dropped, and `no-new-privileges`. GitHub Actions has read-only repository permissions. Run deployments from the same checkout to share the lock. If the script is killed and `.deploy-lock` remains, confirm that no rollout is active before removing the empty directory.
