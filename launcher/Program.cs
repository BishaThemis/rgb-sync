// RGB Sync.exe: makes sure the background lighting app runs, then opens the settings window
// (the local settings page in a chromeless Edge app window).
using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Threading;

static class Program
{
    const string Url = "http://127.0.0.1:47820/";

    [STAThread]
    static void Main()
    {
        string root = AppContext.BaseDirectory;
        string appDir = Path.Combine(root, "rgbsync");
        if (!Running())
        {
            StartBackground(appDir);
            for (int i = 0; i < 40 && !Running(); i++) Thread.Sleep(250);
        }
        OpenWindow();
    }

    static bool Running()
    {
        try
        {
            using var http = new HttpClient { Timeout = TimeSpan.FromMilliseconds(600) };
            return http.GetAsync(Url + "api/status").Result.IsSuccessStatusCode;
        }
        catch { return false; }
    }

    static void StartBackground(string appDir)
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string pythonw = Path.Combine(local, @"Microsoft\WindowsApps\pythonw.exe");
        if (!File.Exists(pythonw)) pythonw = "pythonw.exe";
        Process.Start(new ProcessStartInfo
        {
            FileName = pythonw,
            Arguments = "\"" + Path.Combine(appDir, "app.py") + "\"",
            WorkingDirectory = appDir,
            UseShellExecute = false,
            CreateNoWindow = true,
        });
    }

    static void OpenWindow()
    {
        string[] candidates =
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Microsoft\Edge\Application\msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Microsoft\Edge\Application\msedge.exe"),
        };
        string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RGBSync", "window");
        foreach (var edge in candidates)
        {
            if (!File.Exists(edge)) continue;
            Process.Start(new ProcessStartInfo
            {
                FileName = edge,
                Arguments = $"--app={Url} --window-size=1000,740 --user-data-dir=\"{profile}\" --no-first-run --disable-features=Translate",
                UseShellExecute = false,
            });
            return;
        }
        Process.Start(new ProcessStartInfo { FileName = Url, UseShellExecute = true });  // fallback: default browser
    }
}
