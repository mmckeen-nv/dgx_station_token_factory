$ErrorActionPreference='Stop'
try{
 $s='C:/Swarm/state';$c=Get-Content "$s/control.json" -Raw|ConvertFrom-Json
 $instance=Get-Content "$s/instance.json" -Raw|ConvertFrom-Json
 if($instance.id -ne 'windows-01' -or !$c.enabled -or $c.human_control){exit 0}
 $dst='C:/Swarm/tools/automotive-validator'
 foreach($name in @('capture_factory.ps1','inspect_floor.py','inspect_campus_image.py')){
  [IO.File]::WriteAllBytes("$dst/$name",[IO.File]::ReadAllBytes("$PSScriptRoot/$name"))
 }
 $py=Get-ChildItem ($env:LOCALAPPDATA+'/hermes/tools') -Filter python.exe -Recurse|Where-Object{$_.FullName -match 'python-'}|Select-Object -First 1 -ExpandProperty FullName
 if(!$py){throw 'Hermes Python unavailable'}
 $bin="$env:LOCALAPPDATA/hermes/bin";$python=$py.Replace('\','/')
 $nl=[char]10
 foreach($tool in @('factory-see','factory-inspect','factory-vision')){
   $cmd=if($tool -eq 'factory-see'){'exec powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File C:/Swarm/tools/automotive-validator/capture_factory.ps1'}elseif($tool -eq 'factory-vision'){'exec "'+$python+'" C:/Swarm/tools/automotive-validator/inspect_campus_image.py "$@"'}else{'exec "'+$python+'" C:/Swarm/tools/automotive-validator/inspect_floor.py "$@"'}
   [IO.File]::WriteAllText("$bin/$tool",([char]35+'!/usr/bin/env bash'+$nl+$cmd+$nl),(New-Object System.Text.UTF8Encoding($false)))
 }
 $shot=& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$dst/capture_factory.ps1"
 if($LASTEXITCODE -ne 0){throw ('Capture failed: '+($shot|Out-String))}
 $crop=& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$dst/capture_factory.ps1" -FloorOnly 2>&1
 if($LASTEXITCODE -ne 0){throw ('Native campus crop failed '+($crop|Out-String))}
 $crop|Set-Content "$s/factory-vision-crop-check.json"
 $info=& $py "$dst/inspect_floor.py" recv_raw
 if($LASTEXITCODE -ne 0){throw ('Inspection failed: '+($info|Out-String))}
 $info=$info|ConvertFrom-Json
 @{layout=$info.layout;age=$info.snapshot_age_seconds;raw_links=$info.links.Count;first_tile=$info.placements[0];image=($shot|ConvertFrom-Json)}|ConvertTo-Json -Depth 5|Set-Content "$s/visual-inspection-receipt.json"
}catch{($_.Exception.Message+' '+$_.ScriptStackTrace)|Set-Content C:/Swarm/state/factory-visual-install-error.txt}
