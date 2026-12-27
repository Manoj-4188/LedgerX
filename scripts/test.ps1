param([Parameter(Mandatory=$true)][string]$TestDatabaseUrl)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($TestDatabaseUrl -notmatch '/[^/]*test[^/]*$') { throw 'Use a dedicated database whose name contains test.' }
$env:DATABASE_URL = $TestDatabaseUrl
$env:TEST_DATABASE_URL = $TestDatabaseUrl
& .\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
& .\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing
exit $LASTEXITCODE
