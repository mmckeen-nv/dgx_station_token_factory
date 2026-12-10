# Run on the Station with the sibling windows-cfd-pilot sources available.
param([string]$CfdSource = (Join-Path (Split-Path $PSScriptRoot) 'windows-cfd-pilot'))
$ErrorActionPreference='Stop'
foreach ($k in @('AEC','CFD')) {
    $vm = if ($k -eq 'AEC') {'__DGX_AEC_VM__'} else {'__DGX_CFD_VM__'}
    $cred = if ($k -eq 'AEC') {'AecSetup'} else {'CfdSetup'}
    $kit = 'C:\'+$k
    $s = New-PSSession -VMName $vm -Credential (Import-Clixml "C:\tools\$($k.ToLower())-pilot\private\$cred.xml")
    try {
        $files = @('guest_cycle.py','Arrange-WorkDesktop.ps1','Update-GuestBrief.ps1')
        if ($k -eq 'AEC') { $files += 'close-old-house-views.py' }
        if ($k -eq 'CFD') { $files += @('cfd-cycle.sh','cfd-tools.sh','cfd-solve.cmd','cfd-show.cmd') }
        foreach ($file in $files) {
            Copy-Item "$PSScriptRoot\$file" -ToSession $s -Destination "$kit\$file" -Force
        }
        if ($k -eq 'CFD') {
            foreach($file in @('check_mesh.py','compare_pressure.py','solve_summary.py','Show-Pressure.ps1','Watch-CfdPresentation.ps1','tools.txt')) {
                Copy-Item "$CfdSource\$file" -ToSession $s -Destination "$kit\$file" -Force
                if ((Resolve-Path "$CfdSource\$file").Path -ne "C:\tools\cfd-pilot\$file") {
                    Copy-Item "$CfdSource\$file" -Destination "C:\tools\cfd-pilot\$file" -Force
                }
            }
        }
        Invoke-Command -Session $s -ArgumentList $k,$kit -ScriptBlock {
            param($kind,$dir)
            $user = "$env:COMPUTERNAME\$($kind.Substring(0,1))$($kind.Substring(1).ToLower())Worker"
            $py = if($kind -eq 'CFD'){ (Get-Content "$dir\pvpython-path.txt").Trim() } else { Join-Path $dir (Get-Content "$dir\hermes-runtime.json" -Raw|ConvertFrom-Json).interpreter }
            $cmd = '@echo off'+[Environment]::NewLine+'"'+$py+'" "'+$dir+'\guest_cycle.py"'+[Environment]::NewLine+'exit /b %errorlevel%'
            [IO.File]::WriteAllText("$dir\current-cycle.cmd",$cmd)
            $name="$kind-NativeWindowLayout"
            $action=New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File $dir\Arrange-WorkDesktop.ps1"
            $trigger=New-ScheduledTaskTrigger -AtLogOn -User $user
            $who=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
            $opts=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([timespan]::Zero) -MultipleInstances IgnoreNew
            Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $who -Settings $opts -Force|Out-Null
            Start-ScheduledTask $name
            if($kind -eq 'CFD'){
                $watch="$dir\Watch-CfdPresentation.ps1"
                $watchName='CFD-CurrentPresentation'
                $prior=Get-ScheduledTask $watchName -ErrorAction SilentlyContinue
                if($prior -and $prior.State -eq 'Running'){Stop-ScheduledTask $watchName}
                $old=@(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object {$_.SessionId -gt 0 -and $_.CommandLine -like "*-File*$watch*"})
                foreach($process in $old){Stop-Process -Id $process.ProcessId -ErrorAction SilentlyContinue}
                $action=New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File $watch"
                Register-ScheduledTask -TaskName $watchName -Action $action -Trigger $trigger -Principal $who -Settings $opts -Force|Out-Null
                Start-ScheduledTask $watchName
            }
            powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$dir\Update-GuestBrief.ps1"
            if($LASTEXITCODE){throw "Could not update $kind brief"}
        }
    } finally { Remove-PSSession $s }
}
$wslPath=(& wsl.exe -d Ubuntu-24.04 -u root -- wslpath -u $PSScriptRoot).Trim()
if($LASTEXITCODE -ne 0 -or !$wslPath){throw 'Cannot resolve the staged WSL path'}
$commands=@'
set -eu
src="$1"
cd __DGX_OPT_ROOT__
install -m 0644 "$src/desktop_turn.py" desktop_turn.py
test -e /etc/tokenfactory-cfd/tools.txt.pre-live-cycles || cp -p /etc/tokenfactory-cfd/tools.txt /etc/tokenfactory-cfd/tools.txt.pre-live-cycles
cat /mnt/c/tools/cfd-pilot/tools.txt > /etc/tokenfactory-cfd/tools.txt
for spec in aec_guest_broker.py:aec cfd_guest_gateway.py:cfd; do
  dst=${spec%:*}
  kind=${spec#*:}
  test -e "$dst.before-native-cycles" || cp -p "$dst" "$dst.before-native-cycles"
  python3 "$src/patch_gateway.py" "$dst" "$kind"
  python3 -m py_compile "$dst"
done
systemctl restart aec-guest-broker cfd-guest-broker
systemctl is-active aec-guest-broker cfd-guest-broker
'@
($commands -replace '\r','') | wsl.exe -d Ubuntu-24.04 -u root -- bash -s -- $wslPath
if($LASTEXITCODE){throw 'Guest gateway installation failed'}
