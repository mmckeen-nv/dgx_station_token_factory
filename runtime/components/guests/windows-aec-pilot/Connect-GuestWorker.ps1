# Commission the standard worker's CAD toolchain on the pilot-only network.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$v=Get-VM -Name __DGX_AEC_VM__
if($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__' -or $v.State -ne 'Running'){throw 'Unexpected host or guest state'}
$s=New-PSSession -VMId $v.Id -Credential (Import-Clixml "$PSScriptRoot\private\AecSetup.xml")
try {
    if((Invoke-Command -Session $s {$env:COMPUTERNAME}) -ne '__DGX_AEC_COMPUTER__'){throw 'Wrong guest'}
    Invoke-Command -Session $s {
        $ErrorActionPreference='Stop'
        $nic=@(Get-NetAdapter | Where-Object Status -eq Up)
        if($nic.Count -ne 1){throw 'Expected a single private network interface'}
        if(!(Get-NetIPAddress -InterfaceIndex $nic[0].ifIndex -IPAddress __DGX_AEC_ADDRESS__ -ErrorAction SilentlyContinue)){
            New-NetIPAddress -InterfaceIndex $nic[0].ifIndex -IPAddress __DGX_AEC_ADDRESS__ -PrefixLength 30 | Out-Null
        }
        $dir='C:\ProgramData\AEC-Worker'
        New-Item -ItemType Directory -Force $dir | Out-Null
        icacls $dir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '__DGX_AEC_COMPUTER__\__DGX_AEC_USER__:(OI)(CI)RX' | Out-Null
        if($LASTEXITCODE){throw 'Failed to restrict broker credential'}
    }
    Copy-Item -ToSession $s "$PSScriptRoot\private\guest-token" 'C:\ProgramData\AEC-Worker\guest-token' -Force
    Copy-Item -ToSession $s "$PSScriptRoot\Start-Hermes.ps1" 'C:\AEC\Start-Hermes.ps1' -Force
    Copy-Item -ToSession $s "$PSScriptRoot\media\Git-arm64.exe" 'C:\AEC\Git-arm64.exe' -Force
    Invoke-Command -Session $s {
        $ErrorActionPreference='Stop'
        $h=@{Authorization=('Bearer '+[IO.File]::ReadAllText('C:\ProgramData\AEC-Worker\guest-token').Trim())}
        $m=Invoke-RestMethod http://__DGX_AEC_GATEWAY__:39108/v1/models -Headers $h -TimeoutSec 10
        if($m.data.id -notcontains 'station-auto'){throw 'Guest model discovery failed'}
        if(!(Test-Path 'C:\Program Files\Git\bin\bash.exe')){
            $pkg='C:\AEC\Git-arm64.exe'
            if((Get-FileHash $pkg).Hash -ne '6fe770b534a459d1158011e6ec0cd8390a3bcf44e542bee9e9a650310e111234'){throw 'Git ARM64 digest mismatch'}
            $p=Start-Process $pkg -ArgumentList '/VERYSILENT /NORESTART /SUPPRESSMSGBOXES /SP-' -Wait -PassThru
            if($p.ExitCode -ne 0 -or !(Test-Path 'C:\Program Files\Git\bin\bash.exe')){throw 'Git Bash unavailable for Hermes terminal'}
        }
        & 'C:\Program Files\Git\bin\bash.exe' -lc 'echo Guest-shell-ready'
        if($LASTEXITCODE){throw 'Guest shell check failed'}
    }
} finally {Remove-PSSession $s}
