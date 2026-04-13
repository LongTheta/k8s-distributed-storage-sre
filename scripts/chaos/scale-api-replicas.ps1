# Simulates total API outage (scale to 0) or recovery (scale back to N).
param(
    [string]$Namespace = "storage-sre",
    [int]$Replicas = 0
)
$Name = kubectl get deploy -n $Namespace -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}'
if (-not $Name) {
    Write-Error "No API deployment in $Namespace"
    exit 1
}
Write-Host "Scaling deployment/$Name to $Replicas replicas"
kubectl scale deployment/$Name -n $Namespace --replicas=$Replicas
