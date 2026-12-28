<# Start, stop or check the project's private PostgreSQL cluster (.pgdata). #>
param([ValidateSet("start", "stop", "status")][string]$Action = "start", [string]$PgBin = "")
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root ".pgdata"
if (-not $PgBin) {
  $PgBin = (Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_ctl.exe" | Sort-Object FullName -Descending | Select-Object -First 1).DirectoryName
}
$ctl = "$PgBin\pg_ctl.exe"
& $ctl -D $data status | Out-Null
$running = $LASTEXITCODE -eq 0
switch ($Action) {
  "status" { if ($running) { "running" } else { "stopped" } }
  "stop"   { if ($running) { & $ctl -D $data stop -m fast | Out-Null }; "stopped" }
  "start"  {
    if (-not $running) {
      New-Item -ItemType Directory -Force (Join-Path $root ".logs") | Out-Null
      # WaitForExit, not -Wait: -Wait would also wait for the database server that pg_ctl leaves running.
      $p = Start-Process -PassThru -FilePath $ctl -ArgumentList "-D `"$data`" -l `"$root\.logs\postgres.log`" -w start" -WindowStyle Hidden
      $p.WaitForExit()
    }
    "database running"
  }
}
$global:LASTEXITCODE = 0
