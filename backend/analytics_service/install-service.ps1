<#
  Keeps the module running on Windows: registers a Scheduled Task that starts it when the computer starts, and
  restarts it if it stops. Run in an elevated PowerShell (Run as administrator), from any folder:

      powershell -ExecutionPolicy Bypass -File "install-service.ps1"                 # runs as SYSTEM (servers)
      powershell -ExecutionPolicy Bypass -File "install-service.ps1" -CurrentUser    # runs as you, at your sign-in

  Remove it again with uninstall-service.ps1. MD_SETTINGS: give -Settings "C:\path\settings.toml" for a second instance.
#>
param(
    [switch]$CurrentUser,
    [string]$Settings = ""
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location -LiteralPath $root

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { throw "uv was not found. Install it first: winget install astral-sh.uv" }

# the settings file decides the instance name (task name) and the database driver to install
$file = if ($Settings) { $Settings } else { Join-Path $root "config\settings.toml" }
if (-not (Test-Path -LiteralPath $file)) { throw "Settings file not found: $file. Copy config\settings.example.toml first." }
$text = Get-Content -LiteralPath $file -Raw
$instance = if ($text -match '(?m)^\s*instance\s*=\s*"([^"]+)"') { $Matches[1] } else { "default" }
$url = if ($env:MD_DATABASE_URL) { $env:MD_DATABASE_URL } elseif ($text -match '(?m)^\s*url\s*=\s*"([^"]*)"') { $Matches[1] } else { "" }
$extra = ""
if ($url -like "mssql*") { $extra = "--extra mssql" }
elseif ($url -like "mysql*") { $extra = "--extra mysql" }
elseif ($url -like "postgres*") { $extra = "--extra postgres" }

Write-Host "Installing packages..."
& $uv sync --no-dev $extra.Split(" ", [StringSplitOptions]::RemoveEmptyEntries)
if ($LASTEXITCODE -ne 0) { throw "uv sync failed." }

$name = "MigrationDashboard-" + ($instance -replace '[^A-Za-z0-9_-]', '-')
$envPart = if ($Settings) { "set MD_SETTINGS=$Settings&& " } else { "" }
# cmd /c so MD_SETTINGS can be set for this instance only; output goes to data\service.log
$command = "/c ${envPart}cd /d `"$root`" && `"$uv`" run --no-dev $extra python -m app >> `"$root\data\service.log`" 2>&1"
New-Item -ItemType Directory -Force -Path (Join-Path $root "data") | Out-Null

$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $command -WorkingDirectory $root
$settingsSet = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
if ($CurrentUser) {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
} else {
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Limited
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settingsSet `
    -Description "Migration and dashboard module ($instance), folder $root" -Force | Out-Null
Start-ScheduledTask -TaskName $name
Write-Host "Installed and started task '$name'. Log: $root\data\service.log"
Write-Host "Check: open http://127.0.0.1:<port><base_path>/health in a browser on this computer."
