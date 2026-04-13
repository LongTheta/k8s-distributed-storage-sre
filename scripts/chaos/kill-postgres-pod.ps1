# Deletes the Postgres StatefulSet pod so Kubernetes recreates it (PVC reattaches).
param(
    [string]$Namespace = "storage-sre"
)
$pods = kubectl get pods -n $Namespace -l app.kubernetes.io/component=postgres -o jsonpath='{.items[0].metadata.name}'
if (-not $pods) {
    Write-Error "No postgres pod found in $Namespace"
    exit 1
}
Write-Host "Deleting pod $pods (StatefulSet will recreate)"
kubectl delete pod $pods -n $Namespace
