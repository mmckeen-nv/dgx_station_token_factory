# Run on the Station when the guest has completed first logon.
$ErrorActionPreference='Stop'
$vm=Get-VM __DGX_CFD_VM__
if($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__' -or $vm.State -ne 'Running'){throw 'Expected running CFD VM'}
$s=New-PSSession -VMId $vm.Id -Credential (Import-Clixml "$PSScriptRoot\private\CfdSetup.xml")
try{
    Invoke-Command -Session $s {
        if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__'){throw 'Wrong guest'}
        $acct=(Get-CimInstance Win32_ComputerSystem).UserName
        if($acct -ne '__DGX_CFD_COMPUTER__\__DGX_CFD_USER__'){throw 'Awaiting the initial __DGX_CFD_USER__ desktop sign-in'}
        $answer=Join-Path $env:WINDIR 'Panther\unattend.xml'
        if(Test-Path -LiteralPath $answer){Remove-Item -LiteralPath $answer -Force}
        $d='C:\ProgramData\CFD-Worker'
        New-Item -Force -ItemType Directory $d|Out-Null
        icacls $d /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '__DGX_CFD_COMPUTER__\__DGX_CFD_USER__:(OI)(CI)RX'|Out-Null
        if($LASTEXITCODE){throw 'Could not protect guest key directory'}
    }
    Copy-Item -LiteralPath "$PSScriptRoot\private\guest-token" -ToSession $s -Destination C:\ProgramData\CFD-Worker\guest-token -Force
    Invoke-Command -Session $s {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\CFD\Install-CfdGuestTools.ps1
        if($LASTEXITCODE){throw 'Guest tool installation failed'}
    }
}finally{Remove-PSSession $s}
