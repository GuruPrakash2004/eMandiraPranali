# Starts the module (Windows). Run from any folder: powershell -ExecutionPolicy Bypass -File "start.ps1"
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$extra = @()
if (Test-Path "config\settings.toml") {
    $url = (Select-String -Path "config\settings.toml" -Pattern '^\s*url\s*=\s*"([^"]*)"' | Select-Object -First 1).Matches.Groups[1].Value
    if ($env:MD_DATABASE_URL) { $url = $env:MD_DATABASE_URL }
    if ($url -like "mssql*") { $extra = @("--extra", "mssql") }
    elseif ($url -like "mysql*") { $extra = @("--extra", "mysql") }
    elseif ($url -like "postgres*") { $extra = @("--extra", "postgres") }
}
uv sync --no-dev @extra
uv run --no-dev @extra python -m app
