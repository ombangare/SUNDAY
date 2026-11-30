$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
Push-Location backend
try { & .\.venv\Scripts\python.exe -m pytest -q; if ($LASTEXITCODE) { throw 'Python tests failed' } } finally { Pop-Location }
npm run build
if ($LASTEXITCODE) { throw 'Build failed' }
npm test
if ($LASTEXITCODE) { throw 'Frontend tests failed' }
npm run test:e2e
if ($LASTEXITCODE) { throw 'Frontend E2E failed' }
