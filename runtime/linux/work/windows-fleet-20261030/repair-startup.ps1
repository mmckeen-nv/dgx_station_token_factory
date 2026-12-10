$ErrorActionPreference='Stop'
$endpoint='http://__DGX_CORE_HOST__:41100'
# Only the dedicated Windows fleet's held PowerShell launchers exist in these fresh VMs.
$others=Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object {$_.ProcessId -ne $PID}
$others | ForEach-Object {Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}
foreach($name in @('bootstrap.ps1','heartbeat.ps1')){Invoke-WebRequest ($endpoint+'/'+$name) -UseBasicParsing -OutFile ('C:\Swarm\'+$name)}
$errors=$null;$tokens=$null
foreach($name in @('bootstrap.ps1','heartbeat.ps1')){[Management.Automation.Language.Parser]::ParseFile(('C:\Swarm\'+$name),[ref]$tokens,[ref]$errors)|Out-Null;if($errors){throw ($errors|Out-String)}}
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -Command "& ([scriptblock]::Create([IO.File]::ReadAllText(''C:\Swarm\bootstrap.ps1'')))"'
$principal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName SwarmWindowsWorker -Action $action -Principal $principal -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Settings $settings -Force|Out-Null
Start-ScheduledTask SwarmWindowsWorker
Write-Host 'Updated Windows launcher started; waiting for authenticated heartbeat.'
