# Run .\setup.ps1 -Test to include desktop tests or -Core to skip the camera.
param([switch]$Test, [switch]$Core)
$ErrorActionPreference = "Stop"
$Options = @()
if ($Test) { $Options += "--test" }
if ($Core) { $Options += "--core" }
$Installer = Join-Path $PSScriptRoot "scripts\setup_desktop.py"
if ($env:PYTHON) {
    & $env:PYTHON $Installer @Options
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.11 $Installer @Options
} else {
    & python $Installer @Options
}
exit $LASTEXITCODE
