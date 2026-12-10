function Write-HostedRoutes([string]$Path, $Provider) {
    $lines=@('schema_version = 1','[llm_clients.provider]','format = "openai_chat"',
             ('base_url = '+(ConvertTo-Json -Compress -InputObject ([string]$Provider.base_url))),
             'api_key_env = "TOKENFACTORY_PROVIDER_KEY"')
    foreach ($p in $Provider.routes.PSObject.Properties) {
        $slot=$p.Name
        if ($slot -notmatch '^[a-z_]+$') {throw 'Invalid target key'}
        $lines+=@("[targets.$slot]",('id = '+(ConvertTo-Json -Compress -InputObject ([string]$p.Value))),'llm_client = "provider"',
                  "[routes.$slot]",('id = "nvidia-cloud/'+$slot+'"'),'type = "passthrough"',('target = "'+$slot+'"'))
    }
    [IO.File]::WriteAllLines($path,[string[]]$lines,[Text.UTF8Encoding]::new($false))
}

# A native Switchyard listener for this deployment's authenticated provider.
# The local model listener keeps its release-owned endpoints and routing policy.
function Install-HostedSwitchyard($Root, $Provider, [string]$Key, [string]$Launcher) {
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent()
    $dir = Join-Path $Root 'hosted-switchyard'
    $null = New-Item -ItemType Directory -Force -Path $dir
    $acl = Get-Acl -LiteralPath $dir
    $acl.SetAccessRuleProtection($true,$false)
    $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new($owner.User,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $dir -AclObject $acl
    $listener = Get-NetTCPConnection -State Listen -LocalPort 18111 | Select-Object -First 1
    $exe = (Get-Process -Id $listener.OwningProcess).Path
    if ([IO.Path]::GetFileNameWithoutExtension($exe) -ne 'switchyard-server') {throw 'Expected the installed native Switchyard server on its local routing port'}
    $path=Join-Path $dir 'provider.toml'
    Write-HostedRoutes $path $Provider
    [IO.File]::WriteAllText((Join-Path $dir 'server.path'),$exe)
    (ConvertTo-SecureString $Key -AsPlainText -Force | ConvertFrom-SecureString) | Set-Content (Join-Path $dir 'provider.dpapi')
    Copy-Item -LiteralPath $Launcher -Destination (Join-Path $dir 'Start-Hosted.ps1') -Force
    $runner=Join-Path $dir 'Start-Hosted.ps1'
    & powershell.exe -NoProfile -File $runner -Check
    if ($LASTEXITCODE) {throw 'Switchyard rejected provider configuration'}
    $name='TokenFactory-HostedSwitchyard'
    $action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -File "'+$runner+'"')
    $old=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($old -and $old.Actions[0].Arguments -ne $action.Arguments) {throw 'Hosted Switchyard belongs to another installation'}
    if (-not $old) {
        if (Get-NetTCPConnection -State Listen -LocalPort 18113 -ErrorAction SilentlyContinue) {throw 'Hosted routing port is already occupied'}
        $principal=New-ScheduledTaskPrincipal -UserId $owner.Name -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $name -Principal $principal -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $owner.Name) | Out-Null
    }
    Start-ScheduledTask -TaskName $name
    foreach ($n in 1..30) {
        try { if ((Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:18113/health' -TimeoutSec 2).StatusCode -eq 200) {return} } catch {}
        Start-Sleep 1
    }
    throw 'Hosted Switchyard did not become ready'
}
