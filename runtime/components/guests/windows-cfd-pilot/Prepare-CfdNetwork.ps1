$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$adapter=Get-NetAdapter -Name 'vEthernet (__DGX_CFD_SWITCH__)'
$ip='__DGX_CFD_GATEWAY__'
$inUse=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip -ErrorAction SilentlyContinue
if($inUse -and $inUse.InterfaceIndex -ne $adapter.ifIndex){throw 'CFD address already in use'}
if(!$inUse){New-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $ip -PrefixLength 30 | Out-Null}
$private=Join-Path $root 'private'
New-Item -ItemType Directory -Path $private -Force | Out-Null
$id=[security.principal.windowsidentity]::GetCurrent()
icacls $private /inheritance:r /grant:r ("*"+$id.User.Value+':(OI)(CI)F') '*S-1-5-18:(OI)(CI)F' | Out-Null
if($LASTEXITCODE){throw 'Failed to restrict credential directory'}
if(!(Test-Path "$private\guest-token")){
    $b=New-Object byte[] 48
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try{$rng.GetBytes($b)}finally{$rng.Dispose()}
    [IO.File]::WriteAllText("$private\guest-token",[Convert]::ToBase64String($b))
}
$rule=Get-NetFirewallRule -Name CFD-Gateway -ErrorAction SilentlyContinue
if(!$rule){New-NetFirewallRule -Name CFD-Gateway -DisplayName 'CFD guest inference' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 39118 -RemoteAddress __DGX_CFD_ADDRESS__ -LocalAddress $ip -InterfaceAlias $adapter.Name | Out-Null}
$deadline=(Get-Date).AddSeconds(20)
do {
    $addr=Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $ip -ErrorAction SilentlyContinue
    if($addr.AddressState -eq 'Preferred'){break}
    Start-Sleep -Milliseconds 250
}while((Get-Date) -lt $deadline)
if($addr.AddressState -ne 'Preferred'){throw 'CFD switch address unavailable'}
netsh interface portproxy add v4tov4 listenaddress=$ip listenport=39118 connectaddress=__DGX_LOOPBACK__ connectport=39118
if($LASTEXITCODE){throw 'CFD port forwarding failed'}
