$ErrorActionPreference='Stop'
$base=Split-Path $PSScriptRoot
foreach($p in Get-ChildItem -Path $base -Filter '*.ps1'){
    $errors=$null
    $null=[System.Management.Automation.Language.Parser]::ParseFile($p.FullName,[ref]$null,[ref]$errors)
    if ($errors.Count) {throw "$p $errors"}
}
. (Join-Path $base 'Station-Relay.ps1')
. (Join-Path $base 'Windows-Enrollment.ps1')
$nic='vEthernet (WSL (Hyper-V firewall))'
$gw=[ipaddress]::Parse('10.0.0.1').ToString()
$local=@(Get-RelayPlan $gw $nic $false)
$both=@(Get-RelayPlan $gw $nic $true)
if ($local.Count -ne 1 -or $both.Count -ne 2 -or ($both.listen -join ',') -ne '18114,18115' -or ($both.target -join ',') -ne '18111,18113') {throw 'Relay ports overlap'}
foreach($alias in 'Ethernet','Wi-Fi','vEthernet (Default Switch)') {
    $bad=$false
    try {Get-RelayPlan $gw $alias $true} catch {$bad=$true}
    if (!$bad) {throw 'Would bind a non-WSL adapter'}
}
$receipt=@{interactive=$true;terminal=3;finished=$true;at=12;cycle=@{id='run-aaaaaaaaaaaa';completed=12;evidence=@{at=11;candidate='a';baseline='b';comparison='image'}}}
if (!(Test-DesktopReceipt $receipt 10 'cfd') -or (Test-DesktopReceipt $receipt 13 'cfd') -or (Test-DesktopReceipt $receipt 10 'aec')){throw 'Desktop receipt gate failed'}
$receipt.cycle.evidence.baseline='a'
if (Test-DesktopReceipt $receipt 10 'cfd'){throw 'Accepted duplicate field'}
$receipt.cycle.evidence=@{at=11;document='house';reopenReceipt='a';measurementReceipt='b'}
if (!(Test-DesktopReceipt $receipt 10 'aec')){throw 'Rejected fresh house'}
$receipt.finished=$false
if (Test-DesktopReceipt $receipt 10 'aec'){throw 'Accepted unfinished turn'}
$sample=Get-Content -Raw (Join-Path $base 'profiles/fleet.windows.json')|ConvertFrom-Json
$sample.url='http://station.invalid:3110'
$bad=$false
try {Get-SiteAddress $sample} catch {$bad=$true}
if(!$bad){throw 'Expected LAN IPv4 address'}
$sample.url='http://192.0.2.1:3110'
$plan= & (Join-Path $base 'Windows-Fleet.ps1') -Site unused -Config $sample -Plan |ConvertFrom-Json
if ($plan.total -ne 30 -or $plan.workers.Count -ne 28 -or $plan.desktopRoles.Count -ne 2) {throw 'Invalid assignment count'}
Write-Output 'Plan, WSL isolation, hosted/local separation, signed-in desktop receipt checks passed'
$eol=[Environment]::NewLine
$baseText="[wsl2]"+$eol+"processors=24"+$eol
foreach($text in @('', $baseText, ($baseText+'[experimental]'+$eol+'other=true'))){
    $result=Get-MediumProfile $text
    if ($result -notmatch 'memoryPageSize=medium' -or (Get-MediumProfile $result) -cne $result) {throw 'WSL profile failed idempotence'}
    if($text -and $result -notmatch 'processors=24'){throw 'Lost WSL configuration'}
}
$bad=$false
try {Get-MediumProfile ('[experimental]'+$eol+'memoryPageSize=small')}catch{$bad=$true}
if(!$bad){throw 'Replaced an explicit custom page size'}
$template='<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task"><Principals><Principal><UserId>old</UserId><LogonType>InteractiveToken</LogonType></Principal></Principals><Triggers><LogonTrigger><UserId>user</UserId></LogonTrigger></Triggers></Task>'
if(([regex]::Matches((Get-StationTaskXml $template 'new'),'>new<')).Count -ne 2){throw 'Task owner and trigger must match'}
if((Get-StationTaskXml ($template.Replace('>old<','>S-1-5-19<')) 'new') -match '>new<'){throw 'Changed Local Service'}
$g=@{gateway='10.0.0.1';address='10.0.0.2';role='aec';switch='private'}
if((Get-GuestNetwork $g).broker -ne 39108){throw 'Unexpected AEC route'}
$g.address='10.0.1.2'
$bad=$false
try {Get-GuestNetwork $g}catch{$bad=$true}
if(!$bad){throw 'Accepted guest outside its private network'}
Write-Output 'WSL page profile, task identities and guest network checks passed'
