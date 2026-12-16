#!/usr/bin/env bash
set -euo pipefail
: "${KEY_VAULT_NAME:?Set KEY_VAULT_NAME}"
: "${POSTGRES_FQDN:?Set POSTGRES_FQDN}"
: "${POSTGRES_ADMIN_USER:?Set POSTGRES_ADMIN_USER from Terraform naming/output}"

# Run on a private-network-connected admin host. The admin password stays in
# process environment; psql asks silently for the app password.
export PGPASSWORD="$(az keyvault secret show --vault-name "$KEY_VAULT_NAME" --name postgres-admin-password --query value -o tsv)"
psql "host=$POSTGRES_FQDN port=5432 dbname=postgres user=$POSTGRES_ADMIN_USER sslmode=require" \
  --set ON_ERROR_STOP=on --file scripts/bootstrap-postgres-role.sql
unset PGPASSWORD
