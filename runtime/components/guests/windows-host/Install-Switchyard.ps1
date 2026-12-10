[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$InstallRoot,
    [Parameter(Mandatory)][string]$Config,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_.-]+$')][string]$TaskName
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($InstallRoot)
$configPath = (Resolve-Path -LiteralPath $Config).Path
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    throw "A scheduled task already uses $TaskName"
}
if (Get-NetTCPConnection -State Listen -LocalPort 18111 -ErrorAction SilentlyContinue) {
    throw 'The routing port is already in use'
}
if (Test-Path -LiteralPath $root) { throw 'Choose a new router installation directory' }
$version = '0.3.0'
& cargo install --locked --version "=$version" --root $root switchyard-server
if ($LASTEXITCODE) {throw 'Switchyard build failed'}
$exe = Join-Path $root 'bin\switchyard-server.exe'
& $exe --config $configPath --dry-run
if ($LASTEXITCODE) {throw 'Switchyard rejected the configuration'}
$log = Join-Path $root 'routing.jsonl'
$action = New-ScheduledTaskAction -Execute $exe -Argument ('--config "{0}" --host __DGX_LOOPBACK__ --port 18111 --routing-log-file "{1}"' -f $configPath,$log)
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Principal $principal -Trigger $trigger -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $TaskName
foreach ($attempt in 1..30) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing 'http://__DGX_LOOPBACK__:18111/health' -TimeoutSec 2
        if ($r.StatusCode -eq 200) {Write-Output "Switchyard $version is ready"; return}
    } catch { Start-Sleep -Seconds 1 }
}
throw "Switchyard did not become healthy. Inspect scheduled task $TaskName."
