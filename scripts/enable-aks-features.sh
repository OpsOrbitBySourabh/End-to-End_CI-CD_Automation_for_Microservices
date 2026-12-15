#!/usr/bin/env bash
set -euo pipefail

: "${AKS_RESOURCE_GROUP:?Set AKS_RESOURCE_GROUP}"
: "${AKS_NAME:?Set AKS_NAME}"
: "${AZURE_MONITOR_WORKSPACE_ID:?Set AZURE_MONITOR_WORKSPACE_ID to the Terraform output}"

# Requires a current Azure CLI and network access to the private AKS API.
# Gateway API on AKS Standard is managed by AKS; do not install Gateway API CRDs yourself.
az aks update \
  --resource-group "$AKS_RESOURCE_GROUP" \
  --name "$AKS_NAME" \
  --enable-gateway-api \
  --enable-app-routing \
  --enable-app-routing-istio

az aks update \
  --resource-group "$AKS_RESOURCE_GROUP" \
  --name "$AKS_NAME" \
  --enable-azure-monitor-metrics \
  --azure-monitor-workspace-resource-id "$AZURE_MONITOR_WORKSPACE_ID"
