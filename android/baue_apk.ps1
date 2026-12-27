# Builds the Android app (MiZoku.apk) and puts it in dist/.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File android\baue_apk.ps1
#
# Requirements:
# - JDK 17 (found through JAVA_HOME or the PATH)
# - Android SDK with Platform 34 (found through android\local.properties
#   or ANDROID_HOME)
# - Python (the project's .venv, otherwise "python" from the PATH)
# Gradle does NOT have to be installed: the wrapper (gradlew) downloads the
# right version on the first run.

$ErrorActionPreference = "Stop"
$projekt = Split-Path $PSScriptRoot -Parent

# Always generate the current mobile version before building the APK, so that
# the app never contains an outdated MiZoku.html
$python = "$projekt\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python "$projekt\mobile\baue_index.py"
if ($LASTEXITCODE -ne 0) { throw "mobile\baue_index.py fehlgeschlagen." }

& "$PSScriptRoot\gradlew.bat" -p $PSScriptRoot assembleRelease --no-daemon
if ($LASTEXITCODE -ne 0) { throw "Gradle-Build fehlgeschlagen." }

New-Item -ItemType Directory -Force "$projekt\dist" | Out-Null
Copy-Item "$PSScriptRoot\app\build\outputs\apk\release\app-release.apk" "$projekt\dist\MiZoku.apk" -Force
Write-Host "Fertig: $projekt\dist\MiZoku.apk"
