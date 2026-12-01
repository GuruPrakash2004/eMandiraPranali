<#
  Stops and removes the Scheduled Task made by install-service.ps1. Run in an elevated PowerShell:
      powershell -ExecutionPolicy Bypass -File "uninstall-service.ps1" [-Settings "C:\path\settings.toml"]
  Nothing else is removed: config, secrets and data stay.
#>
param([string]$Settings = "")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$file = if ($Settings) { $Settings } else { Join-Path $root "config\settings.toml" }
$text = if (Test-Path -LiteralPath $file) { Get-Content -LiteralPath $file -Raw } else { "" }
$instance = if ($text -match '(?m)^\s*instance\s*=\s*"([^"]+)"') { $Matches[1] } else { "default" }
$name = "MigrationDashboard-" + ($instance -replace '[^A-Za-z0-9_-]', '-')
if (-not (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)) { Write-Host "No task named '$name'."; exit 0 }
Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $name -Confirm:$false
Write-Host "Removed task '$name'."
