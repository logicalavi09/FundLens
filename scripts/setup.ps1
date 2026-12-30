# FundLens local development bootstrap (Windows PowerShell).
# Usage: .\scripts\setup.ps1 [-SkipData]
param([switch]$SkipData)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) {
  Write-Host "==> Creating virtualenv .venv"
  python -m venv .venv
}
Write-Host "==> Installing backend dependencies"
.\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
.\.venv\Scripts\pip.exe install -r backend\requirements.txt -r backend\requirements-dev.txt

Write-Host "==> Installing frontend dependencies"
Push-Location frontend; npm install; Pop-Location

if (-not (Test-Path "backend\.env")) {
  Copy-Item "backend\.env.example" "backend\.env"
  Write-Host "==> Created backend.env from template. Fill DATABASE_URL, ADMIN_API_KEY and AI keys."
}
if (-not (Test-Path "frontend\.env")) {
  Copy-Item "frontend\.env.example" "frontend\.env"
  Write-Host "==> Created frontend.env from template."
}

Write-Host "==> Applying Alembic migrations (requires a reachable DATABASE_URL in backend\.env)"
Push-Location backend
& "$Root\.venv\Scripts\python.exe" -m alembic upgrade head
if (-not $SkipData) {
  Write-Host "==> Ingesting AMFI fund master + watchlist NAV history"
  & "$Root\.venv\Scripts\python.exe" -m app.data_pipeline.import_nav --mode all
}
Pop-Location

Write-Host @"

Setup complete.

Run the app (two terminals):
  1) backend:  cd backend; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
  2) frontend: cd frontend; npm run dev

Seed AI knowledge documents:
  Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/rag/documents/seed -Headers @{ "X-Admin-Key" = "<ADMIN_API_KEY>" }

Verify:
  .\.venv\Scripts\python.exe scripts\health_check.py --api http://127.0.0.1:8000
  cd backend; ..\.venv\Scripts\python.exe -m pytest
  cd frontend; npm test; npm run build
"@
