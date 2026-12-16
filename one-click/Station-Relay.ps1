# Dedicated WSL NAT listeners. Never expose either Windows router to the LAN.
[CmdletBinding()]
param([string]$Distro,[switch]$Hosted,[switch]$Inspect,[switch]$Watch,[switch]$Monitoring)
$ErrorActionPreference='Stop'
function Get-RelayPlan($Gateway,$Interface,[bool]$Cloud) {
    if ($Gateway -notmatch '^(10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.)' -or
        $Gateway -notmatch '^\d+\.\d+\.\d+\.\d+$' -or
        $Interface -notmatch '^vEthernet \(WSL(?: \(Hyper-V firewall\))?\)$') {throw 'Expected the private Windows WSL NAT adapter'}
    $null=[ipaddress]::Parse($Gateway)
    [pscustomobject]@{address=$Gateway;adapter=$Interface;listen=18114;target=18111}
    if ($Cloud) { [pscustomobject]@{address=$Gateway;adapter=$Interface;listen=18115;target=18113} }
}
function Read-RelayPlan {
    $routes=(& wsl.exe -d $Distro --exec /usr/sbin/ip -j -4 route show default) -join ''
    if ($LASTEXITCODE) {throw 'Cannot read WSL route'}
    $route=($routes | ConvertFrom-Json | Sort-Object metric | Select-Object -First 1)
    $ip=[string]$route.gateway
    if (!$ip) {throw 'WSL has no IPv4 default route'}
    $nic=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip
    Get-RelayPlan $ip $nic.InterfaceAlias $Hosted.IsPresent
    if ($Monitoring){[pscustomobject]@{address=$ip;adapter=$nic.InterfaceAlias;listen=18116;target=3311}}
}
function Read-Proxy([string]$Address,[int]$Port) {
    $key='HKLM:\SYSTEM\CurrentControlSet\Services\PortProxy\v4tov4\tcp'
    if(Test-Path $key){return (Get-Item $key).GetValue("$Address/$Port")}
}
function Set-PrivateRelay($entry) {
    $ip=$entry.address
    $port=$entry.listen
    $name="TokenFactory-WSL-$Distro-$port"
    $file=Join-Path $PSScriptRoot "$name.json"
    $old=if(Test-Path $file){Get-Content -Raw $file|ConvertFrom-Json}
    $target="127.0.0.1/$($entry.target)"
    $found=Read-Proxy $ip $port
    $rule=Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
    if ($rule -and !$old) {throw "Foreign firewall rule $name"}
    if ($found -and (!$old -or $old.address -ne $ip -or $found -ne $target)) {throw "Unowned relay on $ip port $port"}
    if (!$found -and (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalAddress -in @($ip,'0.0.0.0','::') })) {throw "Listener conflict on port $port"}
    if ($old -and $old.address -ne $ip) {
        $prev=Read-Proxy $old.address $port
        if ($prev -and $prev -ne $target) {throw "Prior relay changed ownership on $port"}
        if ($prev) {
            & netsh.exe interface portproxy delete v4tov4 "listenaddress=$($old.address)" "listenport=$port" | Out-Null
            if ($LASTEXITCODE) {throw 'Failed to retire previous WSL relay'}
        }
    }
    if ($found -and $rule -and $old.adapter -eq $entry.adapter) {return}
    $entry | ConvertTo-Json | Set-Content -LiteralPath $file -Encoding UTF8
    if (!$found) {
        & netsh.exe interface portproxy add v4tov4 "listenaddress=$ip" "listenport=$port" connectaddress=127.0.0.1 "connectport=$($entry.target)" | Out-Null
        if ($LASTEXITCODE -or (Read-Proxy $ip $port) -ne $target) {throw "Failed to register relay $port"}
    }
    if ($rule) {Remove-NetFirewallRule -Name $name}
    New-NetFirewallRule -Name $name -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -LocalAddress $ip -InterfaceAlias $entry.adapter -RemoteAddress LocalSubnet | Out-Null
}
function Install-RelayTask($Root,$Distribution,[bool]$Cloud,[bool]$Metrics=$false) {
    $path=Join-Path $Root 'Station-Relay.ps1'
    $name="TokenFactory-Relay-$Distribution"
    $opts='-NoProfile -NonInteractive -WindowStyle Hidden -File "'+$path+'" -Distro '+$Distribution+' -Watch'
    if($Cloud){$opts+=' -Hosted'}
    if($Metrics){$opts+=' -Monitoring'}
    $owner=[Security.Principal.WindowsIdentity]::GetCurrent().Name
    $task=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($task -and ($task.Actions[0].Arguments -ne $opts -or $task.Principal.UserId -ne $owner)) {throw "Task identity mismatch for $name"}
    if (!$task) {
        $action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $opts
        $trigger=New-ScheduledTaskTrigger -AtLogOn -User $owner
        $principal=New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Highest
        $settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        Register-ScheduledTask -TaskName $name -Principal $principal -Action $action -Trigger $trigger -Settings $settings | Out-Null
    }
    if ((Get-ScheduledTask -TaskName $name).State -ne 'Running') {Start-ScheduledTask -TaskName $name}
}
if ($MyInvocation.InvocationName -eq '.') {return}
if ($Distro -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,48}$') {throw 'Invalid WSL distro'}
if ($Inspect) {Read-RelayPlan;return}
do {
    try {
        # Never wake a distribution the operator stopped.
        $up=@(& wsl.exe --list --running --quiet | ForEach-Object {($_ -replace '\x00','').Trim()})
        if ($up -contains $Distro) {foreach ($entry in Read-RelayPlan){Set-PrivateRelay $entry}}
        elseif (!$Watch) {throw 'WSL must be running'}
    } catch {
        if (!$Watch) {throw}
        $_.Exception.Message | Set-Content (Join-Path $PSScriptRoot 'relay-error.txt')
    }
    if ($Watch) {Start-Sleep -Seconds 45}
} while ($Watch)
