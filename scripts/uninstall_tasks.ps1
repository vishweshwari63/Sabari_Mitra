$ErrorActionPreference = "SilentlyContinue"
& (Join-Path $PSScriptRoot "stop_tasks.ps1")
foreach ($name in @("SABARI_MITRA_MonitorWorker", "SABARI_MITRA_Backend")) {
    $task = Get-ScheduledTask -TaskName $name
    if ($null -ne $task) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
        Write-Host "Unregistered scheduled task: $name"
    }
}
