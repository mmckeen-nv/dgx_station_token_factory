# Install FreeCAD and launch its desktop in the worker's existing logon session.
$ErrorActionPreference='Stop'
if ($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__'){throw 'Unexpected host'}
$vm=Get-VM -Name '__DGX_AEC_VM__'
if($vm.State -ne 'Running'){throw 'Guest is not running'}
$cred=Import-Clixml (Join-Path $PSScriptRoot 'private\AecSetup.xml')
$s=New-PSSession -VMId $vm.VMId -Credential $cred
try{
    $guest=Invoke-Command -Session $s { $env:COMPUTERNAME }
    if($guest -ne '__DGX_AEC_COMPUTER__'){throw 'Unexpected guest identity'}
    foreach($name in 'Start-House.ps1','Set-GuestDisplay.ps1','Prepare-FreeCAD.ps1','Interactive-FreeCAD.FCMacro','brief.txt'){
        Copy-Item -ToSession $s -LiteralPath (Join-Path $PSScriptRoot $name) -Destination "C:\AEC\$name" -Force
    }
    Invoke-Command -Session $s {
        $ErrorActionPreference='Stop'
        $active=(Get-CimInstance Win32_ComputerSystem).UserName
        if($active -notmatch '\\__DGX_AEC_USER__$'){throw "Worker desktop not ready: $active"}
        # Remove the first-boot answer file after OOBE has created the account.
        $answer=Join-Path $env:WINDIR 'Panther\unattend.xml'
        if(Test-Path $answer){Remove-Item -LiteralPath $answer -Force}
        $original=Get-Item C:\AEC\cliff_house_FREECAD_MASTER.FCStd
        if((Get-FileHash $original.FullName).Hash -ne 'b34c82ff5c2772740e7bc257f7d8164babbed679d048d6265c81793ad0c23d8a'){throw 'Wrong master'}
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\AEC\Prepare-FreeCAD.ps1
        if($LASTEXITCODE){throw 'FreeCAD guest installer failed'}
        $principal=New-ScheduledTaskPrincipal -UserId $active -LogonType Interactive -RunLevel Limited
        foreach($pair in @('ApplyDisplay','Set-GuestDisplay.ps1'),@('House','Start-House.ps1')){
            $name='AEC-'+$pair[0]
            if((Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue).State -eq 'Running'){continue}
            if ($pair[0] -eq 'House' -and (Get-Process FreeCAD -ErrorAction SilentlyContinue | Where-Object SessionId -gt 0)){continue}
            $action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\AEC\'+$pair[1])
            $settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
            Register-ScheduledTask -TaskName $name -Principal $principal -Action $action -Settings $settings -Force | Out-Null
            Start-ScheduledTask -TaskName $name
        }
        [pscustomobject]@{guest=$env:COMPUTERNAME;desktopUser=$active;freecad=(Get-Item 'C:\Program Files\FreeCAD 1.1.4\bin\FreeCAD.exe').VersionInfo.FileVersion;reference=$original.Name}
    }
}finally{Remove-PSSession $s}
