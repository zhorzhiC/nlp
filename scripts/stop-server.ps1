$root = Split-Path -Parent $PSScriptRoot
$pidFile = "$root\runtime\server.pid"
if (Test-Path -LiteralPath $pidFile) {
    $serverProcessId = [int](Get-Content -LiteralPath $pidFile)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$serverProcessId"
    if ($process -and $process.CommandLine -like "*$root*backend.app:app*") {
        & taskkill /PID $serverProcessId /T /F
    } elseif ($process) { throw 'PID belongs to another process; refusing to stop it' }
}
