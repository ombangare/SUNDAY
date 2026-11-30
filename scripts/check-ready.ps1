$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)
$failed = $false
function Check($label, $good, $detail) {
    if ($good) { Write-Host "[OK] $label" -ForegroundColor Green }
    else { Write-Host "[MISSING] $label - $detail" -ForegroundColor Yellow; $script:failed = $true }
}
$python = '.\backend\.venv\Scripts\python.exe'
Check 'Python environment' (Test-Path $python) 'Run scripts\setup.ps1'
Check 'Node.js' ([bool](Get-Command node -ErrorAction SilentlyContinue)) 'Install Node.js'
Check 'npm' ([bool](Get-Command npm -ErrorAction SilentlyContinue)) 'Install Node.js'
Check 'Frontend packages' (Test-Path '.\node_modules\electron\dist\electron.exe') 'Run scripts\setup.ps1'
Check 'Renderer build' (Test-Path '.\dist\index.html') 'Run npm run build'
Check 'Electron build' (Test-Path '.\dist-electron\main.cjs') 'Run npm run build'
Check 'Wake greeting' (Test-Path '.\backend\sunday_agent\assets\wake_ack.wav') 'Re-extract the source ZIP'
Check 'Ollama' ([bool](Get-Command ollama -ErrorAction SilentlyContinue)) 'Install Ollama for local screen intelligence'
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $models = & ollama list 2>$null
    if ($LASTEXITCODE) {
        Check 'Ollama connection' $false 'Start Ollama and check that this terminal can reach it'
    } else {
        Check 'Local vision model' ([bool]($models | Select-String 'qwen2.5vl:3b')) 'Run ollama pull qwen2.5vl:3b'
    }
}
if (Test-Path $python) {
    & $python -c "import sounddevice,numpy,webrtcvad,faster_whisper,kokoro,openpyxl; print('[OK] Python voice and report packages')"
    if ($LASTEXITCODE) { Check 'Python packages' $false 'Run scripts\setup.ps1' }
    & $python -c "import sys; sys.path.insert(0,'backend'); from sunday_agent.voice import Speech; s=Speech(); s.load_recognizer(); print('[OK] Speech: '+s.recognizer_label)"
    if ($LASTEXITCODE) { Check 'Offline recognition model' $false 'Run scripts\setup.ps1 with internet' }
    & $python -c "from kokoro import KPipeline; KPipeline(lang_code='a',device='cpu'); KPipeline(lang_code='h',device='cpu'); print('[OK] Kokoro English and Hindi voices')"
    if ($LASTEXITCODE) { Check 'Offline speech voices' $false 'Run scripts\setup.ps1 with internet' }
    & $python -c "import sounddevice as sd; print('[OK] Input:',sd.query_devices(kind='input')['name']); sd.check_input_settings(samplerate=16000,channels=1,dtype='int16')"
    if ($LASTEXITCODE) { Check 'Microphone access' $false 'Select and enable a Windows input device' }
}
if ($failed) { Write-Host 'SUNDAY needs the items above before launch.'; exit 1 }
Write-Host 'SUNDAY is ready to launch with scripts\start.ps1.' -ForegroundColor Green
exit 0
