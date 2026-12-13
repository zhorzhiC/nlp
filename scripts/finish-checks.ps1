param([Parameter(Mandatory=$true)][string]$IndexJob)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
Write-Output 'Waiting for the final index; then switching to CPU query encoding.'
$previous = ''
while ($true) {
    $job = Invoke-RestMethod "http://127.0.0.1:38018/api/jobs/$IndexJob" -TimeoutSec 10
    $snapshot = $job.progress | ConvertTo-Json -Compress
    if ($snapshot -ne $previous) { Write-Output $snapshot; $previous = $snapshot }
    if ($job.status -eq 'failed') { throw $job.error }
    if ($job.status -eq 'completed') { break }
    Start-Sleep -Seconds 3
}
Start-Sleep -Seconds 8
& "$root\scripts\stop-server.ps1"
Start-Sleep -Seconds 2
& "$root\scripts\start-server.ps1" -Background
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    try { $null = Invoke-RestMethod 'http://127.0.0.1:38018/health' -TimeoutSec 2; $ready = $true; break } catch {}
}
if (-not $ready) { throw 'CPU server did not start' }
Write-Output 'Running real local-model end-to-end checks on dev questions.'
& "$root\.venv\Scripts\python.exe" "$root\scripts\e2e_check.py"
if ($LASTEXITCODE) { throw 'Real-model end-to-end check failed' }
Write-Output 'Starting reproducible experiments.'
& "$root\scripts\run-experiments.ps1"
if ($LASTEXITCODE) { throw 'Experiment command failed' }
Write-Output 'Experiments and analysis completed.'
