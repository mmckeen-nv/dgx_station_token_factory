param([string]$ConfigPath,[string]$Work,[string]$StateDir)
$c=Get-Content $ConfigPath -Raw|ConvertFrom-Json;$headers=@{Authorization=('Bearer '+$c.token)};$seen=@{};$timer=[Diagnostics.Stopwatch]::StartNew();$lastStatus=-12;$runManifest=@{};$manifestId='';$lastManifest='';$out=Join-Path $Work 'deliverables\job-000000'
function PostJson($url,$body){Invoke-RestMethod -Uri $url -Headers $headers -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes(($body|ConvertTo-Json -Depth 8))) -TimeoutSec 30}
function TraceHeartbeat($value){[IO.File]::WriteAllText((Join-Path $StateDir 'heartbeat-stage.txt'),$value)}
[IO.File]::WriteAllText((Join-Path $StateDir 'current-publisher.json'),(@{version='current-first-v2';pid=$PID;at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}|ConvertTo-Json))
TraceHeartbeat 'starting'
while($true){
 try{
  $ctl=Invoke-RestMethod -Uri ($c.endpoint+'/api/control') -Headers $headers -TimeoutSec 15
  TraceHeartbeat 'control-received'
  $cp=Join-Path $StateDir 'control.json';$tmp=$cp+'.pending';[IO.File]::WriteAllText($tmp,($ctl|ConvertTo-Json));if(Test-Path $cp){[IO.File]::Replace($tmp,$cp,($cp+'.previous'),$true)}else{[IO.File]::Move($tmp,$cp)}
  TraceHeartbeat 'control-saved'
  if($timer.Elapsed.TotalSeconds-$lastStatus -ge 12){
   try{$s=Get-Content (Join-Path $StateDir 'worker.json') -Raw -ErrorAction Stop|ConvertFrom-Json}catch{$s=@{phase='prepared';running=$false;turn=0}}
   TraceHeartbeat 'listing-files'
   $files=@(Get-ChildItem $out -File -Recurse -ErrorAction SilentlyContinue)
   TraceHeartbeat ('listed-files-'+$files.Count)
   $body=@{phase=$s.phase;running=$s.running;turn=$s.turn;evidence_files=$files.Count;computer_name=$env:COMPUTERNAME;machine_guid=(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Cryptography').MachineGuid;last_artifact_at=0}
   if($files.Count){$body.last_artifact_at=[DateTimeOffset]::new(($files|Sort-Object LastWriteTimeUtc -Descending|Select-Object -First 1).LastWriteTimeUtc).ToUnixTimeSeconds()}
   try{$wp=Get-Content (Join-Path $StateDir 'window-policy.json') -Raw|ConvertFrom-Json;$body.window_count=$wp.open_windows;$body.window_limit=$wp.limit;$body.window_excess_protected=$wp.excess_protected}catch{}
   $body.reset_protocol=1
   try{$receipt=Get-Content (Join-Path $StateDir 'reset-complete.json') -Raw -ErrorAction Stop|ConvertFrom-Json;$body.reset_generation=$receipt.generation;$body.reset_at=$receipt.at;if($receipt.generation -ne $seenGeneration){$seen=@{};$seenGeneration=$receipt.generation}}catch{}
   try{$body.reset_error=[IO.File]::ReadAllText((Join-Path $StateDir 'reset-error.txt'))}catch{}
   TraceHeartbeat 'posting-status'
   PostJson ($c.endpoint+'/api/status') $body | Out-Null;$lastStatus=$timer.Elapsed.TotalSeconds
   # Fair changed-file queue: selecting the first 160 before filtering permanently
   # starved nested JS/JSON assets once a project grew beyond 160 files.
   $batchCount=0;$batchBytes=0
   $activeId=$null;$started=0
   try{$runState=Get-Content (Join-Path $StateDir 'worker-experiment.json') -Raw -ErrorAction Stop | ConvertFrom-Json;$activeId=$runState.id;$started=[double]$runState.started_at}catch{}
   if($activeId -ne $manifestId){$runManifest=@{};$manifestId=$activeId;$lastManifest=''}
   $pending=@(foreach($f in $files){
    if($f.Length -gt 8MB -or $f.Extension -notmatch '^\.(html|css|js|json|csv|svg|md|txt|py|stl|obj|ply|png|jpg|jpeg|gltf|glb)$'){continue}
    $rel=$f.FullName.Substring($out.Length+1).Replace('\','/')
    if($rel -match '^experiments/(run-[0-9a-f]{16})/' -and ($Matches[1] -ne $activeId -or $f.Name -eq 'first-turn.txt')){continue}
    if($seen[$f.FullName] -ne ($f.LastWriteTimeUtc.Ticks.ToString()+':'+$f.Length)){$f}
   })
   # Reserve eight slots for older dependencies while sending current output first.
   $oldest=@($pending | Sort-Object LastWriteTimeUtc,FullName | Select-Object -First 8)
   $newest=@($pending | Sort-Object @{Expression='LastWriteTimeUtc';Descending=$true},FullName | Select-Object -First 24)
   foreach($f in @($newest)+@($oldest)){
    if($f.Length -gt 8MB -or $f.Extension -notmatch '^\.(html|css|js|json|csv|svg|md|txt|py|stl|obj|ply|png|jpg|jpeg|gltf|glb)$'){continue}
    $key=$f.FullName;$stamp=$f.LastWriteTimeUtc.Ticks.ToString()+':'+$f.Length
    if($seen[$key] -eq $stamp){continue}
    if($batchCount -ge 32){break};if(($batchBytes+$f.Length) -gt 32MB){continue}
    $raw=[IO.File]::ReadAllBytes($f.FullName);$after=Get-Item $f.FullName
    if(($after.LastWriteTimeUtc.Ticks.ToString()+':'+$after.Length) -ne $stamp){continue}
    $sha=[Security.Cryptography.SHA256]::Create();$digest=([BitConverter]::ToString($sha.ComputeHash($raw))).Replace('-','').ToLowerInvariant();$sha.Dispose()
    $relative=$f.FullName.Substring($out.Length+1).Replace('\','/')
    PostJson ($c.endpoint+'/api/artifact') @{task='job-000000';path=$relative;sha256=$digest;content=[Convert]::ToBase64String($raw)} | Out-Null;$seen[$key]=$stamp;$batchCount++;$batchBytes+=$raw.Length
    $sourceTime=([DateTimeOffset]::new($f.LastWriteTimeUtc)).ToUnixTimeMilliseconds()/1000
    if($activeId -and $sourceTime -ge $started -and $relative -ne 'experiments/current.json'){
        $runManifest[$relative]=[ordered]@{path=$relative;sha256=$digest;source_at=$sourceTime}
    }
   }
   if($activeId -match '^run-[0-9a-f]{16}$' -and $started -gt 0){
    # A gateway upload timestamp can be today's even for last month's file.
    # Publish native times only for bytes that the gateway has acknowledged.
    $present=@($runManifest.Values | Where-Object {Test-Path -LiteralPath (Join-Path $out $_.path) -PathType Leaf} | Sort-Object @{Expression={$_.source_at};Descending=$true},@{Expression={$_.path}} | Select-Object -First 256)
    $manifest=[ordered]@{schema=1;owner='guest-worker-supervisor';worker=$c.id;experiment=$activeId;started_at=$started;files=$present}
    $mr=[Text.Encoding]::UTF8.GetBytes(($manifest|ConvertTo-Json -Depth 5 -Compress));$ms=[Security.Cryptography.SHA256]::Create()
    $mh=([BitConverter]::ToString($ms.ComputeHash($mr))).Replace('-','').ToLowerInvariant();$ms.Dispose()
    if($mh -ne $lastManifest){
     PostJson ($c.endpoint+'/api/artifact') @{task='job-000000';path='experiments/current.json';sha256=$mh;content=[Convert]::ToBase64String($mr)} | Out-Null
     $lastManifest=$mh
    }
   }
  }
 }catch{TraceHeartbeat ($_.Exception.GetType().Name+':'+$_.InvocationInfo.ScriptLineNumber+':'+$_.Exception.Message.Replace($c.token,'[redacted]'));Write-Warning ('Windows worker heartbeat retry: '+$_.Exception.GetType().Name)}
 Start-Sleep -Seconds 2
}
