$ErrorActionPreference = 'Stop'
$csc = Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'csc.exe'
& $csc /nologo /target:exe /platform:anycpu /optimize+ "/out:$PSScriptRoot\Deploy-Swarm-Windows.exe" "$PSScriptRoot\Bootstrap.cs"
if ($LASTEXITCODE -ne 0) { throw 'Windows bootstrap compiler failed' }
