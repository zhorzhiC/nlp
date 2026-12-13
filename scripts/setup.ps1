param([string]$Python = 'python', [switch]$GpuIndex)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Path "$root\runtime\tmp" -Force | Out-Null
$env:TEMP = "$root\runtime\tmp"
$env:TMP = $env:TEMP
$env:PYTHONUTF8 = '1'
if (-not (Test-Path "$root\.venv\Scripts\python.exe")) {
    & $Python -m venv "$root\.venv"
    if ($LASTEXITCODE) { throw 'Failed to create venv' }
}
$pythonExe = "$root\.venv\Scripts\python.exe"
& $pythonExe -m ensurepip --upgrade
$wheelIndex = if ($GpuIndex) { 'https://download.pytorch.org/whl/cu128' } else { 'https://download.pytorch.org/whl/cpu' }
$lock = if ($GpuIndex) { "$root\requirements-gpu.lock.txt" } else { "$root\requirements.lock.txt" }
if (Test-Path -LiteralPath $lock) {
    & $pythonExe -m pip install -r $lock --extra-index-url $wheelIndex
} else {
    $torchVersion = if ($GpuIndex) { 'torch==2.9.1+cu128' } else { 'torch==2.9.1+cpu' }
    & $pythonExe -m pip install -r "$root\requirements.txt" $torchVersion --extra-index-url $wheelIndex
}
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
& $pythonExe "$root\scripts\download_resources.py"
if ($LASTEXITCODE) { throw 'Resource download failed' }
& $pythonExe "$root\scripts\prepare_models.py"
if ($LASTEXITCODE) { throw 'Model preparation failed' }
& $pythonExe -m pip freeze | Out-File -LiteralPath $lock -Encoding utf8
Write-Output 'Setup complete. Run prepare-corpus.ps1, then start-server.ps1.'
