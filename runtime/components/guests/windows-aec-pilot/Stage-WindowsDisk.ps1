# Prepare only a new, detached pilot disk. Windows Setup will run at first boot.
[CmdletBinding()]param(
    [ValidateSet('AEC','CFD')][string]$GuestPrefix='AEC',
    [string]$IsoPath=(Join-Path $PSScriptRoot 'media\Windows11-arm64.iso')
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
if ($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__') { throw 'This pilot targets the Windows DGX Station.' }
$root=$PSScriptRoot
$iso=$IsoPath
$diskPath=Join-Path $root "$GuestPrefix-01.vhdx"
$receipt=Join-Path $root 'disk.json'
if ((Test-Path $diskPath) -or (Test-Path $receipt)) { throw 'Pilot disk already exists. Inspect its receipt before resuming.' }
if ((Get-FileHash $iso).Hash -ne '8992f2d2cfd2fa647e579e9eb31fc21f34da8333c29b6170fde17d2ed6623e9c') {throw 'Windows media digest mismatch'}
$isoMounted=$false
$vhdMounted=$false
try {
    $media=Get-DiskImage -ImagePath $iso
    if(-not $media.Attached){Mount-DiskImage -ImagePath $iso | Out-Null; $isoMounted=$true}
    $drive=(Get-DiskImage -ImagePath $iso | Get-Volume).DriveLetter
    $image=@('install.wim','install.esd') | ForEach-Object {Join-Path ("${drive}:\sources") $_} | Where-Object {Test-Path $_} | Select-Object -First 1
    $pro=@(Get-WindowsImage -ImagePath $image | Where-Object ImageName -eq 'Windows 11 Pro')
    if($pro.Count -ne 1){throw 'Could not identify exactly one Windows 11 Pro image'}
    $detail=Get-WindowsImage -ImagePath $image -Index $pro[0].ImageIndex
    if([string]$detail.Architecture -notin @('12','arm64')){throw "Unexpected image architecture $($detail.Architecture)"}
    $create=Join-Path $root 'create-vdisk.txt'
    "create vdisk file=`"$diskPath`" maximum=98304 type=expandable" | Set-Content -Encoding ASCII $create
    diskpart.exe /s $create
    if($LASTEXITCODE -ne 0 -or -not (Test-Path $diskPath)){throw 'VHDX creation failed'}
    Mount-DiskImage -ImagePath $diskPath -Access ReadWrite | Out-Null
    $vhdMounted=$true
    $disk=Get-DiskImage -ImagePath $diskPath | Get-Disk
    if($null -eq $disk -or $disk.IsBoot -or $disk.IsSystem -or $disk.PartitionStyle -ne 'RAW' -or $disk.Size -ne 96GB){throw 'Unexpected disk identity or partition state'}
    Initialize-Disk -InputObject $disk -PartitionStyle GPT
    $letters=@(83..90 | ForEach-Object {[char]$_} | Where-Object {-not (Get-PSDrive -Name ([string]$_) -ErrorAction SilentlyContinue)})
    if($letters.Count -lt 2){throw 'Need two free drive letters'}
    $efi=New-Partition -DiskNumber $disk.Number -Size 260MB -GptType '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' -DriveLetter $letters[0]
    Format-Volume -Partition $efi -FileSystem FAT32 -NewFileSystemLabel "$GuestPrefix-EFI" -Confirm:$false | Out-Null
    New-Partition -DiskNumber $disk.Number -Size 16MB -GptType '{e3c9e316-0b5c-4db8-817d-f92df00215ae}' | Out-Null
    $win=New-Partition -DiskNumber $disk.Number -UseMaximumSize -DriveLetter $letters[1]
    Format-Volume -Partition $win -FileSystem NTFS -NewFileSystemLabel "$GuestPrefix-Windows" -Confirm:$false | Out-Null
    $os="$($letters[1]):\"
    Expand-WindowsImage -ImagePath $image -Index $detail.ImageIndex -ApplyPath $os -CheckIntegrity | Out-Null
    bcdboot.exe (Join-Path $os Windows) /s "$($letters[0]):" /f UEFI
    if($LASTEXITCODE -ne 0){throw 'Failed to install guest boot files'}
    $loader=Join-Path $os 'Windows\System32\winload.efi'
    if(-not (Test-Path $loader)){throw 'Missing guest boot loader'}
    $result=@{image=$detail.ImageName;arch=[string]$detail.Architecture;index=$detail.ImageIndex;disk=$diskPath;capacityGiB=96;appliedAt=(Get-Date).ToUniversalTime().ToString('o');status='offline-image-applied'}
} finally {
    if($vhdMounted){Dismount-DiskImage -ImagePath $diskPath | Out-Null}
    if($isoMounted){Dismount-DiskImage -ImagePath $iso | Out-Null}
}
$result | ConvertTo-Json | Set-Content -Encoding UTF8 $receipt
