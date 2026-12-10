using System;
using System.Diagnostics;
using System.IO;
using System.Text;

// AnyCPU IL runs on the Windows ARM64 .NET Framework. All provisioning lives in PowerShell.
internal class Bootstrap {
    static string Quote(string value) {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in value) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') { result.Append('\\', 2 * slashes + 1); result.Append(c); }
            else { result.Append('\\', slashes); result.Append(c); }
            slashes = 0;
        }
        return result.Append('\\', 2 * slashes).Append('"').ToString();
    }
    static int Main(string[] args) {
        var root = AppDomain.CurrentDomain.BaseDirectory;
        var script = Path.Combine(root, "Deploy-Windows.ps1");
        var parameters = new StringBuilder("-NoLogo -NoProfile -File " + Quote(script));
        foreach (var arg in args) parameters.Append(" ").Append(Quote(arg));
        var shell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        try {
            using (var p = Process.Start(new ProcessStartInfo(shell, parameters.ToString()) {
                UseShellExecute = false, WorkingDirectory = Environment.CurrentDirectory
            })) { p.WaitForExit(); if (args.Length == 0 && Environment.UserInteractive) {
                Console.WriteLine("Press Enter to close."); Console.ReadLine();
            } return p.ExitCode; }
        } catch (Exception e) { Console.Error.WriteLine(e.Message); return 1; }
    }
}
