# Run on Windows Station as its Hyper-V operator.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
if($env:COMPUTERNAME -ne '__DGX_WINDOWS_COMPUTER__' -or (Get-VM __DGX_AEC_VM__).State -ne 'Running'){throw 'Unexpected host or guest state'}
$pilot=$PSScriptRoot
$bundle="$pilot\media\HermesStable.msixbundle"
if(!(Test-Path $bundle)){
    $url='https://hermes-assets.nousresearch.com/releases/tag/rc.3-v0.22.0/HermesBundled-2026.6864.2132.0-win.msixbundle'
    curl.exe --fail --location --silent --show-error --retry 3 --output "$bundle.download" $url
    if($LASTEXITCODE){throw 'Download of the stable Hermes Desktop release failed'}
    Move-Item -LiteralPath "$bundle.download" -Destination $bundle
}
if((Get-FileHash $bundle -Algorithm SHA256).Hash -ne '45faa4e1846096f8d68a3f76e2fc70f505c9df596d86c1190811a2e64bb148e4'){throw 'Stable bundle digest mismatch'}
$sig=Get-AuthenticodeSignature $bundle
Write-Output "Host bundle signature $($sig.Status) from $($sig.SignerCertificate.Subject)"
if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'CN=Nous Research Inc\.'){throw 'Unverified bundle'}
$serviceName='Guest Service Interface'
$wasEnabled=[bool](Get-VMIntegrationService __DGX_AEC_VM__ -Name $serviceName).Enabled
try{
    if(!$wasEnabled){Enable-VMIntegrationService __DGX_AEC_VM__ -Name $serviceName}
    for($attempt=0;$attempt -lt 5;$attempt++){
        try {Copy-VMFile __DGX_AEC_VM__ -SourcePath $bundle -DestinationPath 'C:\AEC\HermesStable.msixbundle' -FileSource Host -Force -ErrorAction Stop;break}
        catch{if($attempt -eq 4){throw};Start-Sleep 2}
    }
}finally {if(!$wasEnabled){Disable-VMIntegrationService __DGX_AEC_VM__ -Name $serviceName}}
$s=New-PSSession -VMName __DGX_AEC_VM__ -Credential (Import-Clixml "$pilot\private\AecSetup.xml")
try{
    Copy-Item -ToSession $s -LiteralPath "$pilot\Start-HermesDesktop.ps1" -Destination 'C:\AEC\Start-HermesDesktop.ps1' -Force
    Invoke-Command -Session $s {
        $acct=(Get-CimInstance Win32_ComputerSystem).UserName
        if($acct -ne '__DGX_AEC_COMPUTER__\__DGX_AEC_USER__'){throw 'Worker console unavailable'}
        $pr=New-ScheduledTaskPrincipal -UserId $acct -LogonType Interactive -RunLevel Limited
        $ac=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\AEC\Start-HermesDesktop.ps1 -Install'
        $tr=New-ScheduledTaskTrigger -AtLogon -User $acct
        $se=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 25)
        Register-ScheduledTask -TaskName AEC-HermesDesktop -Principal $pr -Action $ac -Trigger $tr -Settings $se -Force|Out-Null
        Start-ScheduledTask -TaskName AEC-HermesDesktop
        # Transfer the existing AEC role only after the signed Desktop package opens.
        $deadline=(Get-Date).AddMinutes(25)
        do {
            $desktop=Get-CimInstance Win32_Process -Filter "Name='Hermes Agent.exe'" | Where-Object {
                $_.SessionId -gt 0 -and $_.CommandLine -notmatch '--type=' -and
                $_.ExecutablePath -like '*\WindowsApps\NousResearch.HermesBundled_*\app\Hermes Agent.exe'
            }
            if(!$desktop){Start-Sleep -Seconds 3}
            if((Get-ScheduledTaskInfo AEC-HermesDesktop).LastTaskResult -eq 1){throw 'Desktop setup failed. See the worker desktop startup.log.'}
        } until($desktop -or (Get-Date) -gt $deadline)
        if(!$desktop){throw 'Hermes Desktop did not open in the worker session'}
        foreach($name in 'AEC-Hermes','AEC-HermesGateway'){
            $task=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
            if($task -and $task.Actions[0].Arguments -match 'C:\\AEC\\Start-Hermes\.ps1'){
                if($task.State -eq 'Running'){Stop-ScheduledTask -TaskName $name}
                Disable-ScheduledTask -TaskName $name | Out-Null
            }
        }
        Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
            $_.SessionId -in $desktop.SessionId -and $_.CommandLine -match 'C:\\AEC\\hermes-entry\.py'
        } | ForEach-Object {Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}
    }
}finally{Remove-PSSession $s}
