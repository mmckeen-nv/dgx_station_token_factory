$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
foreach ($p in 'spool','data','data\grafana','data\logs','data\plugins','data\prometheus') {
    New-Item -Type Directory -Force (Join-Path $root $p) | Out-Null
}
icacls "$root\data" /grant '*S-1-5-19:(OI)(CI)M' | Out-Null
icacls "$root" /grant '*S-1-5-19:(OI)(CI)RX' | Out-Null
$acct = New-ScheduledTaskPrincipal -UserId 'NT AUTHORITY\LOCAL SERVICE' -LogonType ServiceAccount
$trigger = New-ScheduledTaskTrigger -AtStartup
$cfg = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([timespan]::Zero) -RestartInterval (New-TimeSpan -Minutes 1) -RestartCount 20 -StartWhenAvailable
function Install-CollectorTask($name,$exe,$params) {
    $action = New-ScheduledTaskAction -Execute $exe -Argument $params -WorkingDirectory $root
    Register-ScheduledTask -TaskName "TokenFactory-Telemetry-$name" -Action $action -Principal $acct -Trigger $trigger -Settings $cfg -Force | Out-Null
    Start-ScheduledTask -TaskName "TokenFactory-Telemetry-$name"
}
$grafana = (Get-Item "$root\grafana-*\bin\grafana.exe").FullName
$prom = (Get-Item "$root\prometheus-*\prometheus.exe").FullName
Install-CollectorTask 'Exporter' (Get-Command python.exe).Source ('"{0}\exporter.py"' -f $root)
Install-CollectorTask 'Prometheus' $prom ('--config.file="{0}\prometheus.yml" --storage.tsdb.path="{0}\data\prometheus" --storage.tsdb.retention.time=1h --storage.tsdb.min-block-duration=10m --storage.tsdb.max-block-duration=10m --storage.tsdb.retention.size=1GB --web.listen-address=__DGX_LOOPBACK__:39091' -f $root)
Install-CollectorTask 'Grafana' $grafana ('server --homepath="{0}" --config="{1}\grafana.ini"' -f (Split-Path (Split-Path $grafana)), $root)
