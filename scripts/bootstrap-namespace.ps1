param([string] $Namespace = 'shopping')

$ErrorActionPreference = 'Stop'
kubectl create namespace $Namespace --dry-run=client -o yaml | kubectl apply -f -
if ($LASTEXITCODE -ne 0) { throw 'Failed to create the namespace.' }

kubectl label namespace $Namespace `
    pod-security.kubernetes.io/enforce=restricted `
    pod-security.kubernetes.io/audit=restricted `
    pod-security.kubernetes.io/warn=restricted `
    --overwrite
if ($LASTEXITCODE -ne 0) { throw 'Failed to apply Pod Security Admission labels.' }
