# Clean Station path. All target paths belong to the selected deployment journal.
function Get-DesktopFiles($RuntimePath) {
    $files=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'profiles\desktop-media.json')|ConvertFrom-Json
    $cfd=Get-Content -Raw -LiteralPath (Join-Path $RuntimePath 'components\guests\windows-cfd-pilot\media-manifest.json')|ConvertFrom-Json
    foreach($entry in $files.PSObject.Properties){[pscustomobject]@{name=$entry.Name;hash=$entry.Value}}
    foreach($entry in $cfd.PSObject.Properties){[pscustomobject]@{name=$entry.Name;hash=$entry.Value.sha256}}
    [pscustomobject]@{name='novnc.zip';hash='1d0b3b60fd49a344482ef9fbe7d79a433024aaa5542e43ade7e7f211bba2ae47'}
}
function Test-CleanProfile($Config) {
    if(!$Config.windowsIso -or !$Config.wslImage -or !$Config.desktopMedia -or !$Config.modelPath -or
       $Config.modelManifestSha256 -notmatch '^[a-fA-F0-9]{64}$' -or !$Config.operatorTls) {throw 'Incomplete clean media profile'}
    if($Config.opt_root -or $Config.service_root -or $Config.worker_state_root -ne '/var/lib/tokenfactory'){throw 'Use the standard WSL paths for clean builds'}
    if($Config.guests[0].computer -eq $Config.guests[1].computer){throw 'Use unique guest computer names'}
    foreach($guest in $Config.guests){
        if(!$guest.address -or !$guest.gateway -or $guest.computer -notmatch '^[a-zA-Z0-9][a-zA-Z0-9-]{0,14}$' -or
           $guest.user -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,19}$'){throw 'Supply the OOBE computer and local user names for both desktops'}
        $null=Get-GuestNetwork $guest
    }
}
function Test-CleanInputs {
    foreach($cmd in 'caddy.exe','cargo.exe','python.exe'){ $null=Get-Command $cmd -ErrorAction Stop }
    foreach($name in 'server.key','server.crt'){
        if(!(Test-Path -LiteralPath (Join-Path $cfg.operatorTls $name) -PathType Leaf)){throw "Missing private TLS identity $name"}
    }
    if((Get-FileHash -LiteralPath (Join-Path $cfg.modelPath 'weights.json')).Hash -ne $cfg.modelManifestSha256){throw 'Check your GLM model manifest'}
    foreach($item in Get-DesktopFiles $runtime){
        $path=Join-Path $cfg.desktopMedia $item.name
        if((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $item.hash){throw "Incorrect installation media $path"}
    }
}
function Convert-CleanPath($Value) {
    $out=& wsl.exe -d $distro -u root --exec wslpath -a $Value
    if($LASTEXITCODE -or !$out){throw "Cannot map $Value to the new distro"}
    return ($out|Select-Object -Last 1).Trim()
}
function New-CleanDisk($Guest,$Dir) {
    $builder=Join-Path $runtime 'components\guests\windows-aec-pilot\Stage-WindowsDisk.ps1'
    $script=Join-Path $Dir 'Stage-WindowsDisk.ps1'
    $content=[IO.File]::ReadAllText($builder).Replace('__DGX_WINDOWS_COMPUTER__',$env:COMPUTERNAME)
    $content=$content.Replace('8992f2d2cfd2fa647e579e9eb31fc21f34da8333c29b6170fde17d2ed6623e9c',$cfg.windowsIso.sha256)
    [IO.File]::WriteAllText($script,$content)
    $receipt=Join-Path $Dir 'disk.json'
    $prefix=$Guest.role.ToUpperInvariant()
    $path=Join-Path $Dir "$prefix-01.vhdx"
    if(!(Test-Path $receipt)){
        & $script -GuestPrefix $prefix -IsoPath $cfg.windowsIso.path
    }
    $info=Get-Content -LiteralPath $receipt -Raw|ConvertFrom-Json
    if($info.disk -ne $path -or $info.status -ne 'offline-image-applied' -or !(Test-Path -LiteralPath $path)){throw 'Cannot verify staged Windows disk'}
}
function Install-CleanWSL {
    $path=Convert-CleanPath $PSScriptRoot
    $mount=Convert-CleanPath $env:USERPROFILE
    $gpu=(Get-GB300DriverReport).gpus[0].uuid
    $machine=$env:COMPUTERNAME
    $export=Join-Path $root 'station'
    [IO.Directory]::CreateDirectory($export)|Out-Null
    Invoke-WSL @('/bin/bash',"$path/prepare_wsl.sh")
    Invoke-WSL @('/usr/bin/python3',"$path/clean_wsl.py",(Convert-CleanPath $Site),$machine,$mount,$gpu,(Convert-CleanPath $export),(Convert-CleanPath $cfg.modelPath))
}
function Register-CleanTask($Name,$Exe,$Arguments,$Folder) {
    $account=[Security.Principal.WindowsIdentity]::GetCurrent().Name
    $found=Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue
    if($found){
        if($found.Actions.Execute -ne $Exe -or $found.Actions.Arguments -ne $Arguments -or $found.Actions.WorkingDirectory -ne $Folder){throw "Unowned task $Name"}
    } else {
        $action=New-ScheduledTaskAction -Execute $Exe -Argument $Arguments -WorkingDirectory $Folder
        $principal=New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
        $trigger=New-ScheduledTaskTrigger -AtLogOn -User $account
        $settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([timespan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        Register-ScheduledTask -TaskName $Name -Action $action -Principal $principal -Trigger $trigger -Settings $settings|Out-Null
    }
    if($found.State -ne 'Running'){Start-ScheduledTask -TaskName $Name}
}
function Install-CleanHost {
    $station=Join-Path $root 'station'
    $operator=Join-Path $station 'operator-lan'
    $addr=Get-SiteAddress $cfg
    $python=(Get-Command python.exe).Source
    $caddy=(Get-Command caddy.exe).Source
    $router=Join-Path $station 'router'
    if(!(Test-Path $router)){
        & (Join-Path $station 'guests\windows-host\Install-Switchyard.ps1') -InstallRoot $router -Config "$station\local.toml" -TaskName "TokenFactory-$distro-Router"
    }
    for($attempt=0;$attempt -lt 45;$attempt++){
        try {
            $null=Invoke-WebRequest -UseBasicParsing 'http://localhost:18111/health' -TimeoutSec 3
            break
        } catch { if($attempt -eq 44){throw}; Start-Sleep 2 }
    }
    foreach($name in 'server.key','server.crt'){
        Copy-Item -LiteralPath (Join-Path $cfg.operatorTls $name) -Destination $operator -Force
    }
    Push-Location $operator
    try{
        if(!(Test-Path 'operator.sqlite3')){
            & $python operator_auth.py password
            if($LASTEXITCODE){throw 'Operator account enrollment failed'}
        }
        & $python gateway.py windows $addr --redirect-overview --roster roster.json --output Caddyfile
        if($LASTEXITCODE){throw 'Could not generate operator gateway'}
        & $caddy validate --config Caddyfile
        if($LASTEXITCODE){throw 'Invalid TLS gateway'}
        $proof=Convert-CleanPath (Join-Path $operator 'operator-proof.caddy')
        Invoke-WSL @('python3','-c','from pathlib import Path;import sys;v=Path(sys.argv[1]).read_text().split()[2];p=Path(sys.argv[2]);p.write_text(v);p.chmod(0o600)',$proof,"$serviceRoot/private-routing/operator-gateway")
        Register-CleanTask "TokenFactory-$distro-Auth" $python "operator_auth.py serve windows $addr" $operator
        Register-CleanTask "TokenFactory-$distro-Gateway" $caddy 'run --config Caddyfile' $operator
    }finally{Pop-Location}
    Register-CleanTask "TokenFactory-$distro-KeepAlive" (Get-Command wsl.exe).Source "-d $distro -u root --exec /bin/sleep infinity" $station
    $rule="TokenFactory-$distro-Viewer"
    if(!(Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue)){
        New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalAddress $addr -RemoteAddress LocalSubnet -LocalPort 3110,"24400-24432" -Profile Domain,Private -Action Allow|Out-Null
    }
}
function Install-DesktopPayload($Guest) {
    $role=$Guest.role
    $kind=$role.ToUpperInvariant()
    $station=Join-Path $root 'station'
    $pilot=Join-Path $station "guests\windows-$role-pilot"
    $aec=Join-Path $station 'guests\windows-aec-pilot'
    $cfd=Join-Path $station 'guests\windows-cfd-pilot'
    $cycles=Join-Path $station 'guests\windows-native-demo-cycles'
    $credential=Get-GuestCredential $Guest $private
    $account=if($role -eq 'aec'){'AecSetup'}else{'CfdSetup'}
    $credential|Export-Clixml -LiteralPath "$pilot\private\$account.xml"
    $session=New-PSSession -VMName $Guest.name -Credential $credential
    $dest="C:\$kind"
    try {
        Invoke-Command -Session $session -ArgumentList $Guest.computer,$Guest.user,$dest -ScriptBlock {
            param($expected,$user,$path)
            if($env:COMPUTERNAME -ne $expected -or (Get-CimInstance Win32_ComputerSystem).UserName -ne "$expected\$user"){throw 'Sign in to the assigned guest desktop first'}
            New-Item -ItemType Directory -Force -Path $path|Out-Null
        }
        [IO.Directory]::CreateDirectory("$pilot\media")|Out-Null
        foreach($item in Get-DesktopFiles $runtime){
            $src=Join-Path $cfg.desktopMedia $item.name
            $dst=Join-Path "$pilot\media" $item.name
            if($item.name -eq 'novnc.zip'){
                if(!(Test-Path "$pilot\novnc\core\rfb.js")){
                    Expand-Archive -LiteralPath $src -DestinationPath "$pilot\vendor" -Force
                    Move-Item "$pilot\vendor\noVNC-1.6.0" "$pilot\novnc"
                }
                continue
            }
            if($role -eq 'aec' -and $item.name -notmatch '\.(exe|msixbundle)$|^tightvnc'){continue}
            if($role -eq 'cfd' -and $item.name -like 'FreeCAD*'){continue}
            Copy-Item -LiteralPath $src -Destination $dst -Force
            if((Get-FileHash $dst).Hash -ne $item.hash){throw 'Desktop payload changed'}
        }
        foreach($file in 'guest_cycle.py','Arrange-WorkDesktop.ps1','Update-GuestBrief.ps1'){
            Copy-Item "$cycles\$file" -ToSession $session -Destination "$dest\$file" -Force
        }
        if($kind -eq 'AEC'){
            Copy-Item "$station\house.FCStd" -ToSession $session -Destination "$dest\cliff_house_FREECAD_MASTER.FCStd" -Force
            Copy-Item "$pilot\media\FreeCAD-1.1.4.exe" -ToSession $session -Destination $dest -Force
            foreach($file in 'cad-call.py','VerifyRevision.FCMacro','continuous-design.txt'){
                Copy-Item "$pilot\$file" -ToSession $session -Destination $dest -Force
            }
            Copy-Item "$cycles\close-old-house-views.py" -ToSession $session -Destination $dest -Force
            Invoke-Command -Session $session {
                $master=Get-Item C:\AEC\cliff_house_FREECAD_MASTER.FCStd
                if((Get-FileHash $master.FullName).Hash -ne 'b34c82ff5c2772740e7bc257f7d8164babbed679d048d6265c81793ad0c23d8a'){throw 'Wrong house'}
                $master.IsReadOnly=$true
                @{referenceSha256=(Get-FileHash $master.FullName).Hash}|ConvertTo-Json|Set-Content C:\AEC\guest-kit.json
            }
            & "$pilot\Initialize-GuestDesktop.ps1"
            & "$pilot\Connect-GuestWorker.ps1"
        } else {
            Invoke-Command -Session $session {
                foreach($dir in 'reference','media','mesa','su2','gmsh'){
                    New-Item -ItemType Directory -Force -Path "C:\CFD\$dir"|Out-Null
                }
            }
            foreach($file in 'Git-arm64.exe','HermesStable.msixbundle','paraview.msi','su2.zip','gmsh.zip'){
                Copy-Item "$pilot\media\$file" -ToSession $session -Destination "$dest\media\$file" -Force
            }
            foreach($file in 'opengl32.dll','libgallium_wgl.dll'){
                Copy-Item "$pilot\media\$file" -ToSession $session -Destination "$dest\mesa\$file" -Force
            }
            foreach($file in 'naca0012.cfg','mesh_NACA0012_turb_449x129.su2','mesh_NACA0012_turb_897x257.su2'){
                Copy-Item "$pilot\media\$file" -ToSession $session -Destination "$dest\reference\$file" -Force
            }
            foreach($file in 'Start-Solve.ps1','Start-CfdObserver.ps1','Watch-CfdPresentation.ps1','observe_guest.py','cfd-python.cmd','Show-Pressure.ps1','compare_pressure.py','solve_summary.py','check_mesh.py','brief.txt','Start-CfdDesktop.ps1','Install-CfdGuestTools.ps1','loop.txt'){
                Copy-Item "$pilot\$file" -ToSession $session -Destination "$dest\$file" -Force
            }
            Copy-Item "$pilot\brief.txt" -ToSession $session -Destination "$dest\tools.txt" -Force
            Copy-Item "$aec\Set-GuestDisplay.ps1" -ToSession $session -Destination $dest -Force
            foreach($file in 'cfd-cycle.sh','cfd-tools.sh','cfd-solve.cmd','cfd-show.cmd'){
                Copy-Item "$cycles\$file" -ToSession $session -Destination $dest -Force
            }
            Invoke-Command -Session $session {
                foreach($app in 'su2','gmsh'){
                    tar.exe -xf "C:\CFD\media\$app.zip" -C "C:\CFD\$app"
                    if($LASTEXITCODE){throw "Could not extract $app"}
                }
            }
            & "$pilot\Connect-CfdDesktop.ps1"
        }
        $commission=[IO.File]::ReadAllText((Join-Path $runtime 'components\guests\windows-cfd-pilot\Commission-CfdDesktop.ps1')).Replace('__DGX_CFD_COMPUTER__',$Guest.computer).Replace('__DGX_CFD_USER__',$Guest.user)
        if($kind -eq 'AEC'){
            $commission=$commission.Replace('C:\CFD\loop.txt','C:\AEC\continuous-design.txt').Replace('cfd-loop-submitted','aec-loop-submitted')
        }
        Invoke-Command -Session $session -ArgumentList $kind,$dest,$Guest.user,$commission -ScriptBlock {
            param($kind,$dir,$user,$commission)
            $ErrorActionPreference='Stop'
            $py=if($kind -eq 'AEC'){'C:\Program Files\FreeCAD 1.1.4\bin\python.exe'}else{(Get-Content "$dir\pvpython-path.txt").Trim()}
            if(!(Test-Path $py)){throw "Missing guest interpreter $py"}
            $prefix='@echo off'+[Environment]::NewLine+'"'+$py+'" "'+$dir+'\'
            [IO.File]::WriteAllText("$dir\current-cycle.cmd",$prefix+'guest_cycle.py"'+[Environment]::NewLine+'exit /b %errorlevel%')
            if($kind -eq 'AEC'){
                [IO.File]::WriteAllText("$dir\cad-call.cmd",$prefix+'cad-call.py" %*'+[Environment]::NewLine+'exit /b %errorlevel%')
            }
            & "$dir\Update-GuestBrief.ps1"
            [IO.File]::WriteAllText("$dir\Commission.ps1",$commission)
            $who=New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$user" -LogonType Interactive -RunLevel Limited
            $layout=New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -WindowStyle Hidden -File $dir\Arrange-WorkDesktop.ps1"
            $trigger=New-ScheduledTaskTrigger -AtLogOn -User $who.UserId
            $opts=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([timespan]::Zero) -MultipleInstances IgnoreNew
            Register-ScheduledTask -TaskName "$kind-NativeWindowLayout" -Action $layout -Principal $who -Trigger $trigger -Settings $opts -Force|Out-Null
            Start-ScheduledTask -TaskName "$kind-NativeWindowLayout"
            $start=New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -WindowStyle Hidden -File $dir\Commission.ps1"
            Register-ScheduledTask -TaskName "$kind-FirstTurn" -Action $start -Principal $who -Force|Out-Null
        }
        if($kind -eq 'AEC'){& "$pilot\Install-HermesDesktop.ps1"}
    }finally{Remove-PSSession $session}
}
function Install-CleanViewer($Guest) {
    $role=$Guest.role
    $station=Join-Path $root 'station'
    $pilot=Join-Path $station "guests\windows-$role-pilot"
    $aec=Join-Path $station 'guests\windows-aec-pilot'
    if($role -eq 'cfd'){
        foreach($file in 'Install-GuestVnc.ps1','guest_vnc_console.py','desktop-preview.js','vnc-console.html'){
            Copy-Item "$aec\$file" -Destination "$pilot\$file" -Force
        }
    }
    if($role -eq 'cfd'){
        $html=[IO.File]::ReadAllText("$aec\vnc-console.html").Replace('AEC guest','CFD guest').Replace('FreeCAD','ParaView').Replace('AEC','CFD').Replace('aec-guest-frame','cfd-guest-frame').Replace('localhost:39109','localhost:39119')
        [IO.File]::WriteAllText("$pilot\vnc-console.html",$html)
    }
    $account=if($role -eq 'aec'){'AecSetup'}else{'CfdSetup'}
    $port=if($role -eq 'aec'){39109}else{39119}
    & "$pilot\Install-GuestVnc.ps1" -VmName $Guest.name -Computer $Guest.computer -GuestAddress $Guest.address -StationAddress $Guest.gateway -SetupUser $account
    $python=(Get-Command python.exe).Source
    & $python -m pip install --only-binary=:all: --target "$pilot\console-lib" 'tornado==6.6.1'
    if($LASTEXITCODE){throw 'Console dependency failed'}
    Register-CleanTask "TokenFactory-$distro-$role" $python "guest_vnc_console.py --port $port --guest-address $($Guest.address)" $pilot
}
function Start-CleanTurn($Guest) {
    $credential=Get-GuestCredential $Guest $private
    Invoke-Command -VMName $Guest.name -Credential $credential -ArgumentList $Guest.role -ScriptBlock {
        param($role)
        $name=$role.ToUpperInvariant()+'-FirstTurn'
        for($i=0;$i -lt 120;$i++){
            $ready=Get-Process 'Hermes Agent' -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0
            if($ready){break}
            Start-Sleep 3
        }
        if(!$ready){throw 'Waiting for a signed-in Hermes Desktop'}
        Start-Sleep 10
        $task=Get-ScheduledTaskInfo $name
        if($task.LastRunTime.Year -gt 2000){throw 'A first turn was already attempted. Inspect the guest before submitting again.'}
        Start-ScheduledTask -TaskName $name
    }
}
function Install-CleanMonitoring {
    $directory=Join-Path $root 'station\monitoring'
    $portable=$directory.Replace('\','/')
    foreach($file in (Get-ChildItem -LiteralPath $directory -Recurse -File -Include *.yml,*.yaml,*.ini,*.py)){
        if($file.Extension -notin '.yml','.yaml','.ini','.py'){continue}
        $text=[IO.File]::ReadAllText($file.FullName)
        if($text.Contains('C:/tools/swarm-grafana')){
            $text=$text.Replace('C:/tools/swarm-grafana',$portable).Replace("http://$(Get-SiteAddress $cfg):3311/grafana/","https://$(Get-SiteAddress $cfg):24400/grafana/")
            [IO.File]::WriteAllText($file.FullName,$text)
        }
    }
    & python.exe "$directory\download.py"
    if($LASTEXITCODE){throw 'Grafana or Prometheus download failed'}
    & "$directory\install.ps1"
    Invoke-WSL @('systemctl','enable','--now','station-collector.service')
    for($i=0;$i -lt 60;$i++){
        try {
            $result=Invoke-RestMethod http://localhost:3311/grafana/api/health -TimeoutSec 3
            if($result.database -eq 'ok'){return}
        }catch{}
        Start-Sleep 2
    }
    throw 'Grafana is not healthy'
}
