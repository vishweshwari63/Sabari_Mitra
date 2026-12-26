$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

$BackendTaskName = "SABARI_MITRA_Backend"
$WorkerTaskName = "SABARI_MITRA_MonitorWorker"

$BackendScript = Join-Path $ProjectRoot "scripts\run_backend.ps1"
$WorkerScript = Join-Path $ProjectRoot "scripts\run_worker.ps1"

$CommonSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 0) `
    -MultipleInstances IgnoreNew

$UserId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited

$BackendTrigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$BackendTrigger.Delay = "PT10S"
$BackendAction = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$BackendScript`"" `
    -WorkingDirectory $ProjectRoot

$WorkerTrigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$WorkerTrigger.Delay = "PT15S"
$WorkerAction = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$WorkerScript`"" `
    -WorkingDirectory $ProjectRoot

Register-ScheduledTask -TaskName $BackendTaskName -Action $BackendAction -Trigger $BackendTrigger -Settings $CommonSettings -Principal $Principal -Force | Out-Null
Register-ScheduledTask -TaskName $WorkerTaskName -Action $WorkerAction -Trigger $WorkerTrigger -Settings $CommonSettings -Principal $Principal -Force | Out-Null

Write-Host "Registered scheduled tasks: $BackendTaskName and $WorkerTaskName"
