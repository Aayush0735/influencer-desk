<#
  One-time local setup on Windows, without Docker.
  - Creates a private PostgreSQL cluster in .pgdata on port 5544 (it never touches an existing PostgreSQL service)
  - Creates backend/.env with freshly generated secrets
  - Installs backend and frontend dependencies, runs migrations and seeds demo users
#>
param([string]$PgBin = "", [int]$PgPort = 5544)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root ".pgdata"
$logs = Join-Path $root ".logs"
New-Item -ItemType Directory -Force $logs | Out-Null

if (-not $PgBin) {
  $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\initdb.exe" -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1
  if (-not $found) { throw "PostgreSQL binaries not found. Install PostgreSQL 14+, pass -PgBin, or use docker compose." }
  $PgBin = $found.DirectoryName
}

& (Join-Path $PSScriptRoot "new-env.ps1") -PgPort $PgPort
$envFile = Join-Path $root "backend\.env"
$dbUrl = (Select-String -Path $envFile -Pattern "^DATABASE_URL=(.*)$").Matches[0].Groups[1].Value
if ($dbUrl -notmatch "influencer:([^@]+)@127\.0\.0\.1:(\d+)/") { Write-Host "DATABASE_URL points elsewhere; skipping the local cluster" }
else {
  $pass = $Matches[1]; $port = $Matches[2]
  if (-not (Test-Path (Join-Path $data "PG_VERSION"))) {
    $pw = Join-Path $logs "pw.tmp"
    [IO.File]::WriteAllText($pw, $pass)
    & "$PgBin\initdb.exe" -D $data -U influencer -A scram-sha-256 --pwfile=$pw -E UTF8 --locale=C | Out-Null
    Remove-Item $pw
    Add-Content (Join-Path $data "postgresql.conf") "`nport = $port`nlisten_addresses = '127.0.0.1'`n"
    Write-Host "Created PostgreSQL cluster in .pgdata"
  }
  & (Join-Path $PSScriptRoot "db.ps1") start -PgBin $PgBin
  $env:PGPASSWORD = $pass
  foreach ($name in "influencer", "influencer_test") {
    $exists = & "$PgBin\psql.exe" -h 127.0.0.1 -p $port -U influencer -d postgres -tAc "select 1 from pg_database where datname='$name'"
    if ($exists -ne "1") { & "$PgBin\createdb.exe" -h 127.0.0.1 -p $port -U influencer $name }
  }
  Remove-Item Env:PGPASSWORD
}

$py = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  if (Get-Command uv -ErrorAction SilentlyContinue) { uv venv --python 3.12 (Join-Path $root "backend\.venv") }
  else { py -3.12 -m venv (Join-Path $root "backend\.venv") }
}
if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install -q --python $py -r (Join-Path $root "backend\requirements-dev.txt") -c (Join-Path $root "backend\requirements.lock") }
else { & $py -m pip install -q -r (Join-Path $root "backend\requirements-dev.txt") -c (Join-Path $root "backend\requirements.lock") }
Push-Location (Join-Path $root "backend")
& $py -m alembic upgrade head
& $py -m app.seed
Pop-Location
if (Test-Path (Join-Path $root "frontend\package.json")) {
  Push-Location (Join-Path $root "frontend"); npm install --no-fund --no-audit; Pop-Location
}
Write-Host "Setup complete. Start everything with: .\scripts\dev.ps1"
