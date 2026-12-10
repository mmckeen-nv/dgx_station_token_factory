# Keep the current worker-published native baseline or comparison visible on the guest.
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__'){throw 'Expected CFD guest desktop'}
$mutex=New-Object Threading.Mutex($false,'Local\CfdNativePresentation')
try{$owns=$mutex.WaitOne(0)}catch [Threading.AbandonedMutexException]{$owns=$true}
if(!$owns){$mutex.Dispose();return}
$dir=Join-Path $env:USERPROFILE 'Documents\CFD\presentation'
try{
    $tools=Get-Content C:\CFD\paths.json -Raw|ConvertFrom-Json
    $env:GALLIUM_DRIVER='softpipe'
    $env:DRAW_USE_LLVM='0'
    $env:GALLIUM_OVERRIDE_CPU_CAPS='sse2'
    $env:QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu'
    $last=''; $attempt=[datetime]::MinValue
    $baselineCycle=''; $baselineAttempt=[datetime]::MinValue
    $outlineKey=''; $outlineAttempt=[datetime]::MinValue
    while($true){
        try{
            $cyclePath=Join-Path $env:USERPROFILE 'Documents\CFD\live-cycles\current.json'
            $cycle=if(Test-Path $cyclePath){Get-Content $cyclePath -Raw|ConvertFrom-Json}
            $started=if($cycle){[DateTimeOffset]::FromUnixTimeSeconds([long][Math]::Floor($cycle.started)).UtcDateTime}else{[datetime]::MinValue}
            $cycleDir=if($cycle){(Join-Path (Split-Path $cyclePath) $cycle.id)+'\'}
            $latest=Get-ChildItem $dir -Filter '*.json' -File -ErrorAction SilentlyContinue |
                Where-Object LastWriteTimeUtc -ge $started | Sort-Object LastWriteTime -Descending | Where-Object {
                    try {
                        $data=Get-Content $_.FullName -Raw|ConvertFrom-Json
                        $files=@($data.fields | ForEach-Object { [IO.Path]::GetFullPath($_.file) })
                        $visible=$files.Count -eq 1 -or ($files.Count -eq 2 -and (!$cycleDir -or $files[1].StartsWith($cycleDir,[StringComparison]::OrdinalIgnoreCase)))
                        $visible -and !(($files | Where-Object {!(Test-Path -LiteralPath $_)})) -and (Test-Path ([IO.Path]::ChangeExtension($_.FullName,'.pvsm')))
                    } catch { $false }
                } | Select-Object -First 1
            if (!$latest -and $cycle -and ($cycle.id -ne $baselineCycle -or ([datetime]::UtcNow-$baselineAttempt).TotalSeconds -gt 120)) {
                # Show the verified commissioning baseline while Hermes designs and meshes.
                # A single baseline view never satisfies the worker completion check.
                $baselineCycle=$cycle.id
                $baselineAttempt=[datetime]::UtcNow
                $reference=Join-Path $env:USERPROFILE 'Documents\CFD\run8_n0012_pipeline'
                $receipt=Get-Content (Join-Path $reference 'solver-receipt.json') -Raw|ConvertFrom-Json
                if ($null -ne $receipt.exitCode -and $receipt.exitCode -eq 0 -and (Test-Path (Join-Path $reference 'flow.vtu'))) {
                    & C:\CFD\Show-Pressure.ps1 -Baseline (Join-Path $reference 'flow.vtu') | Out-Null
                }
            }
            if ($cycle -and $latest) {
                $projectState=Get-Content $latest.FullName -Raw|ConvertFrom-Json
                if ($projectState.fields.Count -eq 1) {
                    $coords=Get-ChildItem -LiteralPath $cycleDir -Recurse -File -Include '*coord*.txt','*coord*.csv','*.dat' |
                        Where-Object { ($_.Name -match '(?i)coord.*\.(txt|csv)$|(?:section|profile|airfoil).*\.dat$') -and $_.Length -ge 40 -and $_.Length -le 4MB -and $_.Name -notlike 'restart*' -and ((Get-Date)-$_.LastWriteTime).TotalSeconds -gt 3 } |
                        Sort-Object LastWriteTime -Descending | Select-Object -First 1
                    if ($coords) {
                        $key=$coords.FullName+'|'+$coords.LastWriteTimeUtc.Ticks
                        if (($key -ne $outlineKey -or ([datetime]::UtcNow-$outlineAttempt).TotalSeconds -gt 120) -and
                            ($projectState.presentationVersion -ne 2 -or $projectState.outline.source -ne $coords.FullName -or $coords.LastWriteTimeUtc -gt $latest.LastWriteTimeUtc)) {
                            $outlineKey=$key
                            $outlineAttempt=[datetime]::UtcNow
                            & C:\CFD\Show-Pressure.ps1 -Baseline $projectState.fields[0].file -Outline $coords.FullName | Out-Null
                            # Do not restore the last one-field window while the new view starts.
                            continue
                        }
                    }
                }
            }
            if($latest){
                $state=[IO.Path]::ChangeExtension($latest.FullName,'.pvsm')
                $windows=@(Get-CimInstance Win32_Process -Filter "Name='paraview.exe'"|Where-Object {$_.SessionId -eq (Get-Process -Id $PID).SessionId})
                $current=@($windows|Where-Object {$window=Get-Process -Id $_.ProcessId -EA SilentlyContinue; $window -and $window.MainWindowHandle -and $_.CommandLine -and $_.CommandLine.Replace('/','\').IndexOf($state,[StringComparison]::OrdinalIgnoreCase) -ge 0})
                if(!$current -and (($state -ne $last -and ((Get-Date)-$latest.LastWriteTime).TotalSeconds -gt 30) -or ($state -eq $last -and ((Get-Date)-$attempt).TotalSeconds -gt 120))){
                    $last=$state; $attempt=Get-Date
                    $previous=@($windows|Where-Object {$_.CommandLine -and $_.CommandLine.Replace('/','\').IndexOf($dir,[StringComparison]::OrdinalIgnoreCase) -ge 0})
                    $app=Start-Process $tools.paraview -ArgumentList ('--no-splash --state="'+$state+'"') -WindowStyle Maximized -PassThru
                    Start-Sleep 25
                    $app.Refresh()
                    if(!$app.HasExited -and $app.MainWindowHandle){
                        foreach($row in $previous){$p=Get-Process -Id $row.ProcessId -EA SilentlyContinue;if($p -and $p.MainWindowHandle){[void]$p.CloseMainWindow()}}
                    }
                }
            }
        }catch{}
        Start-Sleep 15
    }
}finally{$mutex.ReleaseMutex();$mutex.Dispose()}
