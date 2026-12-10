[CmdletBinding()]
param([switch]$AcceptGuestLicense,[switch]$WithoutVirtualTPM)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__'){throw 'Wrong Station'}
$vm=Get-VM __DGX_CFD_VM__
$root=$PSScriptRoot
$kit=Get-Content "$root\kit.json" -Raw|ConvertFrom-Json
if($kit.stage -ne 'seeded-offline' -or $kit.vm -ne $vm.Name){throw 'CFD disk has not been seeded'}
if($vm.State -eq 'Off'){
    $drive=Get-VMHardDiskDrive -VM $vm
    if(!$drive){
        & "$root\Prepare-FirstBoot.ps1" -Guest CFD -AcceptGuestLicense:$AcceptGuestLicense
        $drive=Add-VMHardDiskDrive -VM $vm -Path "$root\CFD-01.vhdx" -PassThru
        Set-VMFirmware -VM $vm -FirstBootDevice $drive
    }
    if($drive.Path -ne "$root\CFD-01.vhdx"){throw 'Unexpected boot disk'}
    if($WithoutVirtualTPM){Disable-VMTPM -VM $vm}
    Start-VM -VM $vm
}
Get-VM -Name $vm.Name |Select Name,State,ProcessorCount
