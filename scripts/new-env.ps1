<# Create backend/.env with fresh secrets, and .env for docker compose. Existing files are kept. #>
param([int]$PgPort = 5544)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
function New-Secret([int]$bytes = 32) {
  $b = New-Object byte[] $bytes
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  return ([Convert]::ToBase64String($b)).Replace("+", "-").Replace("/", "_")
}
$envFile = Join-Path $root "backend\.env"
if (-not (Test-Path $envFile)) {
  $pgPass = (New-Secret 18).TrimEnd("=")
  $text = [IO.File]::ReadAllText((Join-Path $root "backend\.env.example"))
  $text = $text -replace "(?m)^DATABASE_URL=\S*", "DATABASE_URL=postgresql+psycopg://influencer:$pgPass@127.0.0.1:$PgPort/influencer"
  $text = $text -replace "(?m)^TEST_DATABASE_URL=\S*", "TEST_DATABASE_URL=postgresql+psycopg://influencer:$pgPass@127.0.0.1:$PgPort/influencer_test"
  $text = $text -replace "(?m)^SECRET_KEY=\S*", "SECRET_KEY=$(New-Secret 48)"
  $text = $text -replace "(?m)^PII_ENCRYPTION_KEY=\S*", "PII_ENCRYPTION_KEY=$(New-Secret 32)"
  $text = $text -replace "(?m)^SEED_PASSWORD=\S*", "SEED_PASSWORD=$(New-Secret 12)"
  [IO.File]::WriteAllText($envFile, $text)
  Write-Host "Created backend/.env with generated secrets"
}
$composeEnv = Join-Path $root ".env"
if (-not (Test-Path $composeEnv)) {
  [IO.File]::WriteAllText($composeEnv, "POSTGRES_PASSWORD=$((New-Secret 18).TrimEnd('='))`n")
  Write-Host "Created .env for docker compose"
}
