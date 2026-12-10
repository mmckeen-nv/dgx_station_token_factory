# Apply the read-only render copy to just the factory VM, preserving the existing viewer and worker.
$ErrorActionPreference='Stop'
$state='C:/Swarm/state'
try{
 $c=Get-Content "$state/control.json" -Raw|ConvertFrom-Json
 $instance=Get-Content "$state/instance.json" -Raw|ConvertFrom-Json
 if($instance.id -ne 'windows-01' -or !$c.enabled -or $c.human_control){exit 0}
 $dst='C:/Swarm/factory-floor.html'
 $next=$dst+'.next'
 if(Test-Path $dst){(Get-Item $dst).IsReadOnly=$false}
 [IO.File]::WriteAllBytes($next,[IO.File]::ReadAllBytes("$PSScriptRoot/factory-floor.html"))
 $py=Get-ChildItem ($env:LOCALAPPDATA+'/hermes/tools') -Filter python.exe -Recurse|Where-Object{$_.FullName -match 'python-'}|Select-Object -First 1 -ExpandProperty FullName
 if(!$py){throw 'Factory worker Python unavailable'}
 & $py -c "from pathlib import Path; Path('C:/Swarm/factory-floor.html.next').replace('C:/Swarm/factory-floor.html')"
 if($LASTEXITCODE -ne 0){throw 'Atomic factory renderer replacement failed'}
 $expected=(Get-FileHash $dst).Hash
 $tool='C:/Swarm/tools/automotive-validator'
 if(Test-Path "$PSScriptRoot/inspect_floor.py"){[IO.File]::WriteAllBytes("$tool/inspect_floor.py",[IO.File]::ReadAllBytes("$PSScriptRoot/inspect_floor.py"))}
 $actual=Invoke-WebRequest 'http://__DGX_LOOPBACK__:8765/factory-floor' -UseBasicParsing -TimeoutSec 15
 if($actual.StatusCode -ne 200){throw 'Factory viewer failed to serve updated HTML'}
 $stream=$actual.RawContentStream; $stream.Position=0
 $hash=[Security.Cryptography.SHA256]::Create()
 try{$served=[BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','')}finally{$hash.Dispose()}
 if($served -cne $expected){throw 'Served factory view differs from staged file'}
 $edge=@(Get-Process msedge -ErrorAction SilentlyContinue|Where-Object{$_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match 'Factory Planning'})
 if($edge.Count -ne 1){throw 'Exactly one visible factory Edge window is required'}
 $shell=New-Object -ComObject WScript.Shell
 if(!$shell.AppActivate($edge[0].Id)){throw 'Could not activate the native factory browser'}
 Start-Sleep -Milliseconds 350
 $shell.SendKeys('^r')
 Start-Sleep -Seconds 4
 $image=& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$tool/capture_factory.ps1"
 if($LASTEXITCODE -ne 0){throw 'Native dashboard screenshot failed'}
 $live=& $py "$tool/inspect_floor.py"
 if($LASTEXITCODE -ne 0){throw 'Read-only factory feed unavailable'}
 $live=$live|ConvertFrom-Json
 @{sha256=$expected;layout=$live.layout;stations=$live.placements.Count;age=$live.snapshot_age_seconds;image=($image|ConvertFrom-Json)}|ConvertTo-Json -Depth 4|Set-Content "$state/native-render-access.json"
 $env:HERMES_HOME=Join-Path $env:LOCALAPPDATA 'hermes'
 $env:PATH=(Join-Path $env:HERMES_HOME 'bin')+';'+$env:PATH
 $doctor=(& hermes computer-use doctor --json 2>$null | Out-String)|ConvertFrom-Json
 @{overall=$doctor.overall;driver_version=$doctor.driver_version;checks=@($doctor.checks|ForEach-Object{@{name=$_.name;status=$_.status}})}|ConvertTo-Json -Depth 4|Set-Content "$state/native-computer-use-health.json"
}catch{($_.Exception.Message+' '+$_.ScriptStackTrace)|Set-Content "$state/native-render-access-error.txt"}
