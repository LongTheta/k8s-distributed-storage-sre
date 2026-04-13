# Requires kubectl context pointing at the lab cluster and namespace storage-sre.
# Simulates API pod failure; Kubernetes should reschedule the Deployment.

param(
    [string]$Namespace = "storage-sre",
    [string]$LabelSelector = "app.kubernetes.io/component=api"
)

$pods = kubectl get pods -n $Namespace -l $LabelSelector -o jsonpath='{.items[0].metadata.name}'
if (-not $pods) {
    Write-Error "No pod found for selector $LabelSelector in $Namespace"
    exit 1
}
Write-Host "Deleting pod $pods"
kubectl delete pod $pods -n $Namespace
