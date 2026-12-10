param([string]$EntryFile = (Join-Path $PSScriptRoot 'guest_web_entry.py'))
$ErrorActionPreference='Stop'
$config=Get-Content 'C:\Swarm\state\instance.json' -Raw | ConvertFrom-Json
if ($config.id -notmatch '^windows-0[1-6]$') {throw 'Expected a Windows QEMU worker'}
$root="$env:LOCALAPPDATA\hermes"
$base='C:\Swarm\web-dashboard'
New-Item -ItemType Directory -Path $base -Force|Out-Null
$fastapi=Get-Item "$root\installs\*\environments\*\venv\Lib\site-packages\fastapi\__init__.py" -EA Stop|select -First 1
$site=$fastapi.Directory.Parent.FullName
$python=(Resolve-Path (Join-Path $site '..\..\Scripts\python.exe')).Path
$node=Get-ChildItem "$root\tools\node-*\node.exe" -EA Stop|select -First 1
if(!(Test-Path (Join-Path $site 'winpty'))){throw 'Installed Windows PTY missing'}
Copy-Item -LiteralPath $EntryFile -Destination "$base\guest_web_entry.py" -Force
$runner=@"
@echo off
set "HERMES_HOME=$root"
set "HERMES_SKIP_NODE_BOOTSTRAP=1"
set "PYTHONPATH=$root\hermes-agent"
set "HERMES_WEB_SITE=$site"
set "HERMES_WEB_DIST=$root\hermes-agent\hermes_cli\web_dist"
set "PATH=$($node.Directory.FullName);$root\bin;%PATH%"
cd /d "C:\Swarm\work\$($config.id)"
"$python" "$base\guest_web_entry.py" >> "$base\dashboard.log" 2>&1
"@
[IO.File]::WriteAllText("$base\launch.cmd",$runner,[Text.Encoding]::ASCII)
$taskName='SwarmHermesBrowserChat'
$pr=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$action=New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/d /c "'+$base+'\launch.cmd"') -WorkingDirectory $base
$settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
if(!(Get-ScheduledTask -TaskName $taskName -ea SilentlyContinue)){
 Register-ScheduledTask -TaskName $taskName -Action $action -Principal $pr -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $pr.UserId) -Settings $settings|Out-Null
}
$existing=Get-NetTCPConnection -State Listen -LocalPort 9119 -EA SilentlyContinue
if ($existing) {
    $owner=Get-CimInstance Win32_Process -Filter ("ProcessId="+$existing.OwningProcess)
    if ($existing.LocalAddress -ne '__DGX_LOOPBACK__' -or $owner.CommandLine -notmatch 'guest_web_entry') {throw 'Dashboard port is already in use'}
} else {
    $parent=Start-Process -WindowStyle Hidden -FilePath "$env:WINDIR\System32\cmd.exe" -WorkingDirectory $base -ArgumentList ('/d /c "'+$base+'\launch.cmd"') -PassThru
}
$ip=(Get-NetIPAddress -AddressFamily IPv4|? IPAddress -like '10.0.2.*'|select -First 1).IPAddress
if(!$ip){throw 'No private QEMU network'}
# Forward only the private QEMU gateway connection, keeping Hermes bound to guest loopback.
if(!(Get-NetFirewallRule -Name SwarmHermesPrivateWebUI -EA SilentlyContinue)){
 New-NetFirewallRule -Name SwarmHermesPrivateWebUI -DisplayName 'Hermes browser from QEMU gateway' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $ip -LocalPort 19119 -RemoteAddress __DGX_QEMU_GATEWAY__|Out-Null
}
& netsh interface portproxy set v4tov4 listenaddress=$ip listenport=19119 connectaddress=__DGX_LOOPBACK__ connectport=9119 |Out-Null
if(!(Get-NetTCPConnection -State Listen -LocalPort 19119 -EA SilentlyContinue)){
 & netsh interface portproxy add v4tov4 listenaddress=$ip listenport=19119 connectaddress=__DGX_LOOPBACK__ connectport=9119 |Out-Null
}
$ok=$false
for($i=0;$i -lt 16;$i++){
 if(Get-NetTCPConnection -State Listen -LocalPort 9119 -ea SilentlyContinue){$ok=$true;break};if($parent.HasExited){break};Start-Sleep 1
}
if(!$ok){throw 'Native Hermes dashboard did not start. See C:\Swarm\web-dashboard\dashboard.log.'}
Write-Output ('Hermes WebUI ready for '+$config.id)
