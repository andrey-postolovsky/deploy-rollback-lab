# Argo CD: recover by reverting Git

Use the lab chart to compare two recovery paths. In the verified kind drill, Helm's `--atomic` restores the previous release. Here Argo CD renders the chart, but Git declares the desired image. After a bad rollout, **you** revert the Git commit; Argo CD applies that change. A synced app can still be unhealthy.

## 1. Prepare an isolated lab

Start in a clean checkout of `main` with `kubernetes/chart` present. Use Docker, kind, kubectl, Git, curl, and Python 3. Authenticate Git to push to your copy of the public repository. Use a disposable branch, not `main` or a review branch. If using a fork, point `origin` and `repoURL` at your public fork. If `gitops-practice` already exists, choose a fresh name and use it in both the push command and `targetRevision`.

```bash
git switch -c gitops-practice
git push -u origin HEAD:refs/heads/gitops-practice

lab_dir=$(mktemp -d)
export KUBECONFIG="$lab_dir/kubeconfig"
export KIND_EXPERIMENTAL_PROVIDER=docker
kind create cluster --name rollback-gitops --kubeconfig "$KUBECONFIG" --wait 120s

docker build --build-arg APP_VERSION=v1 -t deploy-rollback-lab:v1 .
docker build --build-arg APP_VERSION=bad --build-arg APP_READY=0 -t deploy-rollback-lab:bad .
kind load docker-image deploy-rollback-lab:v1 deploy-rollback-lab:bad --name rollback-gitops

kubectl config current-context # expected: kind-rollback-gitops
kubectl create namespace argocd
kubectl create namespace rollback-gitops
kubectl apply -n argocd --server-side \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/v3.4.16/manifests/install.yaml
kubectl -n argocd rollout status deployment/argocd-repo-server --timeout=180s
kubectl -n argocd rollout status statefulset/argocd-application-controller --timeout=180s
```

## 2. Sync v1 and prove the app is healthy

```bash
kubectl apply -f - <<'YAML'
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: rollback-gitops
  namespace: argocd
spec:
  project: default
  source:
    repoURL: https://github.com/andrey-postolovsky/deploy-rollback-lab.git
    targetRevision: gitops-practice
    path: kubernetes/chart
  destination:
    server: https://kubernetes.default.svc
    namespace: rollback-gitops
  syncPolicy:
    automated: {}
YAML

kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.sync.status}'=Synced --timeout=300s
kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.health.status}'=Healthy --timeout=180s
```

With local port 8080 free, start `kubectl -n rollback-gitops port-forward deployment/rollback-gitops 8080:8080` in another terminal using the **same lab kubeconfig**. Run `bash scripts/smoke.sh v1` from the repository root, then stop the port-forward.

## 3. Break it, observe it, and revert it

On `gitops-practice`, change only `image.tag` from `v1` to `bad` in `kubernetes/chart/values.yaml`. Then run:

```bash
git add kubernetes/chart/values.yaml
git commit -m "Deploy the unready lab image"
bad_commit=$(git rev-parse HEAD)
git push
kubectl -n argocd annotate application rollback-gitops argocd.argoproj.io/refresh=normal --overwrite
kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.sync.revision}'="$bad_commit" --timeout=300s
kubectl -n argocd get application rollback-gitops \
  -o 'custom-columns=REVISION:.status.sync.revision,SYNC:.status.sync.status,HEALTH:.status.health.status'
kubectl -n rollback-gitops get pods
kubectl -n rollback-gitops get events --field-selector reason=Unhealthy
```

Give the new pod time to start and rerun the last two commands until you see the HTTP 503 readiness event. Record Argo CD's sync and health separately. Kubernetes may keep the old v1 pod ready while the bad pod fails, so a response from v1 alone doesn't prove recovery.

```bash
git revert --no-edit "$bad_commit"
revert_commit=$(git rev-parse HEAD)
git push
kubectl -n argocd annotate application rollback-gitops argocd.argoproj.io/refresh=normal --overwrite
kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.sync.revision}'="$revert_commit" --timeout=300s
kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.sync.status}'=Synced --timeout=300s
kubectl -n argocd wait application/rollback-gitops \
  --for=jsonpath='{.status.health.status}'=Healthy --timeout=180s
kubectl -n rollback-gitops rollout status deployment/rollback-gitops --timeout=90s
test "$(kubectl -n rollback-gitops get deployment rollback-gitops \
  -o 'jsonpath={.spec.template.spec.containers[0].image}')" = deploy-rollback-lab:v1
```

Open a fresh port-forward and rerun `bash scripts/smoke.sh v1`. The revert SHA, healthy deployment, desired image and smoke result together prove recovery. Stop the port-forward and run `kind delete cluster --name rollback-gitops` to remove the lab.

## Troubleshoot a failed drill

Check the commit Argo CD sees, then the Kubernetes rollout, then the smoke test. These are three separate checks. Run the commands from section 3 only against the lab kubeconfig (`kind-rollback-gitops` for the manual drill).

| What you see | Check next |
| --- | --- |
| The revision is not the expected Git SHA. | Check that the revert was pushed to the branch in `spec.source.targetRevision`. Compare the branch tip with `.status.sync.revision`. In CI the source is the runner-local Git fixture, not GitHub. |
| The expected SHA is `Synced`, but the app is not `Healthy`. | Inspect the new pod and its events in `rollback-gitops`. A readiness HTTP 503 from the `bad` image is expected before the revert, not after it. |
| The app returns `v1`, but the bad rollout is still present. | The old pod may still be serving. Do not count this as recovery until the revert SHA is synced, the Deployment rollout has completed with the desired `v1` image, and a fresh smoke test passes. |
| The Deployment is healthy, but port-forward fails with “address already in use.” | Stop the old lab port-forward and check that the new one owns local port 8080 before rerunning smoke. A stale forward is a test problem, not an Argo CD health signal. |

Compare with the [passing Argo CD CI job](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/48958803616/job/150582958053). Its two decisive log lines are the bad SHA synced with a 503 from the bad pod, and the revert SHA synced and healthy with a fresh `v1` smoke result.

**Interview question:** In the Helm drill and the GitOps drill, what detects the failure, and what actually triggers recovery?

[Argo CD: Helm rendering](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/) · [Automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)
