$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
& "$root\.venv\Scripts\python.exe" "$root\scripts\client_job.py" experiments
if ($LASTEXITCODE) { throw 'Experiment failed; completed answers remain checkpointed' }
& "$root\.venv\Scripts\python.exe" "$root\scripts\summarize_results.py"
if ($LASTEXITCODE) { throw 'Result analysis failed' }
