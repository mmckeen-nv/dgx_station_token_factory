$ErrorActionPreference='Stop'
$c=Get-Content C:\Swarm\state\instance.json -Raw|ConvertFrom-Json
$headers=@{Authorization=('Bearer '+$c.token)}
$ctl=Invoke-RestMethod ($c.endpoint+'/api/control') -Headers $headers
$before=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
New-ItemProperty -Path HKLM:\SYSTEM\CurrentControlSet\Control\TimeZoneInformation -Name RealTimeIsUniversal -PropertyType DWord -Value 1 -Force|Out-Null
Set-Date -Date ([DateTimeOffset]::FromUnixTimeSeconds([long]$ctl.updated_at).LocalDateTime)|Out-Null
$body=@{id=$c.id;clock_corrected=$true;previous_skew_seconds=($before-[long]$ctl.updated_at);guest_unix=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds();real_time_is_universal=$true}
Invoke-RestMethod ($c.endpoint+'/api/base-status') -Method Post -ContentType application/json -Body ($body|ConvertTo-Json)|Out-Null
Write-Host 'Guest UTC clock corrected. Existing held worker can continue.'
Invoke-WebRequest ($c.endpoint+'/bootstrap.ps1') -UseBasicParsing -OutFile C:\Swarm\bootstrap.ps1
$action=New-ScheduledTaskAction -Execute 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -Argument '-NoProfile -Command "& ([scriptblock]::Create([IO.File]::ReadAllText(''C:\Swarm\bootstrap.ps1'')))"'
$principal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$boot=New-ScheduledTaskTrigger -AtStartup;$boot.Delay='PT2M'
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName SwarmWindowsWorker -Action $action -Principal $principal -Trigger @((New-ScheduledTaskTrigger -AtLogOn),$boot) -Settings $settings -Force|Out-Null
$m=New-Object Threading.Mutex($false,'Local\SwarmWindowsWorker');$acquired=$false
try{$acquired=$m.WaitOne(0)}catch [Threading.AbandonedMutexException]{$acquired=$true}
if($acquired){$m.ReleaseMutex();$m.Dispose();Start-ScheduledTask SwarmWindowsWorker;Write-Host 'Started saved worker without an overlapping controller.'}else{$m.Dispose();Write-Host 'Existing worker retained.'}
