param(
    [Parameter(Mandatory = $true)] [string] $KeyVaultName,
    [Parameter(Mandatory = $true)] [string] $PostgresFqdn,
    [Parameter(Mandatory = $true)] [string] $PostgresAdminUser
)
$ErrorActionPreference = 'Stop'
$env:PGPASSWORD = az keyvault secret show --vault-name $KeyVaultName --name postgres-admin-password --query value -o tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($env:PGPASSWORD)) { throw 'Could not retrieve the PostgreSQL administrator password from Key Vault.' }
try {
    psql "host=$PostgresFqdn port=5432 dbname=postgres user=$PostgresAdminUser sslmode=require" `
        --set ON_ERROR_STOP=on --file scripts/bootstrap-postgres-role.sql
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL least-privilege role bootstrap failed.' }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
