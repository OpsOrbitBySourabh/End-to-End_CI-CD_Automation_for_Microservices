#!/usr/bin/env bash
set -euo pipefail

# Run from an approved administrator workstation with private AKS API connectivity.
NAMESPACE="${1:-shopping}"

kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace "$NAMESPACE" \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/audit=restricted \
  pod-security.kubernetes.io/warn=restricted \
  --overwrite
