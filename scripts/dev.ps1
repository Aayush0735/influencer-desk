<# Start the database, API (http://127.0.0.1:8000) and dashboard (http://localhost:5173) in this window. Ctrl+C stops both apps. #>
$root = Split-Path -Parent $PSScriptRoot
if (Test-Path (Join-Path $root ".pgdata\PG_VERSION")) { & (Join-Path $PSScriptRoot "db.ps1") start }
$api = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$root\backend" -FilePath "$root\backend\.venv\Scripts\python.exe" -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000"
try { Set-Location "$root\frontend"; npm run dev } finally { Stop-Process -Id $api.Id -ErrorAction SilentlyContinue; Set-Location $root }
