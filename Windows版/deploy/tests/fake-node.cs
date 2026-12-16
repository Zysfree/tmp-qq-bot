// Test-only stand-in for SnowLuma's bundled node.exe. Never used by the scheduled task.
// Running it as "<dir>\node.exe" ./index.mjs records its PID/args/CWD, then starts a child
// with the absolute index.mjs path (matching the real SnowLuma parent/child shape).
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;

internal static class FakeNode
{
    private static int Main(string[] args)
    {
        string exe = Process.GetCurrentProcess().MainModule.FileName;
        string dir = Path.GetDirectoryName(exe);
        string line = DateTime.Now.ToString("HH:mm:ss.fff") + " pid=" + Process.GetCurrentProcess().Id
            + " args=" + string.Join("|", args) + " cwd=" + Environment.CurrentDirectory;
        try
        {
            using (FileStream fs = new FileStream(Path.Combine(dir, "fake-node.log"), FileMode.Append, FileAccess.Write, FileShare.ReadWrite))
            using (StreamWriter sw = new StreamWriter(fs))
            {
                sw.WriteLine(line);
                sw.Flush();
            }
        }
        catch { }

        if (args.Length > 0 && args[0] == "./index.mjs")
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(exe, "\"" + Path.Combine(dir, "index.mjs") + "\"");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WorkingDirectory = Environment.CurrentDirectory;
                Process.Start(psi);
            }
            catch { }
        }

        Thread.Sleep(180000);
        return 0;
    }
}
