# Run on the Station only after the pilot guest and its capture process are ready.
[CmdletBinding()]
param([Parameter(Mandatory)][PSCredential]$GuestCredential,
      [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_. -]+$')][string]$WorkerProfile)
$ErrorActionPreference='Stop'
if($WorkerProfile -in '.','..'){throw 'Invalid guest profile'}
$vm=Get-VM -Name '__DGX_AEC_VM__'
if($vm.State -ne 'Running'){throw 'Pilot is offline'}
$session=New-PSSession -VMId $vm.VMId -Credential $GuestCredential
$dir=Join-Path $PSScriptRoot 'live'
New-Item -ItemType Directory -Force $dir | Out-Null
$latest=Join-Path $dir 'desktop.jpg'
$temp=Join-Path $dir ('frame-'+$PID+'.tmp')
$frame="C:\Users\$WorkerProfile\AppData\Local\AEC\capture\desktop.jpg"
$last=0
try {
    while($session.State -eq 'Opened'){
        $stamp=Invoke-Command -Session $session -ScriptBlock {
            param($p)
            $f=Get-Item -LiteralPath $p -ErrorAction SilentlyContinue
            if($f -and (([DateTime]::UtcNow-$f.LastWriteTimeUtc).TotalSeconds -lt 5)){ $f.LastWriteTimeUtc.Ticks }
        } -ArgumentList $frame
        if($stamp -and $stamp -ne $last){
            Copy-Item -FromSession $session -LiteralPath $frame -Destination $temp -Force
            if([IO.File]::Exists($latest)){[IO.File]::Replace($temp,$latest,"$latest.previous"); [IO.File]::Delete("$latest.previous")}else{[IO.File]::Move($temp,$latest)}
            (Get-Item $latest).LastWriteTimeUtc=[DateTime]::UtcNow
            $last=$stamp
        }
        Start-Sleep -Milliseconds 600
    }
} finally {Remove-PSSession $session;Remove-Item -LiteralPath $temp -ErrorAction SilentlyContinue}
