$ErrorActionPreference = "SilentlyContinue"
foreach ($name in @("SABARI_MITRA_Backend", "SABARI_MITRA_MonitorWorker")) {
    $task = Get-ScheduledTask -TaskName $name
    if ($null -eq $task) {
        Write-Host "$name : NOT REGISTERED"
    } else {
        $info = Get-ScheduledTaskInfo -TaskName $name
        Write-Host "$name : State=$($task.State) LastRun=$($info.LastRunTime) LastResult=$($info.LastTaskResult)"
    }
}

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 5
    Write-Host "API Health:" ($health | ConvertTo-Json -Compress)
} catch {
    Write-Host "API Health: UNREACHABLE ($($_.Exception.Message))"
}
