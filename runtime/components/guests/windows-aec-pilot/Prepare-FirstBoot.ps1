# Run once on the host before the guest's first boot. Operator approved OOBE terms.
param([ValidateSet('AEC','CFD')][string]$Guest='AEC',[switch]$AcceptGuestLicense)
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__') {throw 'Unexpected host'}
$root=$PSScriptRoot
$r=Get-Content "$root\disk.json" -Raw | ConvertFrom-Json
$computer=$Guest+'PILOT'
$prefix=$Guest.Substring(0,1)+$Guest.Substring(1).ToLowerInvariant()
$setup=$prefix+'Setup'
$user=$prefix+'Worker'
if($r.disk -ne "$root\$Guest-01.vhdx" -or $r.status -ne 'offline-image-applied'){throw 'Unexpected pilot disk'}
if($Guest -eq 'AEC'){
    $k=Get-Content "$root\kit.json" -Raw | ConvertFrom-Json
    if($k.stage -ne 'seeded-offline' -or (Get-VM -Name '__DGX_AEC_VM__' -ErrorAction SilentlyContinue)){throw 'Unexpected AEC provisioning state'}
}else{
    if(!$AcceptGuestLicense){throw 'CFD guest license acceptance required for unattended OOBE'}
    $vm=Get-VM __DGX_CFD_VM__
    if($vm.State -ne 'Off' -or (Get-VMHardDiskDrive -VM $vm)){throw 'CFD guest already has a disk or is running'}
}
$private=Join-Path $root 'private'
New-Item -ItemType Directory -Force $private | Out-Null
$id=[Security.Principal.WindowsIdentity]::GetCurrent()
icacls.exe $private /inheritance:r /grant:r ("*"+$id.User.Value+':(OI)(CI)F') '*S-1-5-18:(OI)(CI)F' | Out-Null
if($LASTEXITCODE){throw 'Unable to protect credential directory'}
function Get-PilotCredential($name){
    $path=Join-Path $private "$name.xml"
    if(Test-Path $path){return Import-Clixml $path}
    $bytes=New-Object byte[] 32
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try{$rng.GetBytes($bytes)}finally{$rng.Dispose()}
    $pwd=ConvertTo-SecureString ('Aa9!'+[Convert]::ToBase64String($bytes)) -AsPlainText -Force
    $cred=New-Object Management.Automation.PSCredential("$computer\$name",$pwd)
    $cred | Export-Clixml $path
    return $cred
}
$admin=Get-PilotCredential $setup
$worker=Get-PilotCredential $user
if((Get-DiskImage -ImagePath $r.disk).Attached){throw 'Guest disk in use'}
Mount-DiskImage -ImagePath $r.disk -Access ReadWrite | Out-Null
try {
    $disk=Get-DiskImage -ImagePath $r.disk | Get-Disk
    if($disk.IsBoot -or $disk.IsSystem -or $disk.Size -ne 96GB){throw 'Unexpected attached disk'}
    $vol=@($disk | Get-Partition | Get-Volume | Where-Object FileSystemLabel -eq "$Guest-Windows")
    if($vol.Count -ne 1 -or !$vol[0].DriveLetter){throw 'Guest Windows volume unavailable'}
    $os="$($vol[0].DriveLetter):"
    if($Guest -eq 'AEC'){
        $marker=Get-Content "$os\AEC\guest-kit.json" -Raw | ConvertFrom-Json
    if($marker.referenceSha256 -ne $k.referenceSha256){throw 'Guest identity mismatch'}
    }
    $panther="$os\Windows\Panther"
    New-Item -ItemType Directory -Force $panther | Out-Null
    $ap=$admin.GetNetworkCredential().Password
    $wp=$worker.GetNetworkCredential().Password
    $xml=@"
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
 <settings pass="specialize"><component name="Microsoft-Windows-Shell-Setup" processorArchitecture="arm64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS"><ComputerName>$computer</ComputerName></component></settings>
 <settings pass="oobeSystem">
 <component name="Microsoft-Windows-International-Core" processorArchitecture="arm64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS"><InputLocale>en-US</InputLocale><SystemLocale>en-US</SystemLocale><UILanguage>en-US</UILanguage><UserLocale>en-US</UserLocale></component>
 <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="arm64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
 <OOBE><HideEULAPage>true</HideEULAPage><HideOnlineAccountScreens>true</HideOnlineAccountScreens><HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE><ProtectYourPC>3</ProtectYourPC></OOBE>
 <UserAccounts><LocalAccounts>
 <LocalAccount wcm:action="add"><Name>$setup</Name><Group>Administrators</Group><Password><Value>$ap</Value><PlainText>true</PlainText></Password></LocalAccount>
 <LocalAccount wcm:action="add"><Name>$user</Name><Group>Users</Group><Password><Value>$wp</Value><PlainText>true</PlainText></Password></LocalAccount>
 </LocalAccounts></UserAccounts>
 <AutoLogon><Enabled>true</Enabled><Username>$user</Username><LogonCount>1</LogonCount><Password><Value>$wp</Value><PlainText>true</PlainText></Password></AutoLogon>
 </component></settings>
</unattend>
"@
    $path="$panther\unattend.xml"
    [void]([xml]$xml)
    [IO.File]::WriteAllText($path,$xml,(New-Object Text.UTF8Encoding($false)))
    icacls.exe $path /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
    if($LASTEXITCODE){throw 'Unable to secure answer file'}
}finally{Dismount-DiskImage -ImagePath $r.disk | Out-Null}
Write-Output "First-boot configuration prepared for $computer."
