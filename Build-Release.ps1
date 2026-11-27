param([Parameter(Mandatory=$true)][string]$AutomationDirectory)
$ErrorActionPreference = 'Stop'
$source = $PSScriptRoot
$dest = (Resolve-Path -LiteralPath $AutomationDirectory).Path
$build = Join-Path $env:TEMP ('ESO-release-' + [guid]::NewGuid().ToString('N'))
if (!(Test-Path -LiteralPath "$dest\tools\ESO_Launcher.exe" -PathType Leaf)) { throw 'Missing unchanged launcher.' }
foreach ($item in @(@{Name='ESO_Setup'; Script='ESO_Setup.py'; Mode='--windowed'}, @{Name='ESO_Organizer'; Script='tools\eso_organizer.py'; Mode='--console'})) {
    python -m PyInstaller --onefile $item.Mode --name $item.Name --distpath "$build\dist" --workpath "$build\work\$($item.Name)" --specpath "$build\spec" --noconfirm (Join-Path $source $item.Script)
    if ($LASTEXITCODE -ne 0) { throw "Build failed: $($item.Name)" }
}
Copy-Item -LiteralPath "$build\dist\ESO_Setup.exe" -Destination "$dest\ESO_Setup.exe" -Force
Copy-Item -LiteralPath "$build\dist\ESO_Organizer.exe" -Destination "$dest\tools\ESO_Organizer.exe" -Force
Copy-Item -LiteralPath "$source\eso_resources\eso_separator_template.txt" -Destination "$dest\eso_resources\eso_separator_template.txt" -Force
@('ESO_Setup.exe','tools\ESO_Organizer.exe','tools\ESO_Launcher.exe','eso_resources\eso_separator_template.txt') | ForEach-Object { "$( (Get-FileHash -LiteralPath (Join-Path $dest $_) -Algorithm SHA256).Hash )  $_" } | Set-Content -LiteralPath "$dest\SHA256SUMS.txt" -Encoding ascii
Write-Host "Build complete. Test both rebuilt executables before distribution. Temporary build files: $build"
