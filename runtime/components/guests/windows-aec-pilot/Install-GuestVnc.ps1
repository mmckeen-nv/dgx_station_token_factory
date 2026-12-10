# Run on the Station with the signed vendor MSI staged in media and the existing private directory.
[CmdletBinding()]
param([string]$VmName='__DGX_AEC_VM__',[string]$Computer='__DGX_AEC_COMPUTER__',[string]$GuestAddress='__DGX_AEC_ADDRESS__',[string]$StationAddress='__DGX_AEC_GATEWAY__',[string]$SetupUser='AecSetup',[string]$Installer=(Join-Path $PSScriptRoot 'media\tightvnc-2.8.90-gpl-setup-64bit.msi'))
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$vm = Get-VM -Name $VmName
if ($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__' -or $vm.State -ne 'Running') { throw 'Expected the running AEC pilot' }
$msi = $Installer
$sha = '9693cb4cdc2e7e482e8e3f5890415b57ef87de3369fa5c337db516218a1170ce'
$signature = Get-AuthenticodeSignature $msi
if ((Get-FileHash $msi).Hash -ne $sha -or $signature.Status -ne 'Valid' -or
    $signature.SignerCertificate.Thumbprint -ne '90513AC184484A36A6461CB7B834B68761761006') { throw 'Unexpected TightVNC installer or signer' }

$private = Join-Path $PSScriptRoot 'private'
$fileTemplate = Join-Path $private "$SetupUser.xml"
$credential = Import-Clixml $fileTemplate
function New-VncPassword {
    $chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
    $bytes = New-Object byte[] 8
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
    -join ($bytes | ForEach-Object { $chars[$_ -band 63] })
}
function Get-VncPassword($role) {
    $path = Join-Path $private "vnc-$role"
    if (!(Test-Path -LiteralPath $path)) {
        $temp = Join-Path $private ([Guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [IO.File]::WriteAllText($temp,(New-VncPassword),[Text.Encoding]::ASCII)
            Set-Acl $temp (Get-Acl $fileTemplate)
            [IO.File]::Move($temp,$path)
        } finally {
            if (Test-Path $temp) { Remove-Item $temp -Force }
        }
    }
    $value = [IO.File]::ReadAllText($path).Trim()
    if ($value -cnotmatch '^[A-Za-z0-9_-]{8}$') { throw "Unexpected existing VNC $role credential" }
    $value
}
function ConvertTo-TightVncPassword($password) {
    # The official 2.8.90 VncPassCrypt implementation uses bit-reversed DES key bytes.
    $des = [Security.Cryptography.DES]::Create()
    try {
        $des.Mode = [Security.Cryptography.CipherMode]::ECB
        $des.Padding = [Security.Cryptography.PaddingMode]::None
        $des.Key = [byte[]](232,74,214,96,196,114,26,224)
        $encoder = $des.CreateEncryptor()
        try { ,$encoder.TransformFinalBlock([Text.Encoding]::ASCII.GetBytes($password),0,8) } finally { $encoder.Dispose() }
    } finally { $des.Dispose() }
}
$control = Get-VncPassword 'control'
$view = Get-VncPassword 'view'
if ($control -ceq $view) { throw 'The control and view credentials must differ' }
# Only the vendor-format binary credentials travel through PowerShell Direct.
$settings = @{
    Password = (ConvertTo-TightVncPassword $control)
    PasswordViewOnly = (ConvertTo-TightVncPassword $view)
    ControlPassword = (ConvertTo-TightVncPassword (New-VncPassword))
}
$session = New-PSSession -VMId $vm.Id -Credential $credential
try {
    $guestMsi = Invoke-Command -Session $session -ArgumentList $Computer,$GuestAddress -ScriptBlock {
        param($computer,$address)
        if ($env:COMPUTERNAME -ne $computer) { throw 'Unexpected guest' }
        $nic = @(Get-NetAdapter | Where-Object Status -eq Up)
        $ip = Get-NetIPAddress -IPAddress $address -AddressFamily IPv4
        if ($nic.Count -ne 1 -or $ip.InterfaceIndex -ne $nic[0].ifIndex -or $ip.PrefixLength -ne 30) { throw 'Unexpected guest network' }
        Join-Path $env:windir 'Temp\aec-tightvnc-2.8.90.msi'
    }
    Copy-Item -ToSession $session -LiteralPath $msi -Destination $guestMsi -Force
    Invoke-Command -Session $session -ArgumentList $guestMsi,$sha,$settings,$GuestAddress,$StationAddress -ScriptBlock {
        param($msi,$sha,$passwords,$address,$station)
        $ErrorActionPreference = 'Stop'
        if ((Get-FileHash $msi).Hash -ne $sha) { throw 'Guest installer digest mismatch' }
        $exe = Join-Path $env:ProgramFiles 'TightVNC\tvnserver.exe'
        if (!(Test-Path $exe)) {
            $arguments = @(
                "/i `"$msi`" /qn /norestart REBOOT=ReallySuppress ADDLOCAL=Server",
                'SERVER_REGISTER_AS_SERVICE=1 SERVER_ADD_FIREWALL_EXCEPTION=0 VIEWER_ADD_FIREWALL_EXCEPTION=0 SERVER_ALLOW_SAS=0',
                'SET_ACCEPTRFBCONNECTIONS=1 VALUE_OF_ACCEPTRFBCONNECTIONS=0 SET_ACCEPTHTTPCONNECTIONS=1 VALUE_OF_ACCEPTHTTPCONNECTIONS=0',
                'SET_RUNCONTROLINTERFACE=1 VALUE_OF_RUNCONTROLINTERFACE=0 SET_ENABLEFILETRANSFERS=1 VALUE_OF_ENABLEFILETRANSFERS=0'
            ) -join ' '
            $result = Start-Process msiexec.exe -ArgumentList $arguments -Wait -PassThru
            if ($result.ExitCode -notin 0,3010 -or !(Test-Path $exe)) { throw "TightVNC install returned $($result.ExitCode)" }
        } elseif ((Get-Item $exe).VersionInfo.ProductVersion -notmatch '^2[.,] *8[.,] *90([.,]|$)') {
            throw 'Unexpected existing TightVNC version'
        }
        $key = 'HKLM:\SOFTWARE\TightVNC\Server'
        if (!(Test-Path $key)) { New-Item $key -Force | Out-Null }
        $acl = New-Object Security.AccessControl.RegistrySecurity
        $acl.SetAccessRuleProtection($true,$false)
        foreach ($sid in 'S-1-5-18','S-1-5-32-544') {
            $identity = [Security.Principal.SecurityIdentifier]::new($sid)
            $rule = [Security.AccessControl.RegistryAccessRule]::new($identity,'FullControl','ContainerInherit','None','Allow')
            $acl.AddAccessRule($rule)
        }
        Set-Acl -LiteralPath $key -AclObject $acl
        foreach ($entry in $passwords.GetEnumerator()) {
            New-ItemProperty $key -Name $entry.Key -Value ([byte[]]$entry.Value) -PropertyType Binary -Force | Out-Null
        }
        $config = @{
            AcceptRfbConnections=1; RfbPort=5900; UseVncAuthentication=1; UseControlAuthentication=1;
            RepeatControlAuthentication=1; RunControlInterface=0; AcceptHttpConnections=0; EnableFileTransfers=0;
            UseMirrorDriver=0; UseD3D=[int]($env:COMPUTERNAME -ne '__DGX_AEC_COMPUTER__'); PollingInterval=30; LogLevel=0; AllowLoopback=0; LoopbackOnly=0;
            AlwaysShared=1; NeverShared=0; DisconnectAction=0; RemoveWallpaper=0; GrabTransparentWindows=1; ConnectToRdp=0
        }
        foreach ($entry in $config.GetEnumerator()) {
            New-ItemProperty $key -Name $entry.Key -Value $entry.Value -PropertyType DWord -Force | Out-Null
        }
        $allowed = '{0}-{0}:0,__DGX_ANY_ADDRESS__-__DGX_BROADCAST__:1' -f $station
        New-ItemProperty $key -Name IpAccessControl -Value $allowed -PropertyType String -Force | Out-Null
        $network = Get-NetIPAddress -IPAddress $address -AddressFamily IPv4
        $ruleName = if($env:COMPUTERNAME -eq '__DGX_AEC_COMPUTER__'){'AEC-Private-TightVNC'}else{'CFD-Private-TightVNC'}
        if (!(Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue)) {
            New-NetFirewallRule -Name $ruleName -DisplayName 'TightVNC from Station private link' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5900 -LocalAddress $address -RemoteAddress $station -InterfaceAlias $network.InterfaceAlias -Program $exe -Profile Any | Out-Null
        }
        $service = Get-Service -Name tvnserver
        if ($service.Status -eq 'Running') { Restart-Service tvnserver } else { Start-Service tvnserver }
        [pscustomobject]@{Server=(Get-Item $exe).VersionInfo.ProductVersion;Service=(Get-Service tvnserver).Status.ToString();Guest=$env:COMPUTERNAME;Station=$station;Port=5900;DesktopDuplication=[bool]$config.UseD3D;PollingMs=30}
    }
} finally { Remove-PSSession $session }
