# Register an isolated Generation 2 guest. Install its guest OS before starting the desktop.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__'){throw 'Wrong Station'}
$name='__DGX_CFD_VM__'
$switch='__DGX_CFD_SWITCH__'
$net=Get-VMSwitch -Name $switch -ErrorAction SilentlyContinue
if(!$net){$net=New-VMSwitch -Name $switch -SwitchType Internal}
if($net.SwitchType -ne 'Internal'){throw 'CFD switch must be internal'}
$vm=Get-VM -Name $name -ErrorAction SilentlyContinue
if(!$vm){
    $vm=New-VM -Name $name -NoVHD -Generation 2 -MemoryStartupBytes 12GB -SwitchName $switch -Path $PSScriptRoot
    Set-VM -VM $vm -ProcessorCount 6 -AutomaticStartAction StartIfRunning -AutomaticStopAction ShutDown -AutomaticCheckpointsEnabled $false
    Set-VMMemory -VM $vm -DynamicMemoryEnabled $true -MinimumBytes 4GB -MaximumBytes 12GB
    Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftWindows
    Set-VMKeyProtector -VM $vm -NewLocalKeyProtector
    Enable-VMTPM -VM $vm
}
Get-VM $name | Select Name,Id,Path,State,ProcessorCount
