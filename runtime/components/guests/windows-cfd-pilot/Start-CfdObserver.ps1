param([switch]$Verify)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__'){throw 'Expected the CFD worker desktop'}
$python=[IO.File]::ReadAllText('C:\CFD\pvpython-path.txt').Trim()
$argsForObserver='C:\CFD\observe_guest.py'
if($Verify){$argsForObserver+=' --verify'}
Start-Process $python -ArgumentList $argsForObserver -WindowStyle Hidden
Start-Process powershell.exe -ArgumentList '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\CFD\Watch-CfdPresentation.ps1' -WindowStyle Hidden
