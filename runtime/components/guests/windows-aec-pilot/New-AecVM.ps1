# Operator invocation after the approved reboot. No startup task is registered.
[CmdletBinding()]
param([switch]$WithoutVirtualTPM)
$ErrorActionPreference='Stop'
if ($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__') {throw 'Wrong host'}
if ((Get-Service vmms).Status -ne 'Running') {throw 'Hyper-V is not ready'}
$r=Get-Content (Join-Path $PSScriptRoot 'disk.json') -Raw | ConvertFrom-Json
if ($r.status -ne 'offline-image-applied' -or -not (Test-Path $r.disk -PathType Leaf)) {throw 'Guest disk is not ready'}
$kit=Get-Content (Join-Path $PSScriptRoot 'kit.json') -Raw | ConvertFrom-Json
if($kit.stage -ne 'seeded-offline'){throw 'Guest kit missing'}
$name='__DGX_AEC_VM__'
if(Get-VM -Name $name -ErrorAction SilentlyContinue){throw 'Pilot already registered; inspect before resuming'}
$sw=Get-VMSwitch -Name __DGX_AEC_SWITCH__ -ErrorAction SilentlyContinue
if(-not $sw){$sw=New-VMSwitch -Name __DGX_AEC_SWITCH__ -SwitchType Internal}
if($sw.SwitchType -ne 'Internal'){throw 'Pilot switch must be internal'}
$vm=New-VM -Name $name -Generation 2 -MemoryStartupBytes 8GB -VHDPath $r.disk -SwitchName $sw.Name -Path $PSScriptRoot
Set-VM -VM $vm -ProcessorCount 4 -AutomaticStartAction Nothing -AutomaticStopAction ShutDown -AutomaticCheckpointsEnabled $false
Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftWindows
if(!$WithoutVirtualTPM){
    Set-VMKeyProtector -VM $vm -NewLocalKeyProtector
    Enable-VMTPM -VM $vm
}
Start-VM -VM $vm
Get-VM -Name $name | Select Name,State,Generation,ProcessorCount,MemoryAssigned
