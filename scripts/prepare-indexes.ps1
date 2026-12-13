$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
foreach ($size in @(512, 256, 1024)) {
    & "$root\.venv\Scripts\python.exe" "$root\scripts\client_job.py" index --size $size
    if ($LASTEXITCODE) { throw "Index $size failed; saved batches can be resumed" }
}
