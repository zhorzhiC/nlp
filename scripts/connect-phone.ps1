param([string]$Serial)
$adb = 'C:\Users\georg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
$arguments = @()
if ($Serial) { $arguments += @('-s', $Serial) }
& $adb @arguments reverse tcp:38018 tcp:38018
if ($LASTEXITCODE) { throw 'ADB reverse failed; enable USB debugging and select the device' }
Write-Output 'Use http://127.0.0.1:38018 in the Android app.'
