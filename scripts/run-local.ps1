$ErrorActionPreference = 'Stop'
docker compose up --build
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose failed.' }
