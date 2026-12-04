# Deploy Rollback Lab

[![Deploy and rollback CI](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/workflows/ci.yml)

A single-host deployment lab for Docker Compose. GitHub Actions exercises a readiness-gated rollout, automatic recovery to the last healthy image, and a corrected release. Prometheus and Grafana show which release was ready at each stage of the drill.

![Terminal output from the rollout drill showing v1 becoming ready, the bad release failing readiness, v1 being restored, and v2 becoming ready](docs/rollback-demo.gif)

The GIF uses terminal output from a local Docker Compose run. Build output and repeated log lines were omitted.

## Architecture

```mermaid
flowchart LR
    CI["GitHub Actions"] -->|"Build local images and run the drill"| Deploy["deploy.sh"]
    Deploy -->|"Lock and save the healthy image ID"| Saved["Local rollback tag"]
    Deploy -->|"Start the candidate and wait"| Compose["Docker Compose"]
    Compose -->|"Probe /readyz"| App["Python HTTP service"]
    Compose -->|"Unhealthy or timed out"| Rollback["Restore the saved image"]
    Saved --> Rollback
    Rollback -->|"Start and wait again"| Compose
    CI -->|"Verify /healthz, /readyz, /version"| App
    Prometheus -->|"Scrape /metrics every second"| App
    Grafana -->|"Query readiness and reachability"| Prometheus
```

## Run the rollout drill

Requires Docker with Compose v2 or newer and support for `up --wait`, plus Bash, curl, and Python 3. Host ports bind to `127.0.0.1`.

```bash
# Optional. Start before the drill to capture the failure and recovery.
docker compose --profile monitoring up -d prometheus grafana
curl --retry 20 --retry-delay 1 --retry-all-errors -fsS http://127.0.0.1:9090/-/ready

bash scripts/demo.sh
```

The drill builds three local images, deploys `v1`, checks that `bad` exits with status 1 and restores `v1`, then deploys `v2`. Smoke checks verify the running version after each stage. To deploy an individual image, run `bash scripts/deploy.sh <local-image:tag>`.

| Endpoint | Purpose |
| --- | --- |
| `/healthz` | Confirms that the HTTP process responds |
| `/readyz` | Returns 503 for an unready release and gates deployment through the Compose health check |
| `/version` | Reports the running image version |
| `/metrics` | Exposes a Prometheus readiness gauge labeled by release version |

## Observe the rollback

Open the [Grafana dashboard](http://127.0.0.1:3000/d/deploy-rollback-lab) to see **Application reachability** and **Readiness by release**. The expected sequence is **v1 ready → bad unready → v1 ready → v2 ready**. Brief gaps may appear while Compose replaces the single app container. Prometheus also exposes the [scrape target](http://127.0.0.1:9090/targets) on the host.

Grafana is provisioned with the Prometheus data source and the dashboard at startup. The local Grafana instance allows anonymous Viewer access. With monitoring enabled, run `python3 scripts/verify-monitoring.py` within five minutes of the drill to verify the unready sample in Prometheus and the current ready release through Grafana.

Stop the lab with `docker compose --profile monitoring down`. Add `--volumes` to remove its stored metrics.

## Rollout and safety

1. The deploy script takes a lock in the checkout and tags the current healthy container's image ID for recovery.
2. Compose starts the candidate and waits up to 30 seconds for its HTTP readiness check.
3. On failure, the script prints the candidate's logs and restores the saved image. The deployment still exits with status 1. If the first deployment fails, the script removes the failed container.

The app runs as a numeric non-root user with a read-only filesystem, all Linux capabilities dropped, and `no-new-privileges`. GitHub Actions has read-only repository permissions. Run deployments from the same checkout to share the lock. If the script is killed and `.deploy-lock` remains, confirm that no rollout is active before removing the empty directory.
