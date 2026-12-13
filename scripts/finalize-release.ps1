param([string]$ExperimentJob, [switch]$ResultsReady)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
$pythonExe = "$root\.venv\Scripts\python.exe"
if (-not $ResultsReady) {
    if (-not $ExperimentJob) { throw 'Specify ExperimentJob or ResultsReady' }
    Write-Output 'Waiting for all 180 answers.'
    while ($true) {
        $job = Invoke-RestMethod "http://127.0.0.1:38018/api/jobs/$ExperimentJob" -TimeoutSec 10
        if ($job.status -eq 'failed') { throw $job.error }
        if ($job.status -eq 'completed') { break }
        Start-Sleep -Seconds 3
    }
}
& $pythonExe "$root\scripts\summarize_results.py"
if ($LASTEXITCODE) { throw 'Analysis generation failed' }
& $pythonExe "$root\scripts\e2e_check.py"
if ($LASTEXITCODE) { throw 'Final end-to-end check failed' }
& $pythonExe "$root\scripts\russian_check.py"
if ($LASTEXITCODE) { throw 'Russian answer check failed' }
& "$root\scripts\build-android.ps1"
$adb = 'C:\Users\georg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
$emulator = 'C:\Users\georg\AppData\Local\Android\Sdk\emulator\emulator.exe'
$process = Start-Process -FilePath $emulator -ArgumentList @('-avd','Medium_Phone','-port','5580','-no-window','-read-only','-no-snapshot','-no-boot-anim','-gpu','swiftshader','-memory','2048') -WindowStyle Hidden -PassThru -RedirectStandardOutput "$root\runtime\final-emulator.stdout.log" -RedirectStandardError "$root\runtime\final-emulator.stderr.log"
$process.Id | Out-File -LiteralPath "$root\runtime\final-emulator.pid"
$booted = $false
for ($i = 0; $i -lt 120; $i++) {
    $state = & $adb -s emulator-5580 shell getprop sys.boot_completed 2>$null
    if ($state -match '1') { $booted = $true; break }
    Start-Sleep -Seconds 1
}
if (-not $booted) { throw 'Final emulator failed to boot' }
& $adb -s emulator-5580 install -r "$root\artifacts\Scientific-RAG-debug.apk"
if ($LASTEXITCODE) { throw 'Final APK install failed' }
& $adb -s emulator-5580 shell am start -n com.nlp.scientificrag/.MainActivity
Start-Sleep -Seconds 5
& $pythonExe "$root\scripts\emulator_check.py" --serial emulator-5580 --results-only
if ($LASTEXITCODE) { throw 'Results UI check failed' }
& $pythonExe "$root\scripts\emulator_check.py" --serial emulator-5580 --real-answer
if ($LASTEXITCODE) { throw 'Real answer UI check failed' }
& $adb -s emulator-5580 logcat -d -s AndroidRuntime:E | Out-File -LiteralPath "$root\reports\android-crash-check.txt" -Encoding utf8
& $adb -s emulator-5580 emu kill
& $pythonExe "$root\scripts\package_release.py"
if ($LASTEXITCODE) { throw 'Release verification failed' }
Write-Output 'RELEASE COMPLETE'
