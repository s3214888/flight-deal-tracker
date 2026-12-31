param(
    [string]$TaskName = "FlightDealTracker_DailyCrawl",
    [string]$RunTime = "00:00"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = (Get-Command python).Source
$ScriptPath = Join-Path $ProjectRoot "run_daily.py"

Write-Host "Registering Windows Scheduled Task: $TaskName"
Write-Host "  Time:   Daily at $RunTime"
Write-Host "  Python: $PythonExe"
Write-Host "  Script: $ScriptPath"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$ScriptPath`"" -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunTime
# Run ONLY when user is logged on (required for Windows UI Automation on active desktop)
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Principal $Principal `
    -Settings $Settings `
    -Description "每日定時讀取 LINE 社群清艙機票、寫入 SQLite 並同步更新 GitHub Pages 報表" | Out-Null

Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName, State
(Get-ScheduledTaskInfo -TaskName $TaskName) | Select-Object NextRunTime, LastRunTime, LastTaskResult
