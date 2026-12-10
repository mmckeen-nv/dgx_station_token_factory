[CmdletBinding()]param([Parameter(Mandatory)][string]$Baseline,[string]$Candidate,[string]$Outline)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__'){throw 'Run in the CFD worker session'}
$tools=Get-Content C:\CFD\paths.json -Raw | ConvertFrom-Json
$work=Join-Path $env:USERPROFILE 'Documents\CFD'
$files=@(foreach($arg in @($Baseline,$Candidate)){
    if(!$arg){continue}
    $path=(Resolve-Path -LiteralPath $arg).Path
    if(!$path.StartsWith($work+'\',[StringComparison]::OrdinalIgnoreCase) -or [IO.Path]::GetExtension($path) -notin '.vtu','.vtk','.pvtu'){throw 'Expected a CFD project volume field'}
    $path
})
# Keep the measured reference on the left and the current design on the right.
$currentFile=Join-Path $work 'live-cycles\current.json'
if ($files.Count -eq 2 -and (Test-Path -LiteralPath $currentFile)) {
    $current=(Get-Content -LiteralPath $currentFile -Raw | ConvertFrom-Json).id
    if ($current -match '^run-[0-9a-f]{12}$') {
        $folder=(Join-Path (Split-Path $currentFile) $current)+'\'
        if ($files[0].StartsWith($folder,[StringComparison]::OrdinalIgnoreCase) -and
            !$files[1].StartsWith($folder,[StringComparison]::OrdinalIgnoreCase)) {
            throw 'The two fields are reversed. Pass the reference baseline first, then the candidate field from the current cycle.'
        }
    }
}
$dir=Join-Path $work 'presentation'
New-Item -Force -Type Directory -Path $dir|Out-Null
$state=Join-Path $dir ('comparison-'+[guid]::NewGuid().ToString('N')+'.pvsm')
$env:GALLIUM_DRIVER='softpipe'
$env:DRAW_USE_LLVM='0'
$env:GALLIUM_OVERRIDE_CPU_CAPS='sse2'
$env:QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu'
$argsForViewer=@($files)
if($Outline){
    if($Candidate){throw 'Choose a candidate pressure field or a geometry outline'}
    $cycleFile=Join-Path $work 'live-cycles\current.json'
    $cycle=Get-Content $cycleFile -Raw|ConvertFrom-Json
    $folder=(Join-Path (Split-Path $cycleFile) $cycle.id)+'\'
    $curve=(Resolve-Path -LiteralPath $Outline).Path
    if(!$curve.StartsWith($folder,[StringComparison]::OrdinalIgnoreCase)){throw 'Expected current-cycle source coordinates'}
    $argsForViewer+=@('--outline',$curve)
}
& $tools.pvpython C:\CFD\compare_pressure.py $state @argsForViewer
if($LASTEXITCODE -or !(Test-Path $state)){throw 'Could not create ParaView state'}
$old=Get-CimInstance Win32_Process -Filter "Name='paraview.exe'" | Where-Object {$_.SessionId -eq (Get-Process -Id $PID).SessionId -and $_.CommandLine -like "*$dir\comparison-*"}
$new=Start-Process -FilePath $tools.paraview -ArgumentList ('--no-splash --state="'+$state+'"') -WindowStyle Maximized -PassThru
$deadline=(Get-Date).AddSeconds(90)
do{Start-Sleep 1;$new.Refresh();if($new.HasExited){throw "ParaView exited loading the state ($($new.ExitCode))"}}until(($new.MainWindowHandle -and $new.MainWindowTitle -match 'ParaView') -or (Get-Date) -gt $deadline)
if(!$new.MainWindowHandle -or $new.MainWindowTitle -notmatch 'ParaView'){throw 'ParaView did not open its main window'}
Start-Sleep 4
$new.Refresh()
if($new.HasExited){throw "ParaView closed during its first render ($($new.ExitCode))"}
foreach($prior in $old){$p=Get-Process -Id $prior.ProcessId -ErrorAction SilentlyContinue;if($p){[void]$p.CloseMainWindow()}}
# Bound only generated display states. Solver volumes, geometry sources,
# current native windows and recent in-flight render files stay available.
$kept=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach($item in @(Get-ChildItem $dir -Filter 'comparison-*.json' -File|Sort-Object LastWriteTimeUtc -Descending|Select-Object -First 3)){
    [void]$kept.Add($item.BaseName)
}
$open=@(Get-CimInstance Win32_Process -Filter "Name='paraview.exe'"|Select-Object -ExpandProperty CommandLine)
foreach($file in Get-ChildItem $dir -File){
    if($file.BaseName -notmatch '^comparison-[0-9a-f]{32}$' -or $file.Extension -notin '.pvsm','.json','.vtk'){continue}
    if($kept.Contains($file.BaseName) -or ([datetime]::UtcNow-$file.LastWriteTimeUtc).TotalMinutes -lt 5){continue}
    $referenced=@($open|Where-Object {$_ -and $_.IndexOf($file.BaseName,[StringComparison]::OrdinalIgnoreCase) -ge 0})
    if(!$referenced){Remove-Item -LiteralPath $file.FullName -ErrorAction SilentlyContinue}
}
Get-Content ([IO.Path]::ChangeExtension($state,'.json')) -Raw
