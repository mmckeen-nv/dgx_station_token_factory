# Run as __DGX_AEC_USER__ in its interactive desktop session.
param([ValidateSet('AEC','CFD')][string]$Guest='AEC')
$ErrorActionPreference='Stop'
$expectedComputer=if($Guest -eq 'AEC'){'__DGX_AEC_COMPUTER__'}else{'__DGX_CFD_COMPUTER__'}
if ($env:COMPUTERNAME -ne $expectedComputer -or (Get-Process -Id $PID).SessionId -eq 0) {throw 'Run in the AEC guest desktop.'}
$report=Join-Path $env:LOCALAPPDATA "$Guest\display-mode.json"
New-Item -ItemType Directory -Path (Split-Path $report) -Force | Out-Null
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Collections.Generic;

public static class AecDisplayMode {
    [StructLayout(LayoutKind.Explicit, Size=220, CharSet=CharSet.Unicode)]
    public struct Mode {
        [FieldOffset(68)] public ushort Size;
        [FieldOffset(72)] public uint Fields;
        [FieldOffset(168)] public uint Depth;
        [FieldOffset(172)] public uint Width;
        [FieldOffset(176)] public uint Height;
    }
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern bool EnumDisplaySettings(string device, int index, ref Mode mode);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern int ChangeDisplaySettingsEx(string device, ref Mode mode, IntPtr window, uint flags, IntPtr param);
    static Mode Read(int index, out bool found) {
        Mode mode = new Mode();
        mode.Size = (ushort)Marshal.SizeOf(typeof(Mode));
        found = EnumDisplaySettings(null, index, ref mode);
        return mode;
    }
    public static string Resolution(int index) {
        bool found;
        Mode mode = Read(index, out found);
        if (!found) throw new Exception("Display mode unavailable: " + index);
        return mode.Width + "x" + mode.Height;
    }
    public static void Apply(uint width, uint height) {
        bool found;
        Mode current = Read(-1, out found);
        if (!found) throw new Exception("Cannot read current display");
        var sizes = new HashSet<string>();
        for (int i=0;;i++) {
            Mode mode = Read(i, out found);
            if (!found) break;
            sizes.Add(mode.Width + "x" + mode.Height);
            if (mode.Width != width || mode.Height != height || mode.Depth != current.Depth) continue;
            mode.Fields = 0x80000 | 0x100000; // DM_PELSWIDTH | DM_PELSHEIGHT
            int test = ChangeDisplaySettingsEx(null, ref mode, IntPtr.Zero, 2, IntPtr.Zero);
            if (test != 0) throw new Exception("Display test failed: " + test);
            int apply = ChangeDisplaySettingsEx(null, ref mode, IntPtr.Zero, 1, IntPtr.Zero);
            if (apply != 0) throw new Exception("Display change failed: " + apply);
            return;
        }
        throw new Exception("Unsupported resolution. Available: " + string.Join(", ", sizes));
    }
}
'@
try {
    $before=[AecDisplayMode]::Resolution(-1)
    if($before -ne '1920x1080' -or [AecDisplayMode]::Resolution(-2) -ne '1920x1080'){
        [AecDisplayMode]::Apply(1920,1080)
    }
    $current=[AecDisplayMode]::Resolution(-1)
    $saved=[AecDisplayMode]::Resolution(-2)
    if($current -ne '1920x1080' -or $saved -ne $current){throw "Display verification failed: current $current, saved $saved"}
    @{before=$before;current=$current;saved=$saved;time=[DateTimeOffset]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content $report
} catch {
    @{error=$_.Exception.Message;before=$before;time=[DateTimeOffset]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content $report
    throw
}
