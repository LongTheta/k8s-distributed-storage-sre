param(
    [string]$Namespace = "storage-sre",
    [string]$Name = ""
)
if (-not $Name) {
    $Name = kubectl get deploy -n $Namespace -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}'
}
if (-not $Name) {
    Write-Error "No API deployment in $Namespace"
    exit 1
}
Write-Host "Rolling restart: deployment/$Name"
kubectl rollout restart "deployment/$Name" -n $Namespace
kubectl rollout status "deployment/$Name" -n $Namespace --timeout=120s
