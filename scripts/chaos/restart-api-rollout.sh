#!/usr/bin/env bash
# Triggers a rolling restart of the API Deployment (simulates deploy / config reload).
set -euo pipefail
NS="${1:-storage-sre}"
NAME="${2:-}"
if [[ -z "$NAME" ]]; then
  NAME="$(kubectl get deploy -n "$NS" -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}')"
fi
if [[ -z "$NAME" ]]; then
  echo "No API deployment in ${NS}" >&2
  exit 1
fi
echo "Rolling restart: deployment/${NAME}"
kubectl rollout restart "deployment/${NAME}" -n "$NS"
kubectl rollout status "deployment/${NAME}" -n "$NS" --timeout=120s
