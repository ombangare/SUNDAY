$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (!(Test-Path backend\.venv\Scripts\python.exe)) { py -3.11 -m venv backend\.venv; if ($LASTEXITCODE) { throw 'Install Python 3.11 first.' } }
$py = '.\backend\.venv\Scripts\python.exe'
& $py -m pip install -r backend\requirements.txt
if ($LASTEXITCODE) { throw 'Python dependency installation failed' }
npm install
if ($LASTEXITCODE) { throw 'npm install failed' }
npm run build
if ($LASTEXITCODE) { throw 'Frontend build failed' }
Write-Host 'Installing speech models for offline use; this step requires internet.'
& $py -c "from faster_whisper import WhisperModel; WhisperModel('base',device='cpu',compute_type='int8'); from kokoro import KPipeline; list(KPipeline(lang_code='a',device='cpu')('Hello.',voice='am_michael')); list(KPipeline(lang_code='h',device='cpu')('नमस्ते।',voice='hm_psi'))"
if ($LASTEXITCODE) { throw 'Speech model setup failed; see output above.' }
& .\scripts\install-turbo.ps1
if ($LASTEXITCODE) { throw 'Turbo setup failed.' }
Write-Host 'Setup complete. Run scripts/start.ps1.'
