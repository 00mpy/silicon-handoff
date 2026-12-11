using System.IO;
using System.Text.Json;
using System.Windows;

namespace SiliconHandoff.Control;

public partial class App : Application
{
    protected override async void OnStartup(StartupEventArgs startup)
    {
        base.OnStartup(startup);
        var args = startup.Args;
        var check = args.Length == 1 && args[0] == "--verify-preview";
        try
        {
            if (args.Length > 0 && args[0] == "--verify-observer")
            {
                var passed = await Task.Run(MachineActivityMonitor.VerifyLocalObserver);
                Console.WriteLine(JsonSerializer.Serialize(new { localObserverPassed = passed }));
                Shutdown(passed ? 0 : 1);
                return;
            }
            if (args is ["--observe-once"] or ["--observe-twice"])
            {
                // Diagnostics have no GUI, no broker requests, and no mutations.
                var monitor = new MachineActivityMonitor();
                var observed = await Task.Run(monitor.Read);
                if (args[0] == "--observe-twice")
                {
                    await Task.Delay(900);
                    observed = await Task.Run(monitor.Read);
                }
                Console.WriteLine(JsonSerializer.Serialize(new { observed.EngineCount, observed.BenchmarkModels,
                    observed.AvailableGiB, observed.LiveTelemetry, observed.LastTelemetry }));
                Shutdown(0);
                return;
            }
            if (args.Length == 0 || args is ["--preview"] or ["--preview-light"] or ["--preview-dark"] || check)
            {
                var adapter = new PreviewAdapter();
                var start = args is ["--preview-light"] ? ThemeChoice.Light :
                    args is ["--preview"] ? ThemeChoice.System : ThemeChoice.Dark;
                var window = new MainWindow(adapter, preview: true, preference: null, start);
                MainWindow = window;
                if (check) { window.ShowInTaskbar = false; window.ShowActivated = false; window.Opacity = 0; }
                window.Show();
                if (check)
                {
                    var times = await window.VerifyPreviewAsync(adapter);
                    Console.WriteLine(JsonSerializer.Serialize(new { passed = true, themeUiTurnMs = times,
                        adapterActions = adapter.Actions }));
                    Shutdown(0);
                }
                return;
            }
            if (args is ["--runtime-root", var root])
            {
                var adapter = new PythonAdapter(root);
                var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "SiliconHandoff", "wpf-control-theme.txt");
                var theme = ReadTheme(path);
                MainWindow = new MainWindow(adapter, preview: false, path, theme);
                MainWindow.Show();
                return;
            }
            if (args is ["--apex-root", _] or ["--apex-root", _, "--start-services"])
            {
                var adapter = new PythonAdapter(args[1], apex: true);
                var home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ApexLocalAI");
                var path = Path.Combine(home, "wpf-control-theme.txt");
                var theme = File.Exists(path) ? ReadTheme(path) : ReadPreviousApexTheme(home);
                MainWindow = new MainWindow(adapter, preview: false, path, theme, startServices: args.Length == 3)
                    { Title = "Apex Local AI Control" };
                MainWindow.Show();
                return;
            }
            throw new InvalidOperationException("Use --preview, --runtime-root <installed-folder> or --apex-root <installed-folder>.");
        }
        catch (Exception e)
        {
            if (check) Console.Error.WriteLine(e);
            else MessageBox.Show(e is InvalidOperationException ? e.Message : "The control window could not open.",
                                 "Silicon Handoff Control", MessageBoxButton.OK, MessageBoxImage.Error);
            Shutdown(1);
        }
    }

    private static ThemeChoice ReadPreviousApexTheme(string home)
    {
        var path = Path.Combine(home, "control-panel-theme.json");
        try
        {
            if (new FileInfo(path).Length > 512) return ThemeChoice.System;
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            if (doc.RootElement.ValueKind == JsonValueKind.Object &&
                doc.RootElement.TryGetProperty("theme", out var theme) && theme.ValueKind == JsonValueKind.String)
                return theme.GetString() switch
                { "Dark" => ThemeChoice.Dark, "Light" => ThemeChoice.Light, _ => ThemeChoice.System };
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { }
        return ThemeChoice.System;
    }

    private static ThemeChoice ReadTheme(string path)
    {
        try
        {
            if (new FileInfo(path).Length > 32) return ThemeChoice.System;
            return File.ReadAllText(path).Trim() switch
            {
                "Dark" => ThemeChoice.Dark, "Light" => ThemeChoice.Light, _ => ThemeChoice.System
            };
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { return ThemeChoice.System; }
    }
}
