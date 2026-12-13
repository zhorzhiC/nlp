$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
foreach ($folder in @("runtime\tmp", "artifacts", "reports")) { New-Item -ItemType Directory -Path (Join-Path $root $folder) -Force | Out-Null }
if (-not $env:JAVA_HOME) { throw 'Set JAVA_HOME to your JDK 21 installation before building Android.' }
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
$env:TEMP = "$root\runtime\tmp"
$env:TMP = $env:TEMP
Push-Location "$root\android-app"
try {
    & .\gradlew.bat :app:testDebugUnitTest :app:assembleDebug --console=plain
    if ($LASTEXITCODE) { throw 'Android build failed' }
    Copy-Item -LiteralPath '.\app\build\outputs\apk\debug\app-debug.apk' -Destination "$root\artifacts\Scientific-RAG-debug.apk" -Force
    Copy-Item -LiteralPath '.\app\build\outputs\apk\debug\app-debug.apk' -Destination "$root\artifacts\NLP-debug.apk" -Force
    $testReport = [System.Xml.XmlDocument]::new()
    $suites = $testReport.CreateElement('testsuites')
    $null = $testReport.AppendChild($suites)
    Get-ChildItem -LiteralPath '.\app\build\test-results\testDebugUnitTest' -Filter 'TEST-*.xml' | ForEach-Object {
        $suite = [xml](Get-Content -LiteralPath $_.FullName -Raw)
        $null = $suites.AppendChild($testReport.ImportNode($suite.DocumentElement, $true))
    }
    $testReport.Save("$root\reports\android-tests.xml")
} finally { Pop-Location }
