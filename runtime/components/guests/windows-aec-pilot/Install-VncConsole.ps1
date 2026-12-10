# Run on the Station after installing its private guest VNC server.
param([string]$NoVncPath,[int]$Port=39109,[string]$TaskName='AEC-Pilot-GuestConsole',[string]$VmName='__DGX_AEC_VM__',[string]$GuestAddress='__DGX_AEC_ADDRESS__')
$ErrorActionPreference='Stop'
$pilot=$PSScriptRoot
if((Get-VM -Name $VmName).State -ne 'Running'){throw 'The AEC guest must be running.'}
foreach($name in 'vnc-view','vnc-control'){
    if(!(Test-Path -LiteralPath (Join-Path "$pilot\private" $name) -PathType Leaf)){throw "Missing Station VNC credential file $name"}
}
$assets=Join-Path $pilot 'novnc'
if($NoVncPath -and !(Test-Path (Join-Path $assets 'core\rfb.js'))){
    Copy-Item -Recurse -LiteralPath $NoVncPath -Destination $assets
}
if(!(Test-Path (Join-Path $assets 'core\rfb.js'))){throw 'Supply the noVNC vendor directory from the constellation distribution with -NoVncPath.'}
$python=(Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if(!$python -or $python -like '*\WindowsApps\*'){$python=Get-ChildItem "$env:ProgramFiles\Python*\python.exe" -ErrorAction Stop | Select-Object -Last 1 -ExpandProperty FullName}
$lib=Join-Path $pilot 'console-lib'
if(!(Test-Path (Join-Path $lib 'tornado'))){
    $wheel=Get-ChildItem -LiteralPath $pilot -Filter 'tornado-6.6.1-*.whl' | Select-Object -First 1
    if($wheel){ & $python -m pip install --no-index --target $lib $wheel.FullName }
    else{ & $python -m pip install --only-binary=:all: --target $lib 'tornado==6.6.1' }
    if($LASTEXITCODE -ne 0){throw 'Could not install Tornado for the Station console.'}
}
$principal=(Get-ScheduledTask -TaskName 'TokenFactory-Station-Demo').Principal
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $principal.UserId
$settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$action=New-ScheduledTaskAction -Execute $python -Argument ('"{0}\guest_vnc_console.py" --port {1} --guest-address {2}' -f $pilot,$Port,$GuestAddress) -WorkingDirectory $pilot
if((Get-ScheduledTask $TaskName -ErrorAction SilentlyContinue).State -eq 'Running'){
    Stop-ScheduledTask $TaskName
    for($i=0;$i -lt 40 -and (Get-ScheduledTask $TaskName).State -eq 'Running';$i++){Start-Sleep -Milliseconds 100}
}
Register-ScheduledTask -TaskName $TaskName -Principal $principal -Trigger $trigger -Settings $settings -Action $action -Force | Out-Null
Start-ScheduledTask $TaskName
