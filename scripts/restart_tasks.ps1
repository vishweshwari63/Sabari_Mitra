$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "stop_tasks.ps1")
Start-Sleep -Seconds 3
foreach ($name in @("SABARI_MITRA_Backend", "SABARI_MITRA_MonitorWorker")) {
    Start-ScheduledTask -TaskName $name
    Write-Host "Started scheduled task: $name"
}
