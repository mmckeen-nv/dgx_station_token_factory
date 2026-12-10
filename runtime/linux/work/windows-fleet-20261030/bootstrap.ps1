$ErrorActionPreference='Stop'
$Host.UI.RawUI.WindowTitle='Swarm Worker setup'
New-Item -ItemType Directory -Force C:\Swarm\state|Out-Null
function BootStage($name){[IO.File]::WriteAllText('C:\Swarm\state\bootstrap-stage.txt',$name)}
BootStage 'starting'
& powercfg.exe /change monitor-timeout-ac 0
& powercfg.exe /change standby-timeout-ac 0
if(!(Get-Process explorer -ErrorAction SilentlyContinue)){Start-Process explorer.exe -ErrorAction SilentlyContinue}
$swarm='C:\Swarm';New-Item -ItemType Directory -Force $swarm | Out-Null
$mutex=New-Object Threading.Mutex($false,'Local\SwarmWindowsWorker')
try{if(!$mutex.WaitOne(0)){exit}}catch [Threading.AbandonedMutexException]{}
BootStage 'mutex-acquired'
$seed=if(Test-Path C:\Swarm\state\instance.json){'C:\Swarm\state'}else{$null}
for($i=0;$i -lt 120 -and !$seed;$i++){
 foreach($d in [IO.DriveInfo]::GetDrives()|Where-Object {$_.DriveType -eq 'CDRom'}) {if(Test-Path ($d.Name+'SWARM\instance.json')){$seed=$d.Name+'SWARM';break}}
 if(!$seed){Start-Sleep -Seconds 2}
}
if(!$seed){throw 'No Windows worker seed media found'}
$c=Get-Content (Join-Path $seed 'instance.json') -Raw | ConvertFrom-Json
if($c.id -notmatch '^windows-0[1-6]$'){throw 'Invalid instance identity'}
BootStage 'seed-ready'
& schtasks.exe /Query /TN SwarmWindowsWorker *> $null
if($LASTEXITCODE -ne 0){
$taskAction=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -Command "& ([scriptblock]::Create([IO.File]::ReadAllText(''C:\Swarm\bootstrap.ps1'')))"'
$taskPrincipal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$boot=New-ScheduledTaskTrigger -AtStartup;$boot.Delay='PT2M'
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName 'SwarmWindowsWorker' -Action $taskAction -Trigger @((New-ScheduledTaskTrigger -AtLogOn),$boot) -Principal $taskPrincipal -Settings $settings -Force | Out-Null
}
BootStage 'task-ready'
$headersForClock=@{Authorization=('Bearer '+$c.token)}
$clockControl=Invoke-RestMethod ($c.endpoint+'/api/control') -Headers $headersForClock -TimeoutSec 15
New-ItemProperty -Path HKLM:\SYSTEM\CurrentControlSet\Control\TimeZoneInformation -Name RealTimeIsUniversal -PropertyType DWord -Value 1 -Force|Out-Null
if([Math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$clockControl.updated_at) -gt 30){Set-Date -Date ([DateTimeOffset]::FromUnixTimeSeconds([long]$clockControl.updated_at).LocalDateTime)|Out-Null}
$Host.UI.RawUI.WindowTitle='Swarm Worker '+$c.id
$id=$c.id;$root=Join-Path $env:LOCALAPPDATA 'hermes';$work=Join-Path $swarm ('work\'+$id);$out=Join-Path $work 'deliverables\job-000000';$stateDir=Join-Path $swarm 'state'
New-Item -ItemType Directory -Force $work,$out,$stateDir,(Join-Path $work 'inputs') | Out-Null
if([IO.Path]::GetFullPath((Join-Path $seed 'instance.json')) -ne [IO.Path]::GetFullPath((Join-Path $stateDir 'instance.json'))){Copy-Item (Join-Path $seed 'instance.json') (Join-Path $stateDir 'instance.json') -Force}
if(Test-Path (Join-Path $seed 'data')){Copy-Item (Join-Path $seed 'data\*') (Join-Path $work 'inputs') -Recurse -Force}
$config=@"
model:
  provider: custom
  default: muse-glimmer-nvfp4
  base_url: $($c.endpoint)/v1
  api_key: '$($c.token)'
  context_length: 131072
agent:
  max_turns: 24
  run_budget_seconds: 900
terminal:
  backend: local
  cwd: '$work'
auxiliary:
  title_generation:
    model_upgrade_enabled: false
computer_use:
  capture_after_mode: ax
  no_overlay: true
"@
[IO.File]::WriteAllText((Join-Path $root 'config.yaml'),$config)
[IO.File]::WriteAllText((Join-Path $root '.env'),("OPENAI_BASE_URL="+$c.endpoint+"/v1`nOPENAI_API_KEY="+$c.token+"`n"))
$env:OPENAI_BASE_URL=$c.endpoint+'/v1';$env:OPENAI_API_KEY=$c.token;$env:HERMES_HOME=$root;$env:PATH=(Join-Path $root 'bin')+';'+$env:PATH;$env:SWARM_WINDOWS_CONTROL_FILE=Join-Path $stateDir 'control.json'
$rules=@"
# $($c.name)
You are one autonomous Windows ARM64 worker. Your identity is $id. Stay inside this VM and this project. Do not administer hosts, other VMs, inference servers, networks or external accounts. No inter-agent messaging is needed.
The operator approved unattended mouse/keyboard control inside this VM. Use actual computer_use tools when interacting with applications. Prefer AX window capture, foreground Chromium input and explicitly targeted set_value for Edit controls. Read back results; do not claim success from delivery alone. Yield when human_has_control is returned and preserve work.
Save real source, numeric outputs, tests and reports. Every project needs a beautiful readable index.html driven by actual calculated data, plus downloadable source and data. CAD work requires a real mesh and a 3D preview. Label simulations and assumptions, cite supplied real data and never fabricate validation or production readiness.
Do not repeatedly diagnose ARM64 compatibility labels, reinstall Hermes, or install heavyweight dependencies unnecessarily. Standard-library Python and SVG/canvas/WebGL are sufficient for these projects. This is native Windows ARM64; Git Bash uname may show a compatibility label.
Work in $work. Read inputs and preserve working code. Publish all deliverables under $out. Work for substantial milestones, not tiny canned tasks. At each 24-call or time checkpoint save HANDOFF.md and progress.json with actual checks, changed files and the next concrete action. The supervisor gives fresh same-task continuations and preserves files/session history.
Direct internet access is blocked by host policy. Use cached local inputs and installed tools. Do not attempt external downloads, searches, alternate proxies, VPNs, tunnels or network/firewall changes. Use only the configured Switchyard inference endpoint; host-controlled NVIDIA Cloud routing remains allowed. Report missing inputs and continue useful local work.
Keep at most FIVE ordinary application windows open in this VM. Reuse browser tabs and existing editor windows. Save and close old duplicate windows before opening another. Never close unsaved human work or the Live Work dashboard.
After each meaningful calculation, edit or test, save the actual result and update progress.json with the current step, measured outcome and next action. The Live Work dashboard automatically refreshes saved artifacts and shows native agent steps; never stop, replace or rebind its server, and never modify C:\Swarm support scripts; do not launch a new browser per step or per turn.
Use the browser preview at http://__DGX_LOOPBACK__:8765/. Keep its visuals readable and include periodic data refresh without fake activity. Let task results drive plots. Do not send messages or touch unrelated systems.
"@
[IO.File]::WriteAllText((Join-Path $work 'AGENTS.md'),$rules)
$prompt=@"
AUTONOMOUS PROJECT: $($c.name)
$($c.brief)
Build a substantial, reviewable project in $out. Milestones: (1) input provenance and project plan, (2) working calculation/application and tests, (3) visual dashboard and real downloadable artifacts, (4) an honest report with measured checks and limitations. Use the supplied inputs in $work\inputs.
Write a truthful in-progress result.json early. Keep source, results.json or data.csv, report.md, tests and an attractive index.html here. Record actual commands and observations in evidence.json. Never call missing or unrun tests passed. Open and inspect the actual output in the Windows browser. Continue improving this same project after a checkpoint; do not wait for a human. Preserve everything useful and take the next concrete action.
"@
[IO.File]::WriteAllText((Join-Path $work 'prompt.txt'),$prompt)
if(!(Test-Path (Join-Path $out 'index.html'))){[IO.File]::WriteAllText((Join-Path $out 'index.html'),('<!doctype html><html><meta charset="utf-8"><style>body{background:#080d13;color:#e9f2f6;font:18px Segoe UI;padding:64px}h1{color:#76b900}p{max-width:650px;line-height:1.6}</style><h1>'+$c.name+'</h1><p>Hermes is preparing this project. Actual source, data and visuals will appear here as work is saved.</p><script>setTimeout(()=>location.reload(),10000)</script></html>'))}
BootStage 'configured'
Set-Location $work
Get-Process sysprep -ErrorAction SilentlyContinue | ForEach-Object {if($_.MainWindowHandle -ne 0){$_.CloseMainWindow() | Out-Null}}
$python=Get-ChildItem (Join-Path $root 'tools') -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Where-Object {$_.FullName -match 'python-'} | Select-Object -First 1 -ExpandProperty FullName
if(!$python){throw 'Managed Python runtime not found'}
foreach($name in @('windows_viewer.py','window_budget.py','agent_runner.py','viewer.html')){Invoke-WebRequest ($c.endpoint+'/'+$name) -UseBasicParsing -OutFile (Join-Path $swarm $name)}
Start-Process -FilePath $python -ArgumentList @('C:\Swarm\agent_runner.py','--native-console') -WindowStyle Hidden
$viewerHealthy=$false
try{$health=irm http://__DGX_LOOPBACK__:8765/health -TimeoutSec 2;$viewerHealthy=$health.viewer -eq 'live-work-v2'}catch{}
if(!$viewerHealthy){
 $ownedPreviews=@(Get-CimInstance Win32_Process -Filter "Name='python.exe'"|Where-Object {($_.CommandLine -match 'C:\\Swarm\\windows_viewer\.py') -or ($_.CommandLine -match 'http\.server\s+["'']?8765')})
 foreach($old in $ownedPreviews){Stop-Process -Id $old.ProcessId -Force;Wait-Process -Id $old.ProcessId -Timeout 10 -ErrorAction SilentlyContinue}
 Start-Sleep -Seconds 1
 if(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue){throw 'Preview port remains owned by another application'}
 $viewerArgs=@(('"'+(Join-Path $swarm 'windows_viewer.py')+'"'),'--work',('"'+$work+'"'),'--state',('"'+$stateDir+'"'),'--name',('"'+$c.name+'"'))
 $viewer=Start-Process -FilePath $python -ArgumentList $viewerArgs -WindowStyle Hidden -RedirectStandardError (Join-Path $stateDir 'viewer-error.log') -PassThru
 for($i=0;$i -lt 15;$i++){try{$health=irm http://__DGX_LOOPBACK__:8765/health -TimeoutSec 2;if($health.viewer -eq 'live-work-v2'){break}}catch{};Start-Sleep -Seconds 1}
}
$edge=Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'
if(!$viewerHealthy){Get-Process msedge -ErrorAction SilentlyContinue|Where-Object {$_.MainWindowTitle -match 'Live Work' -or $_.MainWindowTitle -like ('*'+$c.name+'*')}|ForEach-Object {$_.CloseMainWindow()|Out-Null};Start-Sleep -Seconds 1}
$liveWindow=Get-Process msedge -ErrorAction SilentlyContinue|Where-Object {$_.MainWindowTitle -match 'Live Work'}
if(!$liveWindow){[IO.File]::WriteAllText((Join-Path $stateDir 'viewer-opening.json'),(@{until=([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+20)}|ConvertTo-Json));Start-Process -FilePath $edge -ArgumentList @('--no-first-run','--start-maximized','--hide-crash-restore-bubble',('--user-data-dir="'+$swarm+'\viewer-profile"'),'--app=http://__DGX_LOOPBACK__:8765/?live-work=2')}
BootStage 'viewer-ready'
$watcher=Start-Job -ScriptBlock ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $swarm 'Heartbeat.ps1')))) -ArgumentList (Join-Path $stateDir 'instance.json'),$work,$stateDir
BootStage 'watcher-ready'
$turn=0;$resume=$false
try{$prior=Get-Content (Join-Path $stateDir 'worker.json') -Raw -ErrorAction Stop|ConvertFrom-Json;$turn=[int]$prior.turn;$resume=$turn -gt 0}catch{}
[IO.File]::WriteAllText((Join-Path $stateDir 'worker.json'),(@{id=$id;phase='prepared';running=$false;turn=$turn}|ConvertTo-Json))
Start-Sleep -Seconds (Get-Random -Minimum 1 -Maximum 20)
while(!(Test-Path (Join-Path $swarm 'STOP'))){
 if($watcher.State -ne 'Running'){$watcher=Start-Job -ScriptBlock ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $swarm 'Heartbeat.ps1')))) -ArgumentList (Join-Path $stateDir 'instance.json'),$work,$stateDir}
 try{$ctl=Get-Content $env:SWARM_WINDOWS_CONTROL_FILE -Raw | ConvertFrom-Json}catch{$ctl=$null}
 # Reset is an owned host command, processed only after the old agent tree exits.
 if($ctl -and $ctl.reset_generation -and !$ctl.enabled){
  $done=$null;try{$done=Get-Content (Join-Path $stateDir 'reset-complete.json') -Raw|ConvertFrom-Json}catch{}
  if(!$done -or $done.generation -ne $ctl.reset_generation){
   try{
    Invoke-WebRequest ($c.endpoint+'/reset-worker.ps1') -Headers $headersForClock -UseBasicParsing -OutFile (Join-Path $swarm 'reset-worker.ps1')
    & ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $swarm 'reset-worker.ps1')))) -Generation $ctl.reset_generation -Work $work -StateDir $stateDir -HermesHome $root -WorkerId $id
    $turn=0;$resume=$false
   }catch{[IO.File]::WriteAllText((Join-Path $stateDir 'reset-error.txt'),$_.Exception.Message);Start-Sleep -Seconds 5}
  }
 }
 if(!$ctl -or !$ctl.enabled -or $ctl.human_control -or ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$ctl.updated_at -gt 45)){Start-Sleep -Seconds 3;continue}
 $turn++
 $s=@{id=$id;phase='working';running=$true;turn=$turn;pid=$PID;at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()};[IO.File]::WriteAllText((Join-Path $stateDir 'worker.json'),($s|ConvertTo-Json))
 if($resume){[IO.File]::WriteAllText((Join-Path $work 'continue.txt'),('Continue the SAME '+$c.name+' project from saved source and progress.json. You have a fresh bounded turn. This is a fresh continuation session for the SAME saved project; prior Hermes sessions remain on disk. Read HANDOFF.md, progress.json, project plans and the relevant source before editing. Preserve existing useful work. Make the next concrete improvement, run actual checks, improve the visuals and save evidence. Do not restart the project or claim unrun validation. Current operator feedback: '+$ctl.feedback));$hermesArgs=@('chat','--yolo','--oneshot','--max-turns','24','--query-file',(Join-Path $work 'continue.txt'))}
 else{$hermesArgs=@('chat','--yolo','--oneshot','--max-turns','24','--query-file',(Join-Path $work 'prompt.txt'))}
 $hermesArgs+=@('--format','stream-json','--provider','custom','--model','muse-glimmer-nvfp4','--base-url',($c.endpoint+'/v1'))
 $runnerArgs=@((Join-Path $swarm 'agent_runner.py'),'--exe',(Join-Path $root 'bin\hermes.exe'),'--log',(Join-Path $stateDir ('events-'+('{0:D8}' -f $turn)+'.jsonl')),'--config',(Join-Path $stateDir 'instance.json'),'--')+$hermesArgs
 $quotedArgs=@($runnerArgs|ForEach-Object {'"'+$_+'"'})
 $agent=Start-Process -FilePath $python -ArgumentList $quotedArgs -WindowStyle Hidden -PassThru
 while(!$agent.HasExited){
  Start-Sleep -Seconds 2
  try{$ctl=Get-Content $env:SWARM_WINDOWS_CONTROL_FILE -Raw | ConvertFrom-Json}catch{$ctl=$null}
  if((Test-Path (Join-Path $swarm 'STOP')) -or !$ctl -or !$ctl.enabled -or ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$ctl.updated_at -gt 45)){& taskkill.exe /PID $agent.Id /T /F | Out-Null;break}
 }
 $resume=$true;$s.phase='checkpoint';$s.running=$false;[IO.File]::WriteAllText((Join-Path $stateDir 'worker.json'),($s|ConvertTo-Json))
 Start-Sleep -Seconds (Get-Random -Minimum 3 -Maximum 10)
}
