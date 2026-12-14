<#
.SYNOPSIS
  Portable user-level setup script for win-ai-gateway on Windows.
.DESCRIPTION
  Creates a local .venv inside the repository, installs win-ai-gateway (optionally with OpenVINO),
  initializes config.json, and optionally registers a current-user logon Scheduled Task.
  No administrator privileges or system-wide changes are required.
.EXAMPLE
  pwsh -File .\scripts\Install-WinAiGateway.ps1 -Port 4000
.EXAMPLE
  pwsh -File .\scripts\Install-WinAiGateway.ps1 -WithOpenVINO -RegisterTask
#>
[CmdletBinding()]
param(
  [string]$HostAddr = "127.0.0.1",
  [int]$Port = 4000,
  [switch]$WithOpenVINO,
  [switch]$RegisterTask,
  [string]$TaskName = "WinAiGatewayUserService"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
$ConfigFile = Join-Path $RepoRoot "config.json"

Write-Host "[1/4] Preparing virtual environment at $VenvDir ..." -ForegroundColor Cyan
if (-not (Test-Path $VenvPy)) {
  python -m venv $VenvDir
}

Write-Host "[2/4] Installing win-ai-gateway ..." -ForegroundColor Cyan
$PkgSpec = if ($WithOpenVINO) { "$RepoRoot[openvino]" } else { "$RepoRoot" }
& $VenvPy -m pip install --upgrade pip | Out-Null
& $VenvPy -m pip install -e $PkgSpec

Write-Host "[3/4] Initializing starter config ..." -ForegroundColor Cyan
& $VenvPy -m win_ai_gateway.cli init --output $ConfigFile

if ($RegisterTask) {
  Write-Host "[4/4] Registering current-user Scheduled Task '$TaskName' ..." -ForegroundColor Cyan
  $Action = New-ScheduledTaskAction -Execute $VenvPy -Argument "-m win_ai_gateway.cli serve --host $HostAddr --port $Port --config `"$ConfigFile`"" -WorkingDirectory $RepoRoot
  $Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
  $Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
  Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
  Write-Host "Registered user logon task '$TaskName'. Start now with: Start-ScheduledTask -TaskName '$TaskName'" -ForegroundColor Green
} else {
  Write-Host "[4/4] Setup complete! Start the gateway with:" -ForegroundColor Green
  Write-Host "  `"$VenvPy`" -m win_ai_gateway.cli serve --host $HostAddr --port $Port --config `"$ConfigFile`"" -ForegroundColor Yellow
}
