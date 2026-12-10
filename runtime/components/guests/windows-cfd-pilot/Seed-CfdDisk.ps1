# Copy the native applications, reference case and tools to this guest's detached disk.
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$vm=Get-VM __DGX_CFD_VM__
$receipt=Get-Content "$root\disk.json" -Raw | ConvertFrom-Json
if($vm.State -ne 'Off' -or $receipt.disk -ne "$root\CFD-01.vhdx" -or $receipt.status -ne 'offline-image-applied' -or (Get-DiskImage -ImagePath $receipt.disk).Attached){throw 'Expected detached CFD Windows disk'}
$media=Get-Content "$root\media-manifest.json" -Raw|ConvertFrom-Json
foreach($record in $media.PSObject.Properties){
    if((Get-FileHash "$root\$($record.Name)").Hash -ne $record.Value.sha256){throw "Incorrect media $($record.Name)"}
}
$sharedMedia='C:\tools\aec-pilot\media'
foreach($item in @(@('HermesStable.msixbundle','45faa4e1846096f8d68a3f76e2fc70f505c9df596d86c1190811a2e64bb148e4'),@('Git-arm64.exe','6fe770b534a459d1158011e6ec0cd8390a3bcf44e542bee9e9a650310e111234'))){
    if((Get-FileHash "$sharedMedia\$($item[0])").Hash -ne $item[1]){throw "Incorrect installer $($item[0])"}
}
Mount-DiskImage -ImagePath $receipt.disk -Access ReadWrite | Out-Null
try{
    $disk=Get-DiskImage -ImagePath $receipt.disk | Get-Disk
    if($disk.IsBoot -or $disk.IsSystem -or $disk.Size -ne 96GB){throw 'Unexpected disk'}
    $vol=@($disk|Get-Partition|Get-Volume|Where-Object FileSystemLabel -eq 'CFD-Windows')
    if($vol.Count -ne 1 -or !$vol[0].DriveLetter){throw 'Missing CFD OS volume'}
    $kit="$($vol[0].DriveLetter):\CFD"
    foreach($sub in 'reference','su2','gmsh','media','mesa'){New-Item -Type Directory -Force "$kit\$sub"|Out-Null}
    foreach($n in 'naca0012.cfg','mesh_NACA0012_turb_449x129.su2','mesh_NACA0012_turb_897x257.su2'){Copy-Item -LiteralPath "$root\$n" "$kit\reference\$n" -Force}
    foreach($n in 'su2','gmsh'){
        tar.exe -xf "$root\$n.zip" -C "$kit\$n"
        if($LASTEXITCODE){throw "Could not extract $n"}
    }
    Copy-Item "$sharedMedia\HermesStable.msixbundle","$sharedMedia\Git-arm64.exe","$root\paraview.msi" "$kit\media" -Force
    Copy-Item "$root\opengl32.dll","$root\libgallium_wgl.dll" "$kit\mesa" -Force
    foreach($n in 'Start-Solve.ps1','Start-CfdObserver.ps1','Watch-CfdPresentation.ps1','observe_guest.py','cfd-python.cmd','Show-Pressure.ps1','compare_pressure.py','solve_summary.py','check_mesh.py','brief.txt','tools.txt','Set-GuestDisplay.ps1','Start-CfdDesktop.ps1','Commission-CfdDesktop.ps1','Install-CfdGuestTools.ps1','loop.txt'){
        Copy-Item "$root\$n" "$kit\$n" -Force
    }
    # The worker credential is supplied separately through PowerShell Direct after Windows setup.
}finally{Dismount-DiskImage -ImagePath $receipt.disk|Out-Null}
@{vm=$vm.Name;stage='seeded-offline';time=[DateTime]::UtcNow.ToString('o')} |ConvertTo-Json |Set-Content "$root\kit.json"
