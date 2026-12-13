param([switch]$Background, [switch]$GpuIndex)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
$env:BGE_INDEX_DEVICE = if ($GpuIndex) { 'cuda' } else { 'cpu' }
$env:TEMP = "$root\runtime\tmp"
$env:TMP = $env:TEMP
$arguments = @('-m', 'uvicorn', 'backend.app:app', '--host', '0.0.0.0', '--port', '38018', '--workers', '1')
if ($Background) {
    $process = Start-Process -FilePath "$root\.venv\Scripts\python.exe" -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$root\runtime\server.stdout.log" -RedirectStandardError "$root\runtime\server.stderr.log"
    $process.Id | Out-File -LiteralPath "$root\runtime\server.pid"
    Write-Output "Server PID $($process.Id)"
} else {
    Push-Location $root
    try { & "$root\.venv\Scripts\python.exe" @arguments } finally { Pop-Location }
}
