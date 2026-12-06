# Kubernetes chart

This chart packages the same HTTP service as the Compose lab. It uses `/readyz` as a readiness probe and expects the image to be loaded into the kind cluster before installation (`imagePullPolicy: Never`).

Validate the templates with Helm 3:

```bash
helm lint --strict kubernetes/chart
for tag in v1 bad v2; do
  helm template rollback-lab kubernetes/chart --set-string image.tag="$tag"
done
```

These checks render the manifests but do not deploy them. The end-to-end rollout and rollback drill is not yet verified on kind.
