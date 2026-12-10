# Capture the guest's real, interactive primary display. Only the newest frame is retained.
$ErrorActionPreference='Stop'
if (-not (Test-Path 'C:\AEC\guest-kit.json') -or (Get-Process -Id $PID).SessionId -eq 0){throw 'Interactive pilot guest required.'}
Add-Type -AssemblyName System.Drawing,System.Windows.Forms
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public static class AecDpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[AecDpi]::SetProcessDPIAware() | Out-Null
$dir=Join-Path $env:LOCALAPPDATA 'AEC\capture'
New-Item -ItemType Directory -Force $dir | Out-Null
$latest=Join-Path $dir 'desktop.jpg'
$tmp=Join-Path $dir 'next.jpg'
while ($true) {
    $bounds=[Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp=New-Object Drawing.Bitmap($bounds.Width,$bounds.Height)
    $g=[Drawing.Graphics]::FromImage($bmp)
    try {
        $g.CopyFromScreen($bounds.Location,[Drawing.Point]::Empty,$bounds.Size)
        $bmp.Save($tmp,[Drawing.Imaging.ImageFormat]::Jpeg)
    } finally {$g.Dispose();$bmp.Dispose()}
    if ([IO.File]::Exists($latest)){[IO.File]::Replace($tmp,$latest,"$latest.previous"); [IO.File]::Delete("$latest.previous")}else{[IO.File]::Move($tmp,$latest)}
    Start-Sleep -Milliseconds 500
}
