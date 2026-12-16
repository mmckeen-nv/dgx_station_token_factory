# Tile the two real application windows in the signed-in worker session.
$ErrorActionPreference = 'Stop'
$kind = switch ($env:COMPUTERNAME) { '__DGX_AEC_COMPUTER__' { 'AEC' } '__DGX_CFD_COMPUTER__' { 'CFD' } default { throw 'Expected a guest worker session' } }
$project = if ($kind -eq 'AEC') { 'FreeCAD' } else { 'paraview' }
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class WorkerWindow {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd, int mode);
    [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
}
'@
[void][WorkerWindow]::SetProcessDPIAware()
Add-Type -AssemblyName System.Windows.Forms
$previous = ''
$lastCleanup = [datetime]::MinValue
while ($true) {
    try {
        if ($kind -eq 'AEC' -and ([datetime]::UtcNow-$lastCleanup).TotalSeconds -ge 30) {
            $lastCleanup=[datetime]::UtcNow
            $inbox=Join-Path $env:LOCALAPPDATA 'AEC\cad-console\inbox'
            $base=Join-Path $inbox 'presentation-clean-views'
            if ((Test-Path $inbox) -and !(Test-Path "$base.py") -and !(Test-Path "$base.running")) {
                Copy-Item 'C:\AEC\close-old-house-views.py' "$base.tmp" -Force
                Move-Item "$base.tmp" "$base.py" -Force
            }
        }
        $chat = Get-Process 'Hermes Agent' -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
        $cad = Get-Process $project -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Sort-Object StartTime -Descending | Select-Object -First 1
        if ($chat -and $cad) {
            $r = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
            $key = "$($chat.MainWindowHandle):$($cad.MainWindowHandle):$($r.Width):$($r.Height)"
            if ($key -ne $previous) {
                $divider = [math]::Max(510, [int]($r.Width * .34))
                foreach ($app in @($chat,$cad)) {
                    if ([WorkerWindow]::IsZoomed($app.MainWindowHandle) -or [WorkerWindow]::IsIconic($app.MainWindowHandle)) {
                        [void][WorkerWindow]::ShowWindow($app.MainWindowHandle,9)
                    }
                }
                $left = [WorkerWindow]::SetWindowPos($chat.MainWindowHandle,[IntPtr]::Zero,$r.Left,$r.Top,$divider,$r.Height,0x10)
                $right = [WorkerWindow]::SetWindowPos($cad.MainWindowHandle,[IntPtr]::Zero,($r.Left+$divider),$r.Top,($r.Width-$divider),$r.Height,0x10)
                if ($left -and $right) { $previous = $key }
            }
        }
    } catch { Write-Verbose $_ }
    Start-Sleep -Seconds 5
}
