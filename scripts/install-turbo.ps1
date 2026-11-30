$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = '.\backend\.venv\Scripts\python.exe'
& $python -m pip install 'nvidia-cublas-cu12>=12,<13' 'nvidia-cudnn-cu12>=9,<10'
if ($LASTEXITCODE) { throw 'GPU library installation failed.' }
$env:HF_HUB_DISABLE_XET = '1'
$env:HF_HOME = Join-Path (Get-Location) 'backend/models/.hf-cache'
& $python -c "from huggingface_hub import snapshot_download; snapshot_download('mobiuslabsgmbh/faster-whisper-large-v3-turbo',revision='0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf',local_dir='backend/models/large-v3-turbo',allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.*','preprocessor_config.json'])"
if ($LASTEXITCODE) { throw 'Turbo model download failed.' }
Write-Host 'Local Turbo installed. Restart SUNDAY.'
