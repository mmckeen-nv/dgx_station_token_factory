# Run as the designated worker in its interactive guest desktop.
$ErrorActionPreference='Stop'
if (-not (Test-Path 'C:\AEC\guest-kit.json')) {throw 'Guest image marker missing.'}
$reference=Join-Path $PSScriptRoot 'cliff_house_FREECAD_MASTER.FCStd'
if ((Get-FileHash $reference).Hash -ne 'b34c82ff5c2772740e7bc257f7d8164babbed679d048d6265c81793ad0c23d8a'){throw 'Wrong reference.'}
if (-not [Environment]::UserInteractive -or (Get-Process -Id $PID).SessionId -eq 0){throw 'An interactive Windows desktop is required.'}
$workspace=Join-Path $env:USERPROFILE 'Documents\AEC'
New-Item -ItemType Directory -Force $workspace | Out-Null
$work=Join-Path $workspace 'Cliff-House-working.FCStd'
if(-not (Test-Path $work)){Copy-Item $reference $work; (Get-Item $work).IsReadOnly=$false}
$env:QT_OPENGL='software'
$env:LIBGL_ALWAYS_SOFTWARE='1'
Start-Process 'C:\Program Files\FreeCAD 1.1.4\bin\FreeCAD.exe' -ArgumentList ('"{0}"' -f (Join-Path $PSScriptRoot 'Interactive-FreeCAD.FCMacro')) -WorkingDirectory $workspace
