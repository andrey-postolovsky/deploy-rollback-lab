# Deploy Rollback Lab

A single-host deployment demo for Docker Compose. GitHub Actions deploys a healthy image, rejects a release that fails readiness, verifies that the previous version is back, and then deploys a corrected image.

| Endpoint | Purpose |
| --- | --- |
| `/healthz` | Confirms that the HTTP process responds |
| `/readyz` | Gates rollout using the Compose health check |
| `/version` | Identifies the image currently serving requests |

## Run the rollout drill

Requires Docker with Compose v2 (`up --wait`), Bash, curl and Python 3. The service binds to `127.0.0.1:8080`.

```bash
docker build --build-arg APP_VERSION=v1 -t deploy-rollback-lab:v1 .
bash scripts/deploy.sh deploy-rollback-lab:v1
bash scripts/smoke.sh v1

docker build --build-arg APP_VERSION=bad --build-arg APP_READY=0 -t deploy-rollback-lab:bad .
if bash scripts/deploy.sh deploy-rollback-lab:bad; then
  echo 'The unready image should have been rejected.' >&2
else
  bash scripts/smoke.sh v1
fi

docker build --build-arg APP_VERSION=v2 -t deploy-rollback-lab:v2 .
bash scripts/deploy.sh deploy-rollback-lab:v2
bash scripts/smoke.sh v2

docker compose down
```

## What happens during a rollout

1. The script takes a lock in the checkout and tags the current healthy container's image ID for recovery.
2. Compose starts the selected image and waits up to 30 seconds for its HTTP readiness check.
3. If rollout fails, the script prints logs and restores the saved image. A failure still returns a nonzero status after a successful rollback. On a failed first deployment, the script removes the failed container.

The app runs as a numeric non-root user with a read-only filesystem, all Linux capabilities dropped and `no-new-privileges`. The CI workflow has read-only repository permissions. Rollouts replace a single container, so a short gap in availability is expected. Run deployments from the same checkout to share the lock. If the script is killed and `.deploy-lock` remains, confirm that no rollout is active before removing the empty directory.
