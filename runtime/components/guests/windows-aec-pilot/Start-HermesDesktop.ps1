# Run in the AEC worker's interactive Windows session.
[CmdletBinding()]
param([switch]$Install)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:COMPUTERNAME -ne '__DGX_AEC_COMPUTER__' -or $env:USERNAME -ne '__DGX_AEC_USER__' -or (Get-Process -Id $PID).SessionId -eq 0) {
    throw 'The __DGX_AEC_USER__ interactive guest session is required.'
}
$logDir = Join-Path $env:LOCALAPPDATA 'AEC\desktop'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$log = Join-Path $logDir 'startup.log'
try {
    $name = 'NousResearch.HermesBundled'
    $pkg = Get-AppxPackage -Name $name
    if (!$pkg -and $Install) {
        $media = 'C:\AEC\HermesStable.msixbundle'
        if ((Get-FileHash -Algorithm SHA256 $media).Hash -ne '45FAA4E1846096F8D68A3F76E2FC70F505C9DF596D86C1190811A2E64BB148E4') {
            throw 'The Hermes Desktop package differs from the Nous stable release manifest.'
        }
        Add-AppxPackage -Path $media -ErrorAction Stop
        $pkg = Get-AppxPackage -Name $name
    }
    if (!$pkg -or $pkg.Architecture -ne 'Arm64' -or $pkg.Publisher -notmatch 'CN=Nous Research Inc\.') {
        throw 'The Nous Research ARM64 desktop package is required.'
    }
    $settings = Join-Path $env:LOCALAPPDATA 'hermes'
    New-Item -ItemType Directory -Path $settings -Force | Out-Null
    $conf = Join-Path $settings 'config.yaml'
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $modelConfig = @'
_config_version: 50
model:
  provider: custom
  default: station-auto
  base_url: http://__DGX_AEC_GATEWAY__:39108/v1
  api_key: "${OPENAI_API_KEY}"
  context_length: 131072
agent:
  max_turns: 0
approvals:
  mode: "off"
terminal:
  cwd: C:/Users/__DGX_AEC_USER__/Documents/AEC
'@
    if (!(Test-Path $conf)) {
        [IO.File]::WriteAllText($conf,$modelConfig,$utf8)
    }
    $key = [IO.File]::ReadAllText('C:\ProgramData\AEC-Worker\guest-token').Trim()
    if (!$key) { throw 'Guest broker credential missing.' }
    $secretPath = Join-Path $settings '.env'
    if (!(Test-Path $secretPath)) {
        [IO.File]::WriteAllText($secretPath, "OPENAI_API_KEY=$key`n", $utf8)
    }
    $manifest = Get-AppxPackageManifest $pkg
    $appId = @($manifest.Package.Applications.Application)[0].Id
    Start-Process 'explorer.exe' -ArgumentList ("shell:AppsFolder\" + $pkg.PackageFamilyName + '!' + $appId)
    Add-Content $log "$(Get-Date -Format o) Launched $name $($pkg.Version) $($pkg.Architecture) for $env:USERNAME"
} catch {
    Add-Content $log "$(Get-Date -Format o) $($_.Exception.Message)"
    exit 1
}
