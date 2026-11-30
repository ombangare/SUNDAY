param([switch]$SalesDemo, [switch]$EnableSignIn)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (!(Test-Path backend\.venv\Scripts\python.exe)) { throw 'Run scripts/setup.ps1 first.' }
$artifacts = @(Get-Item 'dist/index.html','dist-electron/main.cjs','dist-electron/preload.cjs' -ErrorAction SilentlyContinue)
$rebuild = $artifacts.Count -lt 3
if (!$rebuild) {
    $oldest = ($artifacts | Sort-Object LastWriteTimeUtc | Select-Object -First 1).LastWriteTimeUtc
    $sources = @(Get-ChildItem src,electron,public -Recurse -File)
    $sources += Get-Item index.html,package.json,vite.config.ts,tsconfig.json,scripts/build-electron.mjs
    $rebuild = [bool]($sources | Where-Object { $_.LastWriteTimeUtc -gt $oldest } | Select-Object -First 1)
}
if ($rebuild) { npm run build; if ($LASTEXITCODE) { throw 'Build failed' } }
if ($SalesDemo) {
    $demoRoot = Join-Path $env:LOCALAPPDATA ("SUNDAY-Sales-Demo\" + [guid]::NewGuid().ToString("N"))
    & .\backend\.venv\Scripts\python.exe .\demo\create_sales_demo.py $demoRoot
    if ($LASTEXITCODE) { throw 'Could not prepare the demo ledger.' }
    $env:SUNDAY_DATA_DIR = Join-Path $demoRoot 'ledger'
    $env:SUNDAY_LEGACY_LEDGER = Join-Path $demoRoot 'legacy.db'
    $env:SUNDAY_GROQ_ENABLED = '0'
    $env:SUNDAY_AUTO_MIC = '1'
    $env:SUNDAY_VOICE = '1'
    $env:SUNDAY_PYTHON = (Resolve-Path '.\backend\.venv\Scripts\python.exe').Path
    Write-Host "Demo workbook folder: $env:SUNDAY_DATA_DIR\output"
    & .\node_modules\.bin\electron.cmd "--user-data-dir=$demoRoot\pet" .
} else {
    if ($env:GROQ_API_KEY) { $env:SUNDAY_GROQ_ENABLED = "1" }
    if ($EnableSignIn) {
        & .\node_modules\.bin\electron.cmd . --enable-sign-in
    } else {
        npm start
    }
}
