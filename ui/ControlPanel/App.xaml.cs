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
            if (args.Length == 0 || args is ["--preview"] or ["--preview-light"] or ["--preview-dark"] || check)
            {
                var adapter = new PreviewAdapter();
                var start = args is ["--preview-light"] ? ThemeChoice.Light :
                    args is ["--preview"] ? ThemeChoice.System : ThemeChoice.Dark;
                var window = new MainWindow(adapter, preview: true, preference: null, start);
                MainWindow = window;
                if (check) window.ShowInTaskbar = false;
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
            throw new InvalidOperationException("Use --preview, --preview-light or --runtime-root <installed-folder>.");
        }
        catch (Exception e)
        {
            if (check) Console.Error.WriteLine(e);
            else MessageBox.Show(e is InvalidOperationException ? e.Message : "The control window could not open.",
                                 "Silicon Handoff Control", MessageBoxButton.OK, MessageBoxImage.Error);
            Shutdown(1);
        }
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
