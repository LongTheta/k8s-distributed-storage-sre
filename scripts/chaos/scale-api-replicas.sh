#!/usr/bin/env bash
# Simulates total API outage (0 replicas) or recovery (e.g. 2).
set -euo pipefail
NS="${1:-storage-sre}"
REPLICAS="${2:-0}"
NAME="$(kubectl get deploy -n "$NS" -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}')"
if [[ -z "$NAME" ]]; then
  echo "No API deployment in ${NS}" >&2
  exit 1
fi
echo "Scaling deployment/${NAME} to ${REPLICAS} replicas"
kubectl scale "deployment/${NAME}" -n "$NS" --replicas="${REPLICAS}"
