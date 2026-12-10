# Run inside the CFD guest as its setup account using PowerShell Direct.
$ErrorActionPreference='Stop'
$root='C:\CFD'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__'){throw 'Wrong guest'}
powercfg.exe /change monitor-timeout-ac 0
$nic=@(Get-NetAdapter|Where-Object Status -eq Up)
if($nic.Count -ne 1){throw 'Expected a single internal NIC'}
if(!(Get-NetIPAddress -InterfaceIndex $nic[0].ifIndex -IPAddress __DGX_CFD_ADDRESS__ -ErrorAction SilentlyContinue)){
    New-NetIPAddress -InterfaceIndex $nic[0].ifIndex -IPAddress __DGX_CFD_ADDRESS__ -PrefixLength 30 |Out-Null
}
if(!(Test-Path 'C:\Program Files\Git\bin\bash.exe')){
    $proc=Start-Process "$root\media\Git-arm64.exe" -ArgumentList '/VERYSILENT /NORESTART /SUPPRESSMSGBOXES /SP-' -Wait -PassThru
    if($proc.ExitCode){throw "Git installation failed $($proc.ExitCode)"}
}
$pv=Get-ChildItem 'C:\Program Files*\ParaView*\bin\paraview.exe' -ErrorAction SilentlyContinue|Select-Object -First 1
if(!$pv){
    $proc=Start-Process 'msiexec.exe' -ArgumentList ('/i "{0}\media\paraview.msi" /qn /norestart /l*v "{0}\paraview-install.log"' -f $root) -Wait -PassThru
    if($proc.ExitCode -notin 0,3010){throw "ParaView install returned $($proc.ExitCode)"}
    $pv=Get-ChildItem 'C:\Program Files*\ParaView*\bin\paraview.exe' |Select-Object -First 1
}
if(!$pv){throw 'ParaView executable missing'}
Copy-Item "$root\mesa\*.dll" $pv.Directory.FullName -Force
$gmsh=Get-ChildItem "$root\gmsh" -Recurse -Filter gmsh.exe |Select-Object -First 1
$su2="$root\su2\bin\SU2_CFD.exe"
$pvpy=Join-Path $pv.Directory.FullName 'pvpython.exe'
if(!$gmsh -or !(Test-Path $su2) -or !(Test-Path $pvpy)){throw 'Incomplete CFD toolchain'}
@{su2=$su2;gmsh=$gmsh.FullName;paraview=$pv.FullName;pvpython=$pvpy}|ConvertTo-Json|Set-Content "$root\paths.json" -Encoding UTF8
[IO.File]::WriteAllText("$root\pvpython-path.txt",$pvpy,(New-Object Text.UTF8Encoding($false)))
$work='C:\Users\__DGX_CFD_USER__\Documents\CFD' 
New-Item -ItemType Directory -Force $work |Out-Null
icacls $root /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '__DGX_CFD_COMPUTER__\__DGX_CFD_USER__:(OI)(CI)RX' |Out-Null
if($LASTEXITCODE){throw 'Failed to set guest tool ACL'}
icacls $work /grant:r '__DGX_CFD_COMPUTER__\__DGX_CFD_USER__:(OI)(CI)M'|Out-Null
if($LASTEXITCODE){throw 'Failed to set project ACL'}
$acct=(Get-CimInstance Win32_ComputerSystem).UserName
if($acct -ne '__DGX_CFD_COMPUTER__\__DGX_CFD_USER__'){throw 'Worker desktop session is not ready'}
$principal=New-ScheduledTaskPrincipal -UserId $acct -LogonType Interactive -RunLevel Limited
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\CFD\Start-CfdDesktop.ps1'
Register-ScheduledTask -TaskName 'CFD-HermesDesktop' -Principal $principal -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $acct) -Action $action -Settings (New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew) -Force|Out-Null
Start-ScheduledTask 'CFD-HermesDesktop'
