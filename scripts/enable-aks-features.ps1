param(
    [Parameter(Mandatory = $true)] [string] $ResourceGroup,
    [Parameter(Mandatory = $true)] [string] $ClusterName,
    [Parameter(Mandatory = $true)] [string] $AzureMonitorWorkspaceId
)

$ErrorActionPreference = 'Stop'

# Run from a network that can resolve and reach the private AKS API.
az aks update --resource-group $ResourceGroup --name $ClusterName `
    --enable-gateway-api --enable-app-routing --enable-app-routing-istio
if ($LASTEXITCODE -ne 0) { throw 'Failed to enable the AKS-managed Gateway API implementation.' }

az aks update --resource-group $ResourceGroup --name $ClusterName `
    --enable-azure-monitor-metrics `
    --azure-monitor-workspace-resource-id $AzureMonitorWorkspaceId
if ($LASTEXITCODE -ne 0) { throw 'Failed to enable Azure Monitor managed Prometheus.' }
