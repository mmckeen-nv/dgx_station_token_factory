if ($args -contains '-NativeSession') {
    $ErrorActionPreference = 'Stop'
    $base = 'C:\Swarm'
    $config = Get-Content "$base\state\instance.json" -Raw | ConvertFrom-Json
    $file = "$base\native-interface.py"
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
      Where-Object { $_.CommandLine -match 'C:\\Swarm\\native-interface\.py"?\s+--native-console' } |
      ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F | Out-Null }
    Invoke-WebRequest ($config.endpoint + '/agent_runner.py') -UseBasicParsing -OutFile $file
    $python = Get-ChildItem "$env:LOCALAPPDATA\hermes\tools" -Filter python.exe -Recurse |
      Where-Object { $_.FullName -match 'python-' } | Select-Object -First 1
    if (!$python) { throw 'Native worker Python missing' }
    & $python.FullName -m py_compile $file
    if ($LASTEXITCODE -ne 0) { throw 'Invalid worker runner' }
    $runner = "$base\agent_runner.py"
    $stage = "$runner.staged"
    Copy-Item -LiteralPath $file -Destination $stage -Force
    if (Test-Path $runner) {
        [IO.File]::Replace($stage, $runner, "$runner.previous")
    } else { [IO.File]::Move($stage,$runner) }
    $receipt = @{id=$config.id; watcher='native-console'; stage='installed'; runner_sha256=(Get-FileHash $runner).Hash; python_found=[bool]$python; at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}
    Invoke-RestMethod -Method Post -Uri ($config.endpoint + '/api/base-status') -Body ($receipt|ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 4 | Out-Null
    Start-Process -FilePath $python.FullName -WindowStyle Hidden -ArgumentList @($file, '--native-console')
    return
}




$ErrorActionPreference='Stop'
$c=Get-Content C:\Swarm\state\instance.json -Raw|ConvertFrom-Json
$state='C:\Swarm\state';$work='C:\Swarm\work\'+$c.id
foreach($n in @('windows_viewer.py','window_budget.py','agent_runner.py','viewer.html')){iwr ($c.endpoint+'/'+$n) -UseBasicParsing -OutFile ('C:\Swarm\'+$n)}
$rules=Join-Path $work 'AGENTS.md'
Add-Content $rules "`nThe Live Work dashboard at port 8765 is managed by the host. Never modify, replace, stop or rebind its server or C:\Swarm support files. Save project output under deliverables/job-000000; the dashboard refreshes it automatically. Reuse its existing window. Do not open extra browser windows or change its URL."
if($c.id -eq 'windows-02'){
 foreach($name in @('index.html','build_index.py')){
  $file=Join-Path $work ('deliverables\job-000000\'+$name)
  if(Test-Path $file){
   $old=[IO.File]::ReadAllText($file);$new=$old.Replace("+''>'",([string]::Concat("+", "'", '"', ">", "'")))
   if($new -ne $old){
    if([IO.File]::ReadAllText($file) -ne $old){throw 'Output changed during repair; retry safely'}
    $temp=$file+'.visual-fix';[IO.File]::WriteAllText($temp,$new,(New-Object Text.UTF8Encoding($false)))
    $backup=Join-Path $state ($name+'.before-visual-fix-'+[DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
    [IO.File]::Replace($temp,$file,$backup,$true)
   }
  }
 }
}
if($c.id -eq 'windows-03'){
 $file=Join-Path $work 'deliverables\job-000000\index.html'
 $old=[IO.File]::ReadAllText($file);$new=$old.Replace("split('`r`n')","split('\n')").Replace("split('`n')","split('\n')")
 if($new -ne $old){
  if([IO.File]::ReadAllText($file) -ne $old){throw 'Output changed during repair; retry safely'}
  $temp=$file+'.visual-fix';[IO.File]::WriteAllText($temp,$new,(New-Object Text.UTF8Encoding($false)))
  [IO.File]::Replace($temp,$file,(Join-Path $state ('earth-index.before-visual-fix-'+[DateTimeOffset]::UtcNow.ToUnixTimeSeconds())),$true)
 }
}
if($c.id -eq 'windows-05'){
 $file=Join-Path $work 'deliverables\job-000000\index.html';$old=[IO.File]::ReadAllText($file)
 $pattern='(?s)(process_flow\.svg regenerated.*?validationDiv\.innerHTML.*?;\s*})(\s*// Manufacturing Readiness Scorecard)'
 $new=[regex]::Replace($old,$pattern,('$1'+[Environment]::NewLine+'    }'+'$2'))
 if($new -ne $old){
  if([IO.File]::ReadAllText($file) -ne $old){throw 'Output changed during repair; retry safely'}
  $temp=$file+'.visual-fix';[IO.File]::WriteAllText($temp,$new,(New-Object Text.UTF8Encoding($false)))
  [IO.File]::Replace($temp,$file,(Join-Path $state ('cad-index.before-visual-fix-'+[DateTimeOffset]::UtcNow.ToUnixTimeSeconds())),$true)
 }
}
$ownedPreviews=@(Get-CimInstance Win32_Process -Filter "Name='python.exe'"|Where-Object {($_.CommandLine -match 'C:\\Swarm\\windows_viewer\.py') -or ($_.CommandLine -match 'http\.server\s+["'']?8765')})
foreach($old in $ownedPreviews){Stop-Process -Id $old.ProcessId -Force;Wait-Process -Id $old.ProcessId -Timeout 10 -ErrorAction SilentlyContinue}
Start-Sleep -Seconds 2
$python=Get-ChildItem ($env:LOCALAPPDATA+'\hermes\tools') -Filter python.exe -Recurse|Where-Object {$_.FullName -match 'python-'}|Select-Object -First 1 -ExpandProperty FullName
$a=@('C:\Swarm\windows_viewer.py','--work',('"'+$work+'"'),'--state',$state,'--name',('"'+$c.name+'"'))
$p=Start-Process -FilePath $python -ArgumentList $a -WindowStyle Hidden -RedirectStandardError ($state+'\viewer-error.log') -PassThru
$ready=$false
for($i=0;$i -lt 20;$i++){try{$h=irm http://__DGX_LOOPBACK__:8765/health -TimeoutSec 2;if($h.viewer -eq 'live-work-v2'){$ready=$true;break}}catch{};Start-Sleep -Seconds 1}
if(!$ready){throw 'Live viewer failed health check'}
[IO.File]::WriteAllText(($state+'\viewer-opening.json'),(@{until=([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+20)}|ConvertTo-Json))
$edge=Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'
Get-Process msedge -ErrorAction SilentlyContinue|Where-Object {$_.MainWindowTitle -match 'Live Work' -or $_.MainWindowTitle -like ('*'+$c.name+'*')}|ForEach-Object {$_.CloseMainWindow()|Out-Null}
Start-Sleep -Seconds 1
Start-Process $edge -ArgumentList @('--no-first-run','--start-maximized','--hide-crash-restore-bubble',('--user-data-dir="C:\Swarm\viewer-profile"'),'--app=http://__DGX_LOOPBACK__:8765/?live-work=4')
irm ($c.endpoint+'/api/base-status') -Method Post -ContentType application/json -Body ([Text.Encoding]::UTF8.GetBytes((@{id=$c.id;viewer_repaired=$true;pid=$p.Id;at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}|ConvertTo-Json)))|Out-Null
