$ErrorActionPreference='Stop'
$shared='C:\tools\aec-pilot'
$root=$PSScriptRoot
foreach($f in 'novnc','console-lib'){
    if(!(Test-Path "$root\$f")){Copy-Item "$shared\$f" "$root\$f" -Recurse}
}
Copy-Item -Force (Join-Path $shared 'desktop-preview.js') (Join-Path $root 'desktop-preview.js')
foreach($f in 'vnc-console.html','aec-preview.html'){
    $html=(Get-Content "$shared\$f" -Raw).Replace('AEC guest','CFD guest').Replace('AEC Windows','CFD Windows').Replace('AEC ·','CFD ·').Replace('FreeCAD and Hermes','ParaView and Hermes').Replace('/api/aec-guest-frame','/api/cfd-guest-frame').Replace('localhost:39109','localhost:39119')
    [IO.File]::WriteAllText((Join-Path $root ($f.Replace('aec-preview','cfd-preview'))),$html,(New-Object Text.UTF8Encoding($false)))
}
