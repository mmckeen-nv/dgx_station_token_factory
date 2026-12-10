# Only attach the detached, identified pilot disk. No task runs at first boot.
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$r=Get-Content (Join-Path $root 'disk.json') -Raw | ConvertFrom-Json
$path=Join-Path $root 'AEC-01.vhdx'
if($r.disk -ne $path -or $r.status -ne 'offline-image-applied'){throw 'Unexpected pilot image'}
$attached=Get-DiskImage -ImagePath $path
if ($attached.Attached){throw 'Pilot is already mounted or in use'}
$runtime=Get-Content (Join-Path $root 'kit\hermes-runtime.json') -Raw | ConvertFrom-Json
Mount-DiskImage -ImagePath $path -Access ReadWrite | Out-Null
try {
    $disk=Get-DiskImage -ImagePath $path | Get-Disk
    if ($disk.IsBoot -or $disk.IsSystem -or $disk.Size -ne 96GB){throw 'Wrong mounted disk'}
    $volume=@($disk | Get-Partition | Get-Volume | Where-Object FileSystemLabel -eq 'AEC-Windows')
    if($volume.Count -ne 1 -or -not $volume[0].DriveLetter){throw 'Guest OS volume unavailable'}
    $os="$($volume[0].DriveLetter):\"
    $dest=Join-Path $os 'AEC'
    New-Item -ItemType Directory -Force $dest | Out-Null
    robocopy (Join-Path $root 'kit') $dest /E /XJ /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD python-runtime /XF hermes-source.zip | Out-Null
    if($LASTEXITCODE -ge 8){throw "Kit copy failed with $LASTEXITCODE"}
    Copy-Item (Join-Path $root 'continuous-design.txt') $dest -Force
    Copy-Item (Join-Path $root 'media\FreeCAD-1.1.4.exe') $dest -Force
    $master=Get-Item (Join-Path $dest 'cliff_house_FREECAD_MASTER.FCStd')
    $master.IsReadOnly=$true
    $sha=(Get-FileHash $master.FullName).Hash
    if($sha -ne 'b34c82ff5c2772740e7bc257f7d8164babbed679d048d6265c81793ad0c23d8a'){throw 'Original hash mismatch'}
    if ((Get-FileHash (Join-Path $dest 'FreeCAD-1.1.4.exe')).Hash -ne '845f7101d33faf257a82a0cadc5f4f3804441f46ee493eb32b92fcf9c7147a24'){throw 'Installer hash mismatch'}
    if(-not(Test-Path (Join-Path $dest $runtime.interpreter))){throw 'Missing guest interpreter'}
    $env:PYTHONPATH=(Join-Path $dest 'hermes')+';'+(Join-Path $dest 'deps')
    $env:PYTHONIOENCODING='utf-8'
    $env:PYTHONDONTWRITEBYTECODE='1'
    $env:HERMES_HOME=Join-Path $root 'build\relocation-smoke'
    $lines=& (Join-Path $dest $runtime.interpreter) (Join-Path $dest 'hermes-entry.py') --version
    if($LASTEXITCODE -ne 0){throw 'Relocated offline Hermes CLI failed its version check'}
    $result=@{name='__DGX_AEC_VM__';referenceSha256=$sha;hermesCommit=$runtime.commit;relocatedCli=($lines -join ' ');verified=(Get-Date).ToUniversalTime().ToString('o');stage='seeded-offline'}
    $result | ConvertTo-Json | Set-Content (Join-Path $dest 'guest-kit.json')
} finally {Dismount-DiskImage -ImagePath $path | Out-Null}
$result | ConvertTo-Json | Set-Content (Join-Path $root 'kit.json')
