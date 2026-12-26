$ErrorActionPreference = "SilentlyContinue"
foreach ($name in @("SABARI_MITRA_MonitorWorker", "SABARI_MITRA_Backend")) {
    $task = Get-ScheduledTask -TaskName $name
    if ($null -ne $task) {
        Stop-ScheduledTask -TaskName $name
        Write-Host "Stopped scheduled task: $name"
    }
}
