# Convenience launcher for the isolated cluster created in this Codex workspace.
$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$workspace = Split-Path (Split-Path $project -Parent) -Parent
$cluster = Join-Path $workspace 'work\pg'
$control = 'C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe'
if (-not (Test-Path (Join-Path $cluster 'PG_VERSION'))) { throw 'Workspace database missing. Configure .env for your own PostgreSQL and use start.ps1.' }
& $control -D $cluster status
if ($LASTEXITCODE -ne 0) {
    & $control -D $cluster -l (Join-Path $workspace 'work\pg.log') -o '-p 55439 -h 127.0.0.1' start
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL could not start' }
}
& (Join-Path $PSScriptRoot 'start.ps1')
