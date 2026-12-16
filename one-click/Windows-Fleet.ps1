[CmdletBinding()]
param([Parameter(Mandatory)]$Config,[Parameter(Mandatory)][string]$Site,[switch]$Plan)
$ErrorActionPreference = 'Stop'
$cfg = $Config
. (Join-Path $PSScriptRoot 'Windows-Enrollment.ps1')
. (Join-Path $PSScriptRoot 'Station-Relay.ps1')
$minutes=if ($cfg.verify_minutes) {[int]$cfg.verify_minutes} else {90}
if ($minutes -lt 1 -or $minutes -gt 1440){throw 'Invalid verification period'}
$null=Get-SiteAddress $cfg
$root = [IO.Path]::GetFullPath($cfg.root)
$distro = [string]$cfg.distro
if ($distro -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,48}$' -or $root -eq [IO.Path]::GetPathRoot($root)) { throw 'Invalid installation root or distribution' }
if (@($cfg.guests).Count -ne 2 -or (@($cfg.guests.role | Sort-Object) -join ',') -ne 'aec,cfd') { throw 'Expected AEC and CFD Windows guests' }
if (@($cfg.guests.name | Select-Object -Unique).Count -ne 2) { throw 'Duplicate guest name' }
foreach ($g in $cfg.guests) {
    if ($g.name -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,48}$' -or $g.switch -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,48}$') { throw 'Invalid VM or switch name' }
    if ([int]$g.memoryGiB -lt 4 -or [int]$g.cpus -lt 1) { throw 'Invalid guest sizing' }
}
$networks=@(foreach($g in $cfg.guests){Get-GuestNetwork $g})
if($networks.Count -and ($networks.Count -ne 2 -or $networks[0].hostIP -eq $networks[1].hostIP)){throw 'Supply separate guest networks for both guests'}
$notice='Agent/Workload customization is not available in this deployment. After deployment leverage your agent to change workloads OR change them manually.'
if ($cfg.sandbox_agents -and $cfg.sandbox_agents -cne 'all') {throw $notice}
$selection='all'
$serviceRoot=if ($cfg.service_root) {[string]$cfg.service_root} else {'/srv/tokenfactory'}
if ($serviceRoot -notmatch '^/[a-zA-Z0-9/._-]+$' -or $serviceRoot.Split('/') -contains '..') {throw 'Invalid WSL service root'}
. (Join-Path $PSScriptRoot 'Fleet-Options.ps1')
Test-FleetOptions $cfg
$workerRoot = if ($cfg.worker_state_root) { [string]$cfg.worker_state_root } else { '/var/lib/tokenfactory' }
if ($workerRoot -notmatch '^/[a-zA-Z0-9/._-]+$' -or $workerRoot.Split('/') -contains '..') {throw 'Invalid WSL worker state root'}
$dataSource = if ($cfg.scientific_inputs) { [string]$cfg.scientific_inputs } else { 'public' }
if ($dataSource -cne 'public' -and ($dataSource -notmatch '^/[a-zA-Z0-9/._-]+$' -or $dataSource.Split('/') -contains '..')) {throw 'Use public or an absolute WSL data directory'}
$runtime = Join-Path $PSScriptRoot 'runtime'
if (-not (Test-Path $runtime)) { $runtime = Join-Path (Split-Path $PSScriptRoot) 'runtime' }
$assignments = Join-Path $runtime 'components/assignments'
$catalog = Get-Content -LiteralPath (Join-Path $assignments 'catalog.json') -Raw | ConvertFrom-Json
$eligible = @($catalog.PSObject.Properties | Where-Object { $_.Value.platforms.windows.owner -eq 'sandbox' } | ForEach-Object { $_.Name })
$workers = if ($selection -ceq 'all') { $eligible } else { @($selection.Split(',') | ForEach-Object { $_.Trim() }) }
if (@($workers | Where-Object { $eligible -cnotcontains $_ }).Count -or @($workers | Select-Object -Unique).Count -ne @($workers).Count) { throw 'Invalid or repeated Windows sandbox ID' }
. (Join-Path $PSScriptRoot 'Windows-Driver.ps1')
$phases = @('Verify media and ownership','Switch GB300 from TCC to MCDM if needed','Prepare WSL and Hyper-V','Import clean WSL distribution','Create AEC and CFD guests','Enroll native services and guest routes','Start local GLM, control services and workers','Verify fresh publications and desktop receipts')
if ($cfg.cleanBuild) {
    . (Join-Path $PSScriptRoot 'Clean-Windows.ps1')
    Test-CleanProfile $cfg
    $phases[3]='Import Ubuntu ARM64 and build the WSL worker runtime'
    $phases[4]='Apply licensed Windows ISO to new AEC and CFD disks and enroll native desktops'
}
if ($Plan) { [pscustomobject]@{platform='windows';root=$root;distro=$distro;steps=$phases;workers=@($workers);desktopRoles=@($cfg.guests.role);total=@($workers).Count+2;privateRelays=@(18114,18115);workloadPolicy=$notice;defaultModel="GLM 5.3 Flash";provider=$cfg.inference.models;policy=$cfg.inference.policy;driver=(Get-GB300DriverReport)} | ConvertTo-Json -Depth 5; return }
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run this launcher as administrator to provision the host' }
if ([Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITECTURE','Machine') -ne 'ARM64' -and $env:PROCESSOR_ARCHITECTURE -ne 'ARM64') { throw 'A Windows ARM64 Station is required' }
Test-SiteOwner $cfg
if($cfg.operator_ca -and !(Test-Path -LiteralPath $cfg.operator_ca -PathType Leaf)){throw 'Missing operator CA PEM'}
if($cfg.wslInstaller -and (!$cfg.wslInstaller.version -or $cfg.wslInstaller.path -notmatch '\.msi$')){throw 'Expected pinned WSL MSI and version'}
if($cfg.wslInstaller){$null=[version]$cfg.wslInstaller.version}
if(!(Get-Command python.exe -ErrorAction SilentlyContinue)){throw 'Install Python 3 on Windows for the operator HTTPS check'}
if ($cfg.cleanBuild) {
    Test-CleanInputs
    $resources=@($cfg.wslImage,$cfg.windowsIso)
} else {$resources = @($cfg.wslImage,$cfg.hostSetup) + @($cfg.guests | ForEach-Object { $_.image })}
if($cfg.taskTemplates){$resources+=@($cfg.taskTemplates)}
if($cfg.wslInstaller){$resources+=@($cfg.wslInstaller)}
foreach ($file in $resources) {
    if (-not [IO.Path]::IsPathRooted([string]$file.path) -or $file.sha256 -notmatch '^[a-fA-F0-9]{64}$') { throw 'Supply an absolute media path and trusted SHA-256' }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $file.path).Hash -ne $file.sha256) { throw "Media checksum failure: $($file.path)" }
}
$releaseHash=(Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $PSScriptRoot 'release-lock.json')).Hash
$signature = (Get-FileHash -Algorithm SHA256 -LiteralPath $Site).Hash + ':' + $releaseHash + ':' + $id.User.Value
$journalFile = Join-Path $root 'deployment.json'
if ((Test-Path $root) -and -not (Test-Path $journalFile)) { throw 'Select a fresh install root; existing unowned directory' }
if (-not (Test-Path $root)) {
    if (Get-NetTCPConnection -State Listen -LocalPort 3110 -ErrorAction SilentlyContinue) {throw 'Port 3110 already serves another deployment'}
    if (Get-NetTCPConnection -State Listen -LocalPort 18111,18113,18114,18115,24399,24400 -ErrorAction SilentlyContinue) {throw 'Existing Station services detected. Use rehearsal.'}
    if($cfg.cleanBuild){
        if(Get-NetTCPConnection -State Listen -LocalPort 3311,39091,39108,39109,39118,39119,44311,44312 -ErrorAction SilentlyContinue){throw 'Station guest or monitoring ports are in use'}
        if(Get-ScheduledTask -TaskName 'TokenFactory-Telemetry-*' -ErrorAction SilentlyContinue){throw 'Existing telemetry installation'}
    }
    New-Item -Path $root -ItemType Directory -ErrorAction Stop | Out-Null
    Protect-SiteDirectory $root
}
$lock = [IO.File]::Open((Join-Path $root 'install.lock'),'OpenOrCreate','ReadWrite','None')
try {
    $script:journal = if (Test-Path $journalFile) {Get-Content -Raw $journalFile | ConvertFrom-Json} else {[pscustomobject]@{profile=$signature;machine=$env:COMPUTERNAME;done=@()}}
    if ($journal.profile -ne $signature -or $journal.machine -ne $env:COMPUTERNAME) { throw 'Installation ownership mismatch' }
    function Save-Journal {
        $tmp=$journalFile+'.new'
        [IO.File]::WriteAllText($tmp,($script:journal | ConvertTo-Json -Depth 6))
        if ([IO.File]::Exists($journalFile)) {[IO.File]::Replace($tmp,$journalFile,($journalFile+'.previous'))} else {[IO.File]::Move($tmp,$journalFile)}
    }
    function Step([string]$name,[scriptblock]$operation) {
        if ($script:journal.done -contains $name) {return}
        Write-Host "Applying $name"
        & $operation
        $script:journal.done=@($script:journal.done)+$name
        Save-Journal
    }
    function Invoke-WSL([string[]]$Command) {
        & wsl.exe -d $distro -u root --exec @Command
        if ($LASTEXITCODE -ne 0) {throw "WSL step failed: $($Command[0])"}
    }
    Save-Journal
    # Recheck even on resume. A successful mode request can still be pending.
    $pending = @(Initialize-GB300Driver -Awaiting $journal.awaitingMcdm)
    $journal | Add-Member -NotePropertyName awaitingMcdm -NotePropertyValue $pending -Force
    Save-Journal
    $reboot = $pending.Count -gt 0
    foreach ($name in @('Microsoft-Hyper-V-All','Microsoft-Windows-Subsystem-Linux','VirtualMachinePlatform')) {
        $feature=Get-WindowsOptionalFeature -Online -FeatureName $name
        if ($feature.State -eq 'EnablePending') {$reboot=$true;continue}
        if ($feature.State -ne 'Enabled') {$r=Enable-WindowsOptionalFeature -Online -FeatureName $name -All -NoRestart; if ($r.RestartNeeded) {$reboot=$true}}
    }
    if ($pending.Count) {throw 'MCDM is scheduled for the GB300. Reboot Windows and reopen this installer with the same profile to verify activation and resume.'}
    if ($reboot) {throw 'Windows requires a reboot. After reboot, reopen this launcher with the same profile.'}
    Step 'import-wsl' {
        Initialize-StationWSL $cfg
        $distros=@(& wsl.exe --list --quiet | ForEach-Object { ($_ -replace "\x00","").Trim() })
        if ($distros -contains $distro) {throw "Refusing to adopt existing WSL distribution $distro"}
        & wsl.exe --import $distro (Join-Path $root 'wsl') $cfg.wslImage.path --version 2
        if ($LASTEXITCODE -ne 0) {throw 'WSL import failed'}
    }
    if($cfg.cleanBuild){
        Step 'dedicated-systemd' {
            Invoke-WSL @('sh','-ec','test ! -e /opt/tokenfactory && test ! -e /srv/tokenfactory && printf ''[boot]\nsystemd=true\n[user]\ndefault=root\n'' > /etc/wsl.conf')
            & wsl.exe --terminate $distro
            if($LASTEXITCODE){throw 'Cannot enable systemd in the owned distribution'}
        }
        Step 'clean-runtime' {Install-CleanWSL}
    }
    foreach ($g in $cfg.guests) {
        Step ("guest-"+$g.role) {
            $dir=Join-Path $root $g.name
            $disk=if($cfg.cleanBuild){Join-Path $dir ($g.role.ToUpperInvariant()+'-01.vhdx')}else{Join-Path $dir 'guest.vhdx'}
            $vm=Get-VM -Name $g.name -ErrorAction SilentlyContinue
            if ($vm) {
                $attached=@(Get-VMHardDiskDrive -VM $vm)
                if (@($attached).Count -ne 1 -or $attached[0].Path -ne $disk -or
                    $vm.Notes -ne ('Constellation '+$signature) -or $vm.State -ne 'Off') {
                    throw "Cannot resume configuration of VM $($g.name). Inspect ownership and state."
                }
            } else {
                $sw=Get-VMSwitch -Name $g.switch -ErrorAction SilentlyContinue
                if ($sw -and $sw.SwitchType -ne 'Internal') {throw 'Guest requires an internal switch'}
                if (-not $sw) {New-VMSwitch -Name $g.switch -SwitchType Internal | Out-Null}
                New-Item -ItemType Directory -Path $dir -Force | Out-Null
                if($cfg.cleanBuild){New-CleanDisk $g $dir}
                elseif (-not (Test-Path -LiteralPath $disk)) {
                    Copy-Item -LiteralPath $g.image.path -Destination ($disk+'.partial') -Force
                    if ((Get-FileHash -LiteralPath ($disk+'.partial')).Hash -ne $g.image.sha256) {throw 'Incomplete guest image copy'}
                    [IO.File]::Move(($disk+'.partial'),$disk)
                } elseif ((Get-FileHash -LiteralPath $disk).Hash -ne $g.image.sha256) {throw 'Existing staged disk differs from release'}
                $vm=New-VM -Name $g.name -Generation 2 -MemoryStartupBytes ([int64]$g.memoryGiB * 1GB) -VHDPath $disk -SwitchName $g.switch -Path $dir
                Set-VM -VM $vm -Notes ('Constellation '+$signature)
            }
            Set-VM -VM $vm -ProcessorCount ([int]$g.cpus) -AutomaticStartAction Start -AutomaticStopAction ShutDown -AutomaticCheckpointsEnabled $false
            Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftWindows
            if (-not (Get-VMSecurity -VM $vm).TpmEnabled) {
                Set-VMKeyProtector -VM $vm -NewLocalKeyProtector
                Enable-VMTPM -VM $vm
            }
        }
    }
    $opt=if($cfg.opt_root){[string]$cfg.opt_root}else{'/opt/tokenfactory'}
    $private=Join-Path $root 'private'
    if (!(Test-Path $private)){New-Item -ItemType Directory $private | Out-Null}
    Step 'station-code' {
        $scriptPath=(& wsl.exe -d $distro --exec wslpath -a (Join-Path $PSScriptRoot 'install_runtime.py')|Select-Object -Last 1).Trim()
        $profilePath=(& wsl.exe -d $distro --exec wslpath -a $Site |Select-Object -Last 1).Trim()
        $mount=(& wsl.exe -d $distro --exec wslpath -a $env:USERPROFILE|Select-Object -Last 1).Trim()
        $gpu=(Get-GB300DriverReport).gpus[0].uuid
        Invoke-WSL @('sh','-ec','test -x /usr/bin/curl && test -x /usr/sbin/ip && test $(cat /sys/module/page_reporting/parameters/page_reporting_order) = 9 || { echo Check-WSL-NAT-tools-and-medium-page-profile; exit 1; }')
        Invoke-WSL @('sh','-ec','! systemctl is-active --quiet tokenfactory-workers.service tokenfactory-model-broker.service')
        if(!$cfg.cleanBuild){Invoke-WSL @('python3',$scriptPath,'windows',$profilePath,$opt,$serviceRoot,$workerRoot,$mount,$gpu)}
    }
    foreach($g in $cfg.guests) {Step ('guest-network-'+$g.role) {Install-GuestRoutes $g $root}}
    foreach($task in $cfg.taskTemplates) {Step ('site-task-'+$task.name) {Install-StationTask $task $id.User.Value}}
    # Release-owned host integration enrolls this site's identities, Switchyard, guest desktop relays,
    # WSL boot task and authenticated LAN routes. Its hash is verified above on every invocation.
    Step 'host-enrollment' { if($cfg.cleanBuild){Install-CleanHost;return}; & powershell.exe -NoProfile -File $cfg.hostSetup.path -Site $Site -Action Install; if ($LASTEXITCODE -ne 0) {throw 'Host enrollment failed'} }
    foreach ($g in $cfg.guests) {
        $vm=Get-VM $g.name
        if ($vm.State -eq 'Off') {Start-VM $vm}
    }
    $helperWsl=& wsl.exe -d $distro --exec wslpath -a (Join-Path $PSScriptRoot 'enroll_fleet.py')
    if ($LASTEXITCODE) {throw 'Cannot map enrollment code'}
    $siteWsl=& wsl.exe -d $distro --exec wslpath -a $Site
    if ($LASTEXITCODE) {throw 'Cannot map private site profile'}
    $user=& wsl.exe -d $distro --exec id -un
    if ($LASTEXITCODE -or -not $user) {throw 'Cannot read the default WSL account'}
    if ($user.Trim() -eq 'root') {
        $user='tokenfactory-controller'
        & wsl.exe -d $distro -u root --exec id -u $user | Out-Null
        if ($LASTEXITCODE) {Invoke-WSL @('useradd','--system','--create-home','--user-group',$user)}
    }
    function Invoke-Enrollment([string]$Phase) {
        Invoke-WSL @('python3',$helperWsl.Trim(),'windows',$Phase,$siteWsl.Trim(),$serviceRoot,'--user',$user.Trim())
    }
    $cloud=[bool]$cfg.inference.api_key
    $relay=Join-Path $root 'Station-Relay.ps1'
    Step 'stage-relay' {Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Station-Relay.ps1') -Destination $relay}
    if((Get-FileHash -LiteralPath $relay).Hash -ne (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'Station-Relay.ps1')).Hash){throw 'Relay differs from verified release'}
    $metrics=[bool]$cfg.cleanBuild
    & $relay -Distro $distro -Hosted:$cloud -Monitoring:$metrics
    Install-RelayTask $root $distro $cloud $metrics
    if($cfg.cleanBuild){Step 'telemetry' {Install-CleanMonitoring}}
    Step 'model-mode' {Invoke-Enrollment 'model-mode'}
    Invoke-WSL @('systemctl','start','tokenfactory-glm.service')
    Invoke-Enrollment 'models'
    Step 'controller-provider-enrollment' {Invoke-Enrollment 'install'}
    if ($cfg.inference.api_key) {
        Step 'hosted-switchyard' {
            $transport=Invoke-Enrollment 'transport' | ConvertFrom-Json
            . (Join-Path $PSScriptRoot 'Hosted-Switchyard.ps1')
            Install-HostedSwitchyard $root $transport $cfg.inference.api_key (Join-Path $PSScriptRoot 'Start-Hosted.ps1')
        }
    }
    $probe=@('systemd-run','--quiet','--wait','--pipe','--collect','/usr/bin/python3',($serviceRoot+'/station_relay.py'))
    if ($cloud) {$probe+='--hosted'}
    Invoke-WSL $probe
    Step 'controller-login' {Invoke-Enrollment 'health'}
    Step 'route-canaries' {Invoke-Enrollment 'commission'}
    Step 'control' {Invoke-WSL @('systemctl','start','tokenfactory-model-broker.service','tokenfactory-catalog.service','tokenfactory-factory.service','tokenfactory-constellation.service','tokenfactory-native-ui.service')}
    Step 'workload-selection' {
        Invoke-WSL @('test','!','-e',($serviceRoot+'/state/PAUSE'))
        & wsl.exe -d $distro -u root --exec systemctl is-active --quiet tokenfactory-workers.service
        if ($LASTEXITCODE -eq 0) { throw 'Worker service must be offline during enrollment' }
        $helper = & wsl.exe -d $distro --exec wslpath -a (Join-Path $assignments 'workloads.py')
        if ($LASTEXITCODE -ne 0) {throw 'Cannot map the workload catalog'}
        Invoke-WSL @('python3',($helper | Select-Object -Last 1).Trim(),'windows','--install',$workerRoot,'--sandbox-agents',$selection,'--data-source',$dataSource)
    }
    $accessScript=Join-Path $PSScriptRoot 'verify_access.py'
    $access=@($accessScript,$cfg.url)
    $publications=$cfg.url
    if ($cfg.cleanBuild) {
        $access+=@('--redirect-overview')
        $publications='http://127.0.0.1:3110'
    }
    if ($cfg.operator_ca) {$access+=@('--certificate',$cfg.operator_ca)}
    & python.exe @access
    if ($LASTEXITCODE) {throw 'Station operator TLS or LAN access check failed'}
    $since=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    Step 'workers' {
        Invoke-WSL @('test','!','-e',($serviceRoot+'/state/PAUSE'))
        Invoke-WSL @('systemctl','start','tokenfactory-workers.service')
    }
    if($cfg.cleanBuild){
        Step 'guest-brokers' {
            Invoke-WSL @('systemctl','enable','--now','aec-guest-broker.service','cfd-guest-broker.service')
        }
        foreach($g in $cfg.guests){
            Step ('desktop-'+$g.role) {
                Write-Host "Complete Windows setup and licensing in VMConnect for $($g.name). Computer $($g.computer), signed-in local worker $($g.user). Use guest administrator credentials for PowerShell Direct."
                Install-DesktopPayload $g
            }
            Step ('viewer-'+$g.role) {Install-CleanViewer $g}
            Step ('first-turn-'+$g.role) {Start-CleanTurn $g}
        }
        Step 'autostart' {
            Invoke-WSL @('systemctl','enable','tokenfactory-glm.service','tokenfactory-model-broker.service','tokenfactory-catalog.service','tokenfactory-factory.service','tokenfactory-constellation.service','tokenfactory-native-ui.service','tokenfactory-workers.service','tokenfactory-publication-retention.timer')
        }
    }
    Wait-DesktopEvidence $cfg $private $since
    if(!$cfg.cleanBuild){
    & powershell.exe -NoProfile -File $cfg.hostSetup.path -Site $Site -Action VerifyDesktops
    if ($LASTEXITCODE -ne 0) {throw 'AEC/CFD native guest evidence missing'}
    }
    $verify = & wsl.exe -d $distro --exec wslpath -a (Join-Path $PSScriptRoot 'fleet_verify.py')
    if ($LASTEXITCODE -ne 0) {throw 'Cannot map fleet verifier'}
    Invoke-WSL @('python3',($verify | Select-Object -Last 1).Trim(),'windows',[string]$publications,'--sandbox-agents',$selection,'--minutes',[string]$minutes,'--report',($serviceRoot+'/state/installation-publications.json'))
} finally { $lock.Dispose() }
