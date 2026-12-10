function Read-PrivateValue([string]$Prompt) {
    $secure=Read-Host $Prompt -AsSecureString
    try { return [Net.NetworkCredential]::new('', $secure).Password } finally { $secure.Dispose() }
}
function Read-Choice([string]$Prompt,[string]$Default,[string[]]$Allowed) {
    do {
        $answer=Read-Host "$Prompt [$Default]"
        if (-not $answer) {return $Default}
        if ($Allowed -ccontains $answer) {return $answer}
        Write-Host ("Choose one of " + ($Allowed -join ', '))
    } while ($true)
}
function Read-FleetOptions {
    Write-Host 'Windows ARM default: GLM 5.3 Flash, existing Switchyard routing.'
    Write-Host 'Agent/Workload customization is not available in this deployment. After deployment leverage your agent to change workloads OR change them manually.'
    $preset=Read-Choice 'Default or custom inference?' 'default' @('default','custom')
    $opts=@{preset=$preset}
    if ($preset -eq 'default') {
        $opts.api_key=Read-PrivateValue 'NVIDIA Inference Hub API key for external inference (Enter for local only)'
    } else {
        $opts.base_url=(Read-Host 'OpenAI-compatible provider API base URL including its API path').TrimEnd('/')
        $opts.api_key=Read-PrivateValue 'Provider API key'
        $opts.models=@((Read-Host 'Model IDs in preferred order, comma-separated (1-5)').Split(',') | ForEach-Object { $_.Trim() })
        $opts.policy=Read-Choice 'Provider for difficult work, also on local load, or before local models? escalation / overflow / provider-first' 'overflow' @('escalation','overflow','provider-first')
        $opts.balance=Read-Choice 'Within the provider pool use listed priority or spare capacity? priority / capacity' 'capacity' @('priority','capacity')
        foreach($pair in @('concurrency:8','context_tokens:131072','output_tokens:8192')) {
            $field,$default=$pair.Split(':')
            $value=Read-Host "Provider $field [$default]"
            $opts[$field]=if ($value) {[int]$value} else {[int]$default}
        }
    }
    Write-Host 'The default OpenShell Controller password is "password". Change it after deployment in the controller UI at /setup-account.'
    $password=Read-PrivateValue 'Controller password (Enter for password)'
    if (-not $password) {$password='password'}
    return @{inference=$opts;controller_password=$password}
}
function Test-FleetOptions($cfg) {
    $o=$cfg.inference
    if ($null -ne $o -and $o.preset -cnotin @('default','custom')) {throw 'Invalid inference preset'}
    if ($o.api_key -and $o.api_key -notmatch '^[!-~]+$') {throw 'Invalid provider key'}
    if ($o.preset -eq 'custom') {
        $uri=$null
        if (-not [Uri]::TryCreate($o.base_url,[UriKind]::Absolute,[ref]$uri) -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or ($uri.Scheme -ne 'https' -and -not ($uri.Scheme -eq 'http' -and $uri.IsLoopback))) {throw 'Invalid provider base URL'}
        if (-not $o.api_key -or $o.models -isnot [array] -or $o.models.Count -notin (1..5) -or @($o.models | Select-Object -Unique).Count -ne $o.models.Count) { throw 'Provide a key and one to five unique model IDs' }
        foreach ($id in $o.models) {if ($id -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,190}$') {throw 'Invalid model ID'}}
        if ($o.policy -cnotin @('escalation','overflow','provider-first') -or $o.balance -cnotin @('priority','capacity') -or $o.concurrency -notin (1..30) -or $o.output_tokens -lt 512 -or $o.context_tokens -le $o.output_tokens -or $o.context_tokens -gt 4194304) {throw 'Invalid provider routing limits'}
    }
    if ($null -ne $cfg.controller_password -and ($cfg.controller_password.Length -lt 8 -or $cfg.controller_password.Trim() -ne $cfg.controller_password -or $cfg.controller_password -match '[\x00-\x1f]')) {throw 'Invalid controller password'}
}
