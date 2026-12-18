param(
    [Parameter(Mandatory = $true)] [string] $KeyVaultName,
    [Parameter(Mandatory = $true)] [string] $PostgresFqdn,
    [Parameter(Mandatory = $true)] [string] $PostgresAdminUser
)

$ErrorActionPreference = 'Stop'

if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
    throw 'psql is not installed or is not on PATH. Install PostgreSQL client tools on this VNet-connected host.'
}

$env:PGPASSWORD = az keyvault secret show --vault-name $KeyVaultName --name postgres-admin-password --query value -o tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($env:PGPASSWORD)) {
    throw 'Could not retrieve the PostgreSQL administrator password from Key Vault.'
}

$appPassword = az keyvault secret show --vault-name $KeyVaultName --name postgres-app-password --query value -o tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($appPassword)) {
    throw 'Could not retrieve the PostgreSQL application password from Key Vault.'
}

try {
    $psqlArgs = @(
        "--host=$PostgresFqdn"
        "--port=5432"
        "--dbname=postgres"
        "--username=$PostgresAdminUser"
        "--set=sslmode=require"
        "--set=ON_ERROR_STOP=on"
        "--set=app_password=$appPassword"
        "--file=scripts/bootstrap-postgres-role.sql"
    )

    & psql @psqlArgs
    if ($LASTEXITCODE -ne 0) {
        throw 'PostgreSQL least-privilege role bootstrap failed.'
    }
}
finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
