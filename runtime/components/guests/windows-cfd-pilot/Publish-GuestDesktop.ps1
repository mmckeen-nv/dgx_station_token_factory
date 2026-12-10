$ErrorActionPreference='Stop'
$name='__DGX_CFD_VM__'
if((Get-VM $name).State -ne 'Running'){throw 'Guest is offline'}
$root=$PSScriptRoot
$principal=(Get-ScheduledTask -TaskName TokenFactory-Station-Demo).Principal
$task='CFD-LiveCapture'
if((Get-ScheduledTask $task -ErrorAction SilentlyContinue).State -ne 'Running'){
    $capture=New-ScheduledTaskAction -Execute powershell.exe -Argument ("-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$root\Stream-VMConsole.ps1`" -VmName $name")
    Register-ScheduledTask $task -Principal $principal -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $principal.UserId) -Action $capture -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew) -Force|Out-Null
    Start-ScheduledTask $task
}
& "$root\Install-GuestVnc.ps1" -VmName $name -Computer __DGX_CFD_COMPUTER__ -SetupUser CfdSetup -GuestAddress __DGX_CFD_ADDRESS__ -StationAddress __DGX_CFD_GATEWAY__ -Installer 'C:\tools\aec-pilot\media\tightvnc-2.8.90-gpl-setup-64bit.msi'
& "$root\Install-VncConsole.ps1" -VmName $name -GuestAddress __DGX_CFD_ADDRESS__ -Port 39119 -TaskName 'CFD-GuestConsole'
wsl -d Ubuntu-24.04 -u root -- python3 /mnt/c/tools/cfd-pilot/stage-constellation.py
if($LASTEXITCODE){throw 'Constellation publication deferred'}
wsl -d Ubuntu-24.04 -u root -- systemctl restart tokenfactory-constellation.service
if($LASTEXITCODE){throw 'Could not reload constellation'}
