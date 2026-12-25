#!/usr/bin/env bash
# Helpers for the single-replica kind drill. No retries of smoke assertions.
select_ready_pod() {
  local release=$1 expected_image=$2
  kubectl get deployments,replicasets,pods -o json | jq -er \
    --arg name "$release" --arg image "$expected_image" '
    def owned_by($kind; $uid):
      any(.metadata.ownerReferences[]?; .controller == true and .kind == $kind and .uid == $uid);
    def has_image:
      any(.spec.containers[]?; .name == "app" and .image == $image);
    .items as $items
    | [$items[] | select(.kind == "Deployment" and .metadata.name == $name)] as $deployments
    | if ($deployments | length) != 1 then error("Expected one target Deployment") else $deployments[0] end
    | .metadata.uid as $deployment_uid
    | if (.spec.template | has_image) then . else error("Deployment image does not match expected image") end
    | [$items[] | select(.kind == "ReplicaSet" and owned_by("Deployment"; $deployment_uid)
        and (.metadata.deletionTimestamp == null) and ((.spec.replicas // 0) > 0) and (.spec.template | has_image))
        | .metadata.uid] as $active
    | [$items[] | select(.kind == "Pod" and .metadata.deletionTimestamp == null
        and .status.phase == "Running" and has_image
        and any(.status.conditions[]?; .type == "Ready" and .status == "True"))
        | . as $pod | select(any($active[]; . as $uid | $pod | owned_by("ReplicaSet"; $uid)))
        | .metadata.name] as $pods
    | if ($pods | length) == 1 then $pods[0] else error("Expected exactly one Ready pod for the active ReplicaSet and image, found " + ($pods | length | tostring)) end
    '
}

# A log line alone does not establish that the TCP listener is reachable.
# Retry only connection refusal during startup. An HTTP error is a failure.
wait_for_kind_forward() {
  local pid=$1 log=$2 code rc i
  for ((i=0; i<50; i++)); do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo 'Port-forward exited before HTTP verification' >&2
      return 1
    fi
    if grep -Fq 'Forwarding from 127.0.0.1:8080' "$log"; then
      if code=$(curl -sS --connect-timeout 1 --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/healthz); then
        if [[ $code != 200 ]]; then
          printf 'Port-forward startup: /healthz returned HTTP %s (expected 200)\n' "$code" >&2
          return 1
        fi
        if ! kill -0 "$pid" 2>/dev/null; then
          echo 'Port-forward exited during HTTP verification' >&2
          return 1
        fi
        return 0
      else
        rc=$?
        if (( rc != 7 )); then
          printf 'Port-forward startup: curl failed with exit %s\n' "$rc" >&2
          return 1
        fi
      fi
    fi
    sleep 0.2
  done
  echo 'Timed out waiting for the local port-forward to become reachable' >&2
  return 1
}
