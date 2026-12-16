# Helpers for generalized, licensed Windows guest media.
function Get-SiteAddress($Config) {
    $uri=[uri]$Config.url
    if ($uri.Scheme -ne 'http' -or $uri.Port -ne 3110 -or $uri.HostNameType -ne 'IPv4' -or
        $uri.IsLoopback -or $uri.UserInfo -or $uri.PathAndQuery -ne '/' -or $uri.Fragment) {
        throw 'Use this Station LAN IPv4 overview URL on port 3110'
    }
    return $uri.Host
}
function Test-SiteOwner($Config) {
    $address=Get-SiteAddress $Config
    $nic=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $address -ErrorAction Stop
    if (!$nic -or $nic.InterfaceAlias -match '^vEthernet \(WSL') {throw 'Dashboard IP must belong to this Station LAN adapter'}
    $inputs=if($Config.cleanBuild){@($Config.wslImage,$Config.windowsIso)}else{@($Config.wslImage,$Config.hostSetup)+@($Config.guests | ForEach-Object {$_.image})}
    foreach ($file in $inputs) {
        if ($file.sha256 -notmatch '^[A-Fa-f0-9]{64}$' -or $file.sha256 -match '^0+$' -or
            ![IO.Path]::IsPathRooted($file.path) -or !(Test-Path -LiteralPath $file.path -PathType Leaf)) {
            throw "Missing verified site media: $($file.path)"
        }
    }
    if (@($Config.guests.switch|Sort-Object -Unique).Count -ne 2) {throw 'AEC and CFD require separate internal switches'}
}
function Protect-SiteDirectory($Path) {
    $acl=Get-Acl -LiteralPath $Path
    $acl.SetAccessRuleProtection($true,$false)
    foreach ($who in @([Security.Principal.WindowsIdentity]::GetCurrent().User,
                        [Security.Principal.SecurityIdentifier]::new('S-1-5-18'),
                        [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))) {
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($who,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}
function Get-GuestCredential($Guest,$Directory) {
    $path=Join-Path $Directory ($Guest.role+'.xml')
    $credential=$null
    if(Test-Path $path) {
        try {$credential=Import-Clixml -LiteralPath $path} catch {$credential=$null}
    }
    if ($credential) {
        try {
            $check=Invoke-Command -VMName $Guest.name -Credential $credential -ScriptBlock {$env:COMPUTERNAME} -ErrorAction Stop
            if ($check) {return $credential}
        } catch {Write-Host "Re-enroll $($Guest.name) on this host."}
    }
    $credential=Get-Credential -Message "PowerShell Direct account for $($Guest.name) on this Station"
    if (!$credential) {throw 'Guest identity required'}
    $check=Invoke-Command -VMName $Guest.name -Credential $credential -ScriptBlock {$env:COMPUTERNAME} -ErrorAction Stop
    if (!$check){throw 'Guest did not confirm identity'}
    $credential|Export-Clixml -LiteralPath $path
    return $credential
}
function Test-DesktopReceipt($Receipt,[long]$Since,$Role) {
    if (!$Receipt -or !$Receipt.interactive -or !$Receipt.terminal -or !$Receipt.finished -or
        $Receipt.at -lt $Since -or !$Receipt.cycle.completed -or $Receipt.cycle.completed -lt $Since -or
        $Receipt.cycle.evidence.at -lt $Since -or $Receipt.cycle.id -notmatch '^run-[0-9a-f]{12}$') {return $false}
    $e=$Receipt.cycle.evidence
    if ($Role -eq 'aec') {return [bool]($e.document -and $e.reopenReceipt -and $e.measurementReceipt)}
    return [bool]($Role -eq 'cfd' -and $e.comparison -and $e.baseline -and $e.candidate -and $e.baseline -ne $e.candidate)
}
function Wait-DesktopEvidence($Config,$Directory,[long]$Since) {
    $pending=@{}
    foreach($g in $Config.guests) {$pending[$g.role]=Get-GuestCredential $g $Directory}
    $duration=if($Config.verify_minutes){[int]$Config.verify_minutes}else{90}
    $end=[DateTime]::UtcNow.AddMinutes($duration)
    while ($pending.Count -and [DateTime]::UtcNow -lt $end) {
        foreach($g in $Config.guests) {
            if (!$pending.ContainsKey($g.role)){continue}
            $row=Invoke-Command -VMName $g.name -Credential $pending[$g.role] -ArgumentList $g.role,$Since -ScriptBlock {
                param($role,$start)
                $kind=$role.ToUpperInvariant()
                $app=if($kind -eq 'AEC'){'FreeCAD'}else{'paraview'}
                $sessions=@(Get-Process $app -ErrorAction SilentlyContinue|Where-Object SessionId -gt 0|ForEach-Object {$_.SessionId})
                $shell=Get-Process 'Hermes Agent','Hermes' -ErrorAction SilentlyContinue|Where-Object {$_.SessionId -in $sessions}|Select-Object -First 1
                if(!$shell){return}
                $proc=Get-CimInstance Win32_Process -Filter "ProcessId=$($shell.Id)"
                $sid=(Invoke-CimMethod -InputObject $proc -MethodName GetOwnerSid).Sid
                $homeDir=(Get-CimInstance Win32_UserProfile -Filter "SID='$sid'").LocalPath
                if(!$homeDir){return}
                $path="$homeDir\Documents\$kind\live-cycles\current.json"
                $log="$homeDir\AppData\Local\Hermes\logs\agent.log"
                if(!(Test-Path $path) -or !(Test-Path $log)){return}
                $cycle=Get-Content -Raw $path|ConvertFrom-Json
                $from=[DateTimeOffset]::FromUnixTimeSeconds($start).LocalDateTime.ToString('yyyy-MM-dd HH:mm:ss')
                $calls=@{};$ends=@{};$done=$null
                foreach($line in Get-Content $log -Tail 20000){
                    if($line -lt $from -or $line -match 'background_review' -or $line -notmatch '^\d{4}-.+?\[(\d{8}_\d{6}_\w+)\]'){continue}
                    $id=$Matches[1]
                    if($line -match 'tui prompt accepted:'){$calls[$id]=0;$ends[$id]=$false}
                    if($line -match 'tool terminal completed'){$calls[$id]++}
                    if($line -match 'Turn ended: reason=text_response'){$ends[$id]=$true}
                    if($line -match 'tui turn finished:.*status=complete\b.*error_retained=False'){
                        if($ends[$id] -and $calls[$id]){
                            $at=([DateTimeOffset][datetime]::ParseExact($line.Substring(0,19),'yyyy-MM-dd HH:mm:ss',$null)).ToUnixTimeSeconds()
                            if ($cycle.completed -and [math]::Abs($cycle.completed-$at) -le 5){
                                $done=[pscustomobject]@{interactive=$true;cycle=$cycle;finished=$true;terminal=$calls[$id];at=$at}
                            }
                        }
                        $calls[$id]=0;$ends[$id]=$false
                    }
                }
                $done
            }
            if(Test-DesktopReceipt $row $Since $g.role) {
                $pending.Remove($g.role)
                [pscustomobject]@{role=$g.role;cycle=$row.cycle.id;completed=$row.at;tools=$row.terminal} |
                    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Directory ($g.role+'.receipt.json'))
            }
        }
        if ($pending.Count){Start-Sleep -Seconds 20}
    }
    if($pending.Count){throw "No fresh signed-in desktop evidence for $($pending.Keys -join ', ')"}
}

# A new distro inherits its owner's .wslconfig. Never stop a running distro to change it.
function Get-MediumProfile([string]$Text) {
    $sections=[regex]::Matches($Text,'(?im)^[ \t]*\[experimental\][ \t]*\r?$')
    $settings=[regex]::Matches($Text,'(?im)^[ \t]*memoryPageSize[ \t]*=.*$')
    if($sections.Count -gt 1 -or $settings.Count -gt 1){throw 'Ambiguous WSL page profile'}
    if($settings.Count){
        $setting=$settings[0]
        $section=[regex]::Matches($Text.Substring(0,$setting.Index),'(?im)^[ \t]*\[[^\]]+\]')
        if(!$section.Count -or $section[$section.Count-1].Value.Trim() -ne '[experimental]'){throw 'Expected memoryPageSize under [experimental]'}
        if($setting.Value.Trim() -match '^memoryPageSize\s*=\s*medium\s*$'){return $Text}
        throw 'Existing WSL page profile differs. Set memoryPageSize=medium under [experimental] before installing.'
    }
    $crlf=[Environment]::NewLine
    if(!$sections.Count){return $Text+$crlf+'[experimental]'+$crlf+'memoryPageSize=medium'+$crlf}
    $at=$sections[0].Index
    return $Text.Remove($at,$sections[0].Length).Insert($at,'[experimental]'+$crlf+'memoryPageSize=medium')
}
function Initialize-StationWSL($Config) {
    $path=Join-Path $env:USERPROFILE '.wslconfig'
    $original=if(Test-Path -LiteralPath $path){[IO.File]::ReadAllText($path)}else{''}
    $profileText=Get-MediumProfile $original
    $media=$Config.wslInstaller
    $required=if($media){[version]$media.version}else{[version]'0.0'}
    $rows=(& wsl.exe --version 2>$null) -replace "\x00",""
    $current=if($LASTEXITCODE -eq 0 -and $rows -and @($rows)[0] -match '(\d+\.\d+\.\d+\.\d+)'){[version]$Matches[1]}else{[version]'0.0'}
    if($current -eq [version]'0.0' -and !$media){throw 'WSL version unavailable. Supply the pinned ARM64 wslInstaller media.'}
    if($current -lt $required -or $original -cne $profileText){
        $up=@(& wsl.exe --list --running --quiet | ForEach-Object {($_ -replace "\x00","").Trim()}|Where-Object {$_})
        if($current -gt [version]'0.0' -and ($LASTEXITCODE -ne 0 -or $up.Count)){throw 'WSL is in use. Installer will not change the WSL runtime or page profile.'}
    }
    if($current -lt $required){
        if($media.path -notmatch '\.msi$' -or (Get-FileHash -LiteralPath $media.path).Hash -ne $media.sha256){throw 'Expected a pinned Windows ARM WSL MSI'}
        $msi=Start-Process -FilePath "$env:WINDIR\System32\msiexec.exe" -ArgumentList ('/i "'+$media.path+'" /qn /norestart SKIPMSIX=1') -PassThru -Wait
        if($msi.ExitCode -eq 3010){throw 'WSL requires a restart. Reopen the same installer after restart.'}
        if($msi.ExitCode){throw "WSL installer failed with exit $($msi.ExitCode)"}
        $rows=(& wsl.exe --version) -replace "\x00",""
        if($LASTEXITCODE -or @($rows)[0] -notmatch '(\d+\.\d+\.\d+\.\d+)' -or [version]$Matches[1] -lt $required){throw 'WSL upgrade not active'}
    }
    if($original -cne $profileText){
        $tmp=$path+'.'+[guid]::NewGuid().ToString('N')
        [IO.File]::WriteAllText($tmp,$profileText,[Text.UTF8Encoding]::new($false))
        try {
            if(Test-Path $path){
                if([IO.File]::ReadAllText($path) -cne $original){throw 'WSL config changed during setup'}
                [IO.File]::Replace($tmp,$path,($path+'.prior-'+[guid]::NewGuid().ToString('N')))
            } else {[IO.File]::Move($tmp,$path)}
        } finally {if(Test-Path $tmp){Remove-Item -LiteralPath $tmp}}
    }
}

# Optional, checksum-pinned task XML supplied by the site. Preserve service identities.
function Get-StationTaskXml([xml]$Template,[string]$Sid) {
    $principal=@($Template.SelectNodes("//*[local-name()='Principals']/*[local-name()='Principal']/*[local-name()='UserId']"))
    if($principal.Count -ne 1){throw 'Expected exactly one task user'}
    $previous=$principal[0].InnerText
    if($previous -match '^(S-1-5-(18|19|20)|((NT AUTHORITY)\\)?(SYSTEM|LOCAL ?SERVICE|NETWORK ?SERVICE))$'){
        return $Template.OuterXml
    }
    $kind=$Template.SelectSingleNode("//*[local-name()='Principal']/*[local-name()='LogonType']")
    if(!$kind -or $kind.InnerText -ne 'InteractiveToken'){throw 'Only interactive owner tasks and built-in services are supported'}
    $principal[0].InnerText=$Sid
    foreach($node in $Template.SelectNodes("//*[local-name()='LogonTrigger']/*[local-name()='UserId']")) {
        $node.InnerText=$Sid
    }
    return $Template.OuterXml
}
function Install-StationTask($Item,$Sid) {
    if($Item.name -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$'){throw 'Invalid site task name'}
    if((Get-FileHash -LiteralPath $Item.path).Hash -ne $Item.sha256){throw 'Task media changed'}
    $xml=Get-StationTaskXml ([xml][IO.File]::ReadAllText($Item.path)) $Sid
    if(Get-ScheduledTask -TaskName $Item.name -ErrorAction SilentlyContinue){throw "Task already exists: $($Item.name)"}
    Register-ScheduledTask -TaskName $Item.name -Xml $xml | Out-Null
}
function Get-GuestNetwork($Guest) {
    if (!$Guest.gateway -and !$Guest.address){return}
    $gateway=[ipaddress]::Parse($Guest.gateway)
    $client=[ipaddress]::Parse($Guest.address)
    $a=$gateway.GetAddressBytes()
    $b=$client.GetAddressBytes()
    if ($gateway.ToString() -notmatch '^(10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.)' -or
        $a.Length -ne 4 -or $b.Length -ne 4 -or ($a[0..2] -join '.') -ne ($b[0..2] -join '.') -or
        $a[3]%4 -ne 1 -or $b[3] -ne ($a[3]+1)) {throw 'Use the first and second usable private IPv4 addresses of a /30 for host and guest'}
    $aec=$Guest.role -eq 'aec'
    [pscustomobject]@{hostIP=$gateway.ToString();guestIP=$client.ToString();adapter="vEthernet ($($Guest.switch))";
        broker=$(if($aec){39108}else{39118});forward=$(if($aec){44311}else{44312})}
}
function Install-GuestRoutes($Guest,$Root) {
    $net=Get-GuestNetwork $Guest
    if(!$net){return}
    $nic=Get-NetAdapter -Name $net.adapter -ErrorAction Stop
    if((Get-VMSwitch -Name $Guest.switch).SwitchType -ne 'Internal'){throw 'Wrong guest network type'}
    $stamp=Join-Path $Root ('routes-'+$Guest.role+'.json')
    $fw='TokenFactory-Guest-'+$Guest.name
    $owned=Test-Path $stamp
    if(!$owned -and (Get-NetFirewallRule -Name $fw -ErrorAction SilentlyContinue)){throw "Existing guest rule $fw"}
    $ip=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $net.hostIP -ErrorAction SilentlyContinue
    if($ip -and (!$owned -or $ip.InterfaceIndex -ne $nic.ifIndex -or $ip.PrefixLength -ne 30)){throw 'Guest gateway is occupied'}
    $routes=@(@{addr=$net.hostIP;port=$net.broker;to='127.0.0.1';dst=$net.broker},
              @{addr='127.0.0.1';port=$net.forward;to=$net.guestIP;dst=9118})
    foreach($r in $routes){
        $found=Read-Proxy $r.addr $r.port
        if($found -and (!$owned -or $found -ne "$($r.to)/$($r.dst)")){throw 'Conflicting guest proxy'}
        if(!$found -and (Get-NetTCPConnection -State Listen -LocalPort $r.port -ErrorAction SilentlyContinue|Where-Object {$_.LocalAddress -in @($r.addr,'0.0.0.0','::')})){throw 'Guest listener already exists'}
    }
    if(!$owned){$net|ConvertTo-Json|Set-Content -LiteralPath $stamp}
    if(!$ip){New-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $net.hostIP -PrefixLength 30|Out-Null}
    foreach($r in $routes){
        if(Read-Proxy $r.addr $r.port){continue}
        & netsh.exe interface portproxy add v4tov4 "listenaddress=$($r.addr)" "listenport=$($r.port)" "connectaddress=$($r.to)" "connectport=$($r.dst)"|Out-Null
        if($LASTEXITCODE -or (Read-Proxy $r.addr $r.port) -ne "$($r.to)/$($r.dst)"){throw 'Guest proxy registration failed'}
    }
    if(!(Get-NetFirewallRule -Name $fw -ErrorAction SilentlyContinue)){
        New-NetFirewallRule -Name $fw -DisplayName $fw -Direction Inbound -Action Allow -InterfaceAlias $net.adapter -Protocol TCP -LocalPort $net.broker -LocalAddress $net.hostIP -RemoteAddress $net.guestIP|Out-Null
    }
}
