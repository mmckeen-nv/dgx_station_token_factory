$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__' -or (Get-Process -Id $PID).SessionId -eq 0){throw 'Expected CFD worker desktop'}
& C:\CFD\Set-GuestDisplay.ps1 -Guest CFD
& C:\CFD\Start-CfdObserver.ps1
$dir=Join-Path $env:LOCALAPPDATA 'hermes'
New-Item $dir -ItemType Directory -Force|Out-Null
$utf8=New-Object Text.UTF8Encoding($false)
$config=@'
_config_version: 50
model:
  provider: custom
  default: station-auto
  base_url: http://__DGX_CFD_GATEWAY__:39118/v1
  api_key: "${OPENAI_API_KEY}"
  context_length: 131072
agent:
  max_turns: 0
approvals:
  mode: "off"
loops:
  max_ticks: 0
terminal:
  cwd: C:/Users/__DGX_CFD_USER__/Documents/CFD
'@
if(!(Test-Path "$dir\config.yaml")){[IO.File]::WriteAllText("$dir\config.yaml",$config,$utf8)}
$key=[IO.File]::ReadAllText('C:\ProgramData\CFD-Worker\guest-token').Trim()
# A native heartbeat must be able to retry once local inference recovers.
# Keep the individual request timeouts and retry limits.
[IO.File]::WriteAllText("$dir\.env","OPENAI_API_KEY=$key`nHERMES_STREAM_STALE_GIVEUP=0`n",$utf8)
$m=Invoke-RestMethod http://__DGX_CFD_GATEWAY__:39118/v1/models -Headers @{Authorization="Bearer $key"} -TimeoutSec 10
if($m.data.id -notcontains 'station-auto'){throw 'Model discovery failed'}
$pkg=Get-AppxPackage NousResearch.HermesBundled
if(!$pkg){
    Add-AppxPackage -Path C:\CFD\media\HermesStable.msixbundle
    $pkg=Get-AppxPackage NousResearch.HermesBundled
}
if(!$pkg -or $pkg.Architecture -ne 'Arm64' -or $pkg.Publisher -notmatch 'CN=Nous Research Inc\.'){throw 'Expected signed ARM64 Hermes Desktop'}
$id=@((Get-AppxPackageManifest $pkg).Package.Applications.Application)[0].Id
Start-Process explorer.exe ("shell:AppsFolder\"+$pkg.PackageFamilyName+'!'+$id)
