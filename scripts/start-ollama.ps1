$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_MODELS = "$root\models\ollama"
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$env:OLLAMA_FLASH_ATTENTION = '1'
try { $null = Invoke-RestMethod 'http://127.0.0.1:11435/api/tags' -TimeoutSec 2 }
catch {
    $process = Start-Process -FilePath "$root\runtime\ollama\ollama.exe" -ArgumentList 'serve' -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$root\runtime\ollama.stdout.log" -RedirectStandardError "$root\runtime\ollama.stderr.log"
    $process.Id | Out-File -LiteralPath "$root\runtime\ollama.pid"
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 500
        try { $null = Invoke-RestMethod 'http://127.0.0.1:11435/api/tags' -TimeoutSec 1; $ready = $true; break } catch {}
    }
    if (-not $ready) { throw 'Ollama did not start; inspect runtime/ollama.stderr.log' }
}
$tags = Invoke-RestMethod 'http://127.0.0.1:11435/api/tags'
if (-not ($tags.models | Where-Object name -eq 'qwen2.5:3b-instruct-q4_K_M')) {
    & "$root\runtime\ollama\ollama.exe" pull qwen2.5:3b-instruct-q4_K_M
    if ($LASTEXITCODE) { throw 'Model download failed' }
}
$tags = Invoke-RestMethod 'http://127.0.0.1:11435/api/tags'
$tags | ConvertTo-Json -Depth 10 | Out-File -LiteralPath "$root\models.lock.json" -Encoding utf8
Write-Output 'Local Ollama ready at 127.0.0.1:11435'
