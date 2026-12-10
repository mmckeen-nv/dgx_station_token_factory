# Run inside the guest, elevated, after initial Windows setup.
$ErrorActionPreference='Stop'
if (-not (Test-Path 'C:\AEC\guest-kit.json')) { throw 'Guest image marker missing.' }
$installer=Join-Path $PSScriptRoot 'FreeCAD-1.1.4.exe'
if ((Get-FileHash $installer).Hash -ne '845f7101d33faf257a82a0cadc5f4f3804441f46ee493eb32b92fcf9c7147a24'){throw 'FreeCAD installer digest mismatch.'}
$dest='C:\Program Files\FreeCAD 1.1.4'
$installing=Get-Process -Name 'FreeCAD-1.1.4' -ErrorAction SilentlyContinue
if($installing){$installing | Wait-Process -Timeout 1200}
if(-not(Test-Path "$dest\bin\FreeCAD.exe")){
    $p=Start-Process $installer -ArgumentList "/S /D=$dest" -Wait -PassThru
    if($p.ExitCode -notin @(0,3010) -or -not (Test-Path "$dest\bin\FreeCAD.exe")){throw 'Guest FreeCAD install failed.'}
}
if(-not (Get-ChildItem $dest -Filter qwindows.dll -Recurse -File | Select-Object -First 1)){throw 'FreeCAD Qt platform plugin is absent'}
# FreeCAD's viewport also calls WGL directly. Use its bundled Mesa software renderer.
if(!(Test-Path "$dest\bin\opengl32.dll")){Copy-Item "$dest\bin\opengl32sw.dll" "$dest\bin\opengl32.dll"}
