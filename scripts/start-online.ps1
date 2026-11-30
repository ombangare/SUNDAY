# The key is used only in this process and its child processes. Do not paste it into chat.
$secret = Read-Host 'Groq API key (free account)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try { $env:GROQ_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr); $env:SUNDAY_GROQ_ENABLED = '1'; & "$PSScriptRoot\start.ps1" }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr); Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue; Remove-Item Env:SUNDAY_GROQ_ENABLED -ErrorAction SilentlyContinue }
