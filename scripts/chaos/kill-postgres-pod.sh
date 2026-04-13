#!/usr/bin/env bash
# Deletes the Postgres StatefulSet pod so Kubernetes recreates it (PVC reattaches).
# Requires: kubectl, namespace default storage-sre
set -euo pipefail
NS="${1:-storage-sre}"
POD="$(kubectl get pods -n "$NS" -l app.kubernetes.io/component=postgres -o jsonpath='{.items[0].metadata.name}')"
if [[ -z "${POD}" ]]; then
  echo "No postgres pod in namespace ${NS}" >&2
  exit 1
fi
echo "Deleting pod ${POD} (StatefulSet will recreate)"
kubectl delete pod "$POD" -n "$NS"
