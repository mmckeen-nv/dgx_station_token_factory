[CmdletBinding()]
param([string]$Site, [switch]$Plan, [switch]$Configure, [string]$StageRuntime, [string]$Distro, [switch]$Isolated, [switch]$CheckBenchmarkReady, [switch]$SelfTest)
$ErrorActionPreference = 'Stop'
$lockFile=Join-Path $PSScriptRoot 'release-lock.json'
$release=Get-Content -Raw -LiteralPath $lockFile | ConvertFrom-Json
if($release.platform -ne 'windows' -or $release.schema -ne 1){throw 'Wrong release'}
foreach($entry in $release.files.PSObject.Properties) {
    $item=Join-Path $PSScriptRoot $entry.Name
    if(!(Test-Path -LiteralPath $item -PathType Leaf) -or (Get-FileHash -LiteralPath $item -Algorithm SHA256).Hash -ne $entry.Value) {
        throw "Mixed or missing release file: $($entry.Name). Extract the complete ZIP into a clean folder."
    }
}
[Console]::Error.WriteLine("Verified Windows release "+$release.release.Substring(0,16))
if ($SelfTest) {
    & (Join-Path $PSScriptRoot 'checks\windows_driver.ps1')
    & (Join-Path $PSScriptRoot 'checks\windows_enrollment.ps1')
    & (Join-Path $PSScriptRoot 'checks\clean_windows.ps1')
    return
}
. (Join-Path $PSScriptRoot 'Windows-Driver.ps1')
if ($CheckBenchmarkReady) {
    if ($Site -or $Plan -or $Configure -or $StageRuntime -or $Distro -or $Isolated) { throw 'Use -CheckBenchmarkReady by itself.' }
    $report = Get-GB300DriverReport
    Show-GB300DriverReport $report
    if (-not $report.ready) { throw 'Benchmark check failed. Active MCDM is required on the GB300.' }
    return
}
if ($StageRuntime) {
    if ($Distro -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]*$') {throw 'Supply the WSL distribution name with -Distro'}
    if ($Isolated.IsPresent -eq [bool]$Site) {throw 'Choose -Isolated or supply a private runtime profile with -Site'}
    function ConvertTo-WslPath([string]$Path) {
        $result = & wsl.exe -d $Distro --exec wslpath -a $Path
        if ($LASTEXITCODE -ne 0) {throw "Cannot map path into WSL: $Path"}
        return ($result | Select-Object -Last 1).Trim()
    }
    $script = ConvertTo-WslPath (Join-Path $PSScriptRoot 'runtime\materialize.py')
    [string[]]$opts = if ($Isolated) { @('--isolated') } else { @('--site',(ConvertTo-WslPath (Resolve-Path -LiteralPath $Site).Path)) }
    & wsl.exe -d $Distro --exec python3 $script windows $StageRuntime @opts
    exit $LASTEXITCODE
}
$personal = Join-Path $env:LOCALAPPDATA 'DGXTokenFactory\site.windows.json'
$adjacent = Join-Path $PSScriptRoot 'site.windows.json'
if ($Configure -or (-not $Plan -and -not $Site -and -not (Test-Path $personal) -and -not (Test-Path $adjacent))) {
    if ($Site) {throw 'Configure writes the per-user profile. Use -Site to deploy an existing profile.'}
    if (Test-Path $personal) {throw "Edit your existing site profile at $personal"}
    Show-GB300DriverReport (Get-GB300DriverReport)
    $mode = Read-Host 'Deployment mode [fleet] (Enter for a clean installation, or type rehearsal)'
    if (-not $mode) { $mode = 'fleet' }
    if ($mode -notin @('rehearsal','fleet')) {throw 'Expected rehearsal or fleet'}
    $template=$mode
    if($mode -eq 'fleet' -and (Read-Host 'Build from Ubuntu ARM64 rootfs and licensed Windows ARM64 ISO? [Y/n]') -notin @('n','no')){$template='clean'}
    $settings = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot "profiles\$template.windows.json") | ConvertFrom-Json
    function Read-Fields($obj, [string]$prefix) {
        foreach ($prop in $obj.PSObject.Properties) {
            $value = $prop.Value
            $key = $prop.Name
            if ($value -is [array]) {
                foreach ($item in $value) { Read-Fields $item ($prefix+$key+'.'+$item.role+'.') }
            } elseif ($value -is [pscustomobject]) {
                Read-Fields $value ($prefix+$key+'.')
            } elseif ($value -is [string] -and $key -notin @('mode','platform','role')) {
                $label = $prefix+$key
                $required = (-not $value -or $value -match '^0{64}$')
                if (-not $required) { $label += ' ['+$value+']' }
                $answer = Read-Host $label
                if ($answer) { $prop.Value = $answer }
                elseif ($required) { throw "Value required for $label" }
            }
        }
    }
    if ($mode -eq 'fleet') {
        . (Join-Path $PSScriptRoot 'Fleet-Options.ps1')
        $choices = Read-FleetOptions
    }
    Read-Fields $settings ''
    if ($mode -eq 'fleet') {
        $settings | Add-Member -NotePropertyName inference -NotePropertyValue $choices.inference
        $settings | Add-Member -NotePropertyName controller_password -NotePropertyValue $choices.controller_password
    }
    if ($mode -eq 'fleet') {
        if($settings.cleanBuild -and $choices.inference.api_key -and !$choices.inference.base_url){
            $origin=(Read-Host 'Inference Hub HTTPS origin without /v1').TrimEnd('/')
            if($origin -notmatch '^https://[A-Za-z0-9.-]+(:[0-9]+)?$'){throw 'Expected HTTPS origin'}
            $settings|Add-Member -NotePropertyName cloud_origin -NotePropertyValue $origin
        }
        Test-FleetOptions $settings
        . (Join-Path $PSScriptRoot 'Windows-Enrollment.ps1')
        $null=Get-SiteAddress $settings
        $msi=Read-Host 'Pinned ARM64 WSL MSI (Enter for preinstalled WSL)'
        if ($msi) {
            $media=@{path=$msi;sha256=(Read-Host 'Trusted MSI SHA-256');version=(Read-Host 'Minimum WSL version')}
            if($media.sha256 -notmatch '^[a-fA-F0-9]{64}$' -or !$media.version){throw 'Expected version and MSI digest'}
            $null=[version]$media.version
            $settings|Add-Member -NotePropertyName wslInstaller -NotePropertyValue $media
        }
        $ca=Read-Host 'Operator CA PEM path (Enter for system trust)'
        if ($ca) {$settings|Add-Member -NotePropertyName operator_ca -NotePropertyValue $ca}
    }
    [IO.Directory]::CreateDirectory((Split-Path $personal)) | Out-Null
    $privateTemp = $personal+'.'+[guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllBytes($privateTemp,[byte[]]@())
    try {
        $acl = Get-Acl -LiteralPath $privateTemp
        $acl.SetAccessRuleProtection($true,$false)
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($identity,'FullControl','Allow'))
        Set-Acl -LiteralPath $privateTemp -AclObject $acl
        $bytes = [Text.Encoding]::UTF8.GetBytes(($settings | ConvertTo-Json -Depth 12))
        [IO.File]::WriteAllBytes($privateTemp,$bytes)
        [IO.File]::Move($privateTemp,$personal)
    } finally { if(Test-Path -LiteralPath $privateTemp) {Remove-Item -LiteralPath $privateTemp} }
    Write-Host "Saved site profile to $personal"
    if ($Configure -or (Read-Host 'Run this saved deployment now? [Y/n]') -notin @('','y','yes')) {return}
    $Site=$personal
}
if (-not $Site) { if (Test-Path $adjacent) { $Site = $adjacent } else { $Site = $personal } }
if (-not (Test-Path -LiteralPath $Site -PathType Leaf)) {throw "Missing site profile: $Site"}
$Site = (Resolve-Path -LiteralPath $Site).Path
$config = Get-Content -LiteralPath $Site -Raw -Encoding UTF8 | ConvertFrom-Json
if ($config.schema -ne 1 -or $config.platform -ne 'windows') { throw 'Expected a schema 1 Windows profile' }
if ($config.mode -eq 'fleet') {
    & (Join-Path $PSScriptRoot 'Windows-Fleet.ps1') -Config $config -Site $Site -Plan:$Plan
    return
}
if ($config.mode -ne 'rehearsal') { throw 'Unknown deployment mode' }
if (-not $Plan) { Show-GB300DriverReport (Get-GB300DriverReport) }
$distro = [string]$config.distro
if ($distro -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]*$') { throw 'Invalid WSL distribution name' }
function Get-WslPath([string]$path) {
    $result = & wsl.exe -d $distro --exec wslpath -a $path
    if ($LASTEXITCODE -ne 0 -or -not $result) { throw "Cannot map path in $distro" }
    return ($result | Select-Object -Last 1).Trim()
}
$script = Get-WslPath (Join-Path $PSScriptRoot 'launch.py')
$profile = Get-WslPath $Site
$opts = @()
if ($Plan) { $opts += '--plan' }
& wsl.exe -d $distro --exec python3 $script windows $profile @opts
if ($LASTEXITCODE -ne 0) { throw "WSL deployment exited with $LASTEXITCODE" }
