# Run a worker-authored case in its own directory. Never overwrite an earlier solver run.
param([Parameter(Mandatory)][string]$Config,[ValidateRange(1,4)][int]$Threads=4,[switch]$InBackgroundWorker)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__'){throw 'Expected CFD worker session'}
$file=Get-Item -LiteralPath $Config
$dir=$file.DirectoryName
$work=Join-Path $env:USERPROFILE 'Documents\CFD'
if($file.Extension -ne '.cfg' -or !$dir.StartsWith($work+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Give each case a new directory under Documents\CFD'}
$done=Join-Path $dir 'solver-receipt.json'
if(Test-Path $done){throw 'Case already executed; inspect its receipt or create a new run directory'}
$cfg=Get-Content -LiteralPath $file.FullName
$line=@($cfg|Where-Object {$_ -match '^\s*MESH_FILENAME\s*='})
if($line.Count -ne 1){throw 'Expected one MESH_FILENAME in the config'}
$mesh=($line[0].Split('=',2)[1].Split('%',2)[0]).Trim()
if(![IO.Path]::IsPathRooted($mesh)){$mesh=Join-Path $dir $mesh}
$tools=Get-Content C:\CFD\paths.json -Raw|ConvertFrom-Json
if(!$InBackgroundWorker){
    $report=& $tools.pvpython C:\CFD\check_mesh.py $mesh
    if($LASTEXITCODE -ne 0){throw 'Airfoil mesh inspection failed. Inspect the SU2 grid and its airfoil boundary.'}
    $quality=($report -join [Environment]::NewLine)|ConvertFrom-Json
    $report|Set-Content -LiteralPath (Join-Path $dir 'mesh-quality.json') -Encoding UTF8
    $missing=@($quality.probes|Where-Object {!$_.containsFluid})
    $filled=@($quality.interiorChecks|Where-Object {$_.containsFluid})
    if($filled.Count -or $missing.Count -or $quality.areaSigns[2] -or ($quality.areaSigns[0] -and $quality.areaSigns[1])){
        throw "Airfoil fluid-domain or cell-orientation check failed. See $dir\mesh-quality.json for the coordinates and cell counts."
    }
    $p=Start-Process powershell.exe -ArgumentList ("-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Config `"$($file.FullName)`" -Threads $Threads -InBackgroundWorker") -PassThru -WindowStyle Hidden
    Write-Output "Launcher PID $($p.Id); read $dir\solver-status.json and solver-receipt.json"
    return
}
$lock=New-Object Threading.Mutex($false,'Local\CfdHermesSolver')
try{$acquired=$lock.WaitOne(0)}catch [Threading.AbandonedMutexException]{$acquired=$true}
if(!$acquired){$lock.Dispose();throw 'Another case is already solving'}
$started=[DateTime]::UtcNow
try{
    if((Test-Path $done) -or (Get-Process -Name SU2_CFD -ErrorAction SilentlyContinue)){throw 'A solver or completed run already exists'}
    $env:OMP_NUM_THREADS=[string]$Threads
    $status=[ordered]@{startedUtc=$started.ToString('o');config=$file.Name;configSha256=(Get-FileHash $file.FullName).Hash;meshSha256=(Get-FileHash -LiteralPath $mesh).Hash;mesh=[IO.Path]::GetFullPath($mesh);threads=$Threads;executable=$tools.su2}
    $stdout=Join-Path $dir 'solver.log';$stderr=Join-Path $dir 'solver.err'
    $proc=Start-Process $tools.su2 -ArgumentList ('-t '+$Threads+' "'+$file.Name+'"') -WorkingDirectory $dir -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $null=$proc.Handle
    $status.pid=$proc.Id
    $status|ConvertTo-Json|Set-Content (Join-Path $dir 'solver-status.json')
    $proc.WaitForExit()
    $status.exitCode=$proc.ExitCode
    $status.wallSeconds=([DateTime]::UtcNow-$started).TotalSeconds
    $status.finishedUtc=[DateTime]::UtcNow.ToString('o')
    $status.volumes=@(Get-ChildItem $dir -File|Where-Object Extension -in '.vtu','.vtk','.pvtu'|Select-Object -ExpandProperty Name)
    $status|ConvertTo-Json|Set-Content "$done.tmp"
    Move-Item "$done.tmp" $done
}finally{$lock.ReleaseMutex();$lock.Dispose()}
