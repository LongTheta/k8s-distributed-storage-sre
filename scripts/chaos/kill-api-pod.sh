#!/usr/bin/env bash
# Simulates API pod failure (Kubernetes replaces the pod).
set -euo pipefail
NS="${1:-storage-sre}"
POD="$(kubectl get pods -n "$NS" -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}')"
if [[ -z "${POD}" ]]; then
  echo "No api pod in namespace ${NS}" >&2
  exit 1
fi
echo "Deleting pod ${POD}"
kubectl delete pod "$POD" -n "$NS"
