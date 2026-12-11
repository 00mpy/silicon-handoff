using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace SiliconHandoff.Control;

internal enum ThemeChoice { System, Light, Dark }

public partial class MainWindow : Window
{
    private readonly IPanelAdapter _adapter;
    private readonly MachineActivityMonitor? _monitor;
    private Task<MachineActivity>? _machinePoll;
    private MachineActivity _machine = new(0, [], null);
    private readonly string? _preference;
    private readonly DispatcherTimer _poll;
    private readonly SemaphoreSlim _serial = new(1, 1);
    private bool _requestActive, _closing, _modelBusy, _openCodeRunning;
    private TextBlock? _activeNotice;
    private int _ownerPid;
    private int _fieldsOwner;
    private ThemeChoice? _appliedTheme;
    private static readonly DependencyProperty HoverFill = AccentSource(nameof(HoverFill));
    private static readonly DependencyProperty HoverText = AccentSource(nameof(HoverText));
    private static readonly DependencyProperty HoverBorder = AccentSource(nameof(HoverBorder));
    private ResourceDictionary _hoverOverrides = new();
    private (Brush? Fill, Brush? Text, Brush? Border) _appliedHover;
    private bool _hoverPending;

    private static DependencyProperty AccentSource(string name) =>
        DependencyProperty.Register(name, typeof(Brush), typeof(MainWindow),
            new PropertyMetadata(null, (element, _) => ((MainWindow)element).QueueHoverResources()));

    private void ContrastChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(SystemParameters.HighContrast))
            QueueHoverResources();
    }

    private void QueueHoverResources()
    {
        if (!Dispatcher.CheckAccess())
        {
            _ = Dispatcher.InvokeAsync(QueueHoverResources);
            return;
        }
        if (_hoverPending || _closing) return;
        _hoverPending = true;
        _ = Dispatcher.InvokeAsync(() =>
        {
            _hoverPending = false;
            if (!_closing) UpdateHoverResources(SystemParameters.HighContrast);
        }, DispatcherPriority.DataBind);
    }

    private void UpdateHoverResources(bool contrastTheme)
    {
        // The Fluent template still owns normal, pressed, disabled and focus
        // states. Only the pointer-over brushes of this window are remapped.
        var next = contrastTheme ? default : (
            GetValue(HoverFill) as Brush,
            GetValue(HoverText) as Brush,
            GetValue(HoverBorder) as Brush);
        if (_appliedHover == next) return;
        _appliedHover = next;
        var resources = new ResourceDictionary();
        if (next.Item1 is not null && next.Item2 is not null && next.Item3 is not null)
        {
            resources["ButtonBackgroundPointerOver"] = next.Item1;
            resources["ButtonForegroundPointerOver"] = next.Item2;
            resources["ButtonBorderBrushPointerOver"] = next.Item3;
        }
        var merged = Resources.MergedDictionaries;
        int index = merged.IndexOf(_hoverOverrides);
        _hoverOverrides = resources;
        if (index < 0) merged.Add(resources);
        else merged[index] = resources;
    }

    internal MainWindow(IPanelAdapter adapter, bool preview, string? preference, ThemeChoice initial,
                        bool startServices = false)
    {
        _adapter = adapter;
        _monitor = preview ? null : new();
        if (preview) _machine = new(0, [], 16);
        _preference = preference;
        InitializeComponent();
        // Keep the ICO decoder attached so WPF can choose correctly sized
        // window icons instead of rescaling the first (16 px) frame.
        Icon = BitmapFrame.Create(new Uri("pack://application:,,,/SiliconHandoff.Control;component/silicon-handoff.ico"));
        if (preview)
        {
            Title += " | WPF preview";
            Subtitle.Text = "Preview only. Services, memory and settings below are simulated.";
        }
        _poll = new DispatcherTimer(TimeSpan.FromSeconds(2), DispatcherPriority.Background,
            async (_, _) => await RefreshAsync(), Dispatcher);
        _poll.Stop();
        SetResourceReference(HoverFill, "AccentButtonBackgroundPointerOver");
        SetResourceReference(HoverText, "AccentButtonForegroundPointerOver");
        SetResourceReference(HoverBorder, "AccentButtonBorderBrushPointerOver");
        SystemParameters.StaticPropertyChanged += ContrastChanged;
        ThemePicker.SelectedIndex = (int)initial;
        QueueHoverResources();
        UpdateControls();
        Loaded += async (_, _) =>
        {
            if (startServices) await ExecuteAsync(PanelCommand.Start, announceSuccess: false);
            else await RefreshAsync();
            if (!_closing) _poll.Start();
        };
        Closing += (_, args) =>
        {
            if (!_requestActive) return;
            args.Cancel = true;
            if (_activeNotice is not null)
                _activeNotice.Text = "Wait for the current operation to finish before closing.";
        };
        Closed += (_, _) =>
        {
            _closing = true;
            SystemParameters.StaticPropertyChanged -= ContrastChanged;
            _poll.Stop();
            if (_adapter is IDisposable disposable) disposable.Dispose();
        };
    }

    private void ThemeChanged(object sender, SelectionChangedEventArgs e)
    {
        if (ThemePicker.SelectedIndex is < 0 or > 2) return;
        var choice = (ThemeChoice)ThemePicker.SelectedIndex;
        if (_appliedTheme == choice) return;
        _appliedTheme = choice;
        ThemeNotice.Text = "";
        // One first-party resource/theme switch. No widget recolouring loop,
        // process launch or debounce interval on the UI thread.
#pragma warning disable WPF0001
        Application.Current.ThemeMode = choice switch
        {
            ThemeChoice.Light => ThemeMode.Light,
            ThemeChoice.Dark => ThemeMode.Dark,
            _ => ThemeMode.System
        };
#pragma warning restore WPF0001
        if (IsLoaded && _preference is not null)
            _ = SaveThemeAsync(_preference, choice);
    }

    private readonly SemaphoreSlim _themeWrites = new(1, 1);

    private async Task SaveThemeAsync(string path, ThemeChoice choice)
    {
        await _themeWrites.WaitAsync();
        try
        {
            await Task.Run(() =>
            {
                var dir = Path.GetDirectoryName(path)!;
                Directory.CreateDirectory(dir);
                var temp = Path.Combine(dir, Path.GetRandomFileName());
                try
                {
                    File.WriteAllText(temp, choice.ToString());
                    File.Move(temp, path, overwrite: true);
                }
                finally { File.Delete(temp); }
            });
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            if (!_closing) ThemeNotice.Text = "Theme applied, but the preference could not be saved.";
        }
        finally { _themeWrites.Release(); }
    }

    private async Task RefreshAsync()
    {
        if (_closing || _requestActive || !_serial.Wait(0)) return;
        try
        {
            await RefreshMachineAsync();
            var status = await _adapter.RunAsync(PanelCommand.Status);
            if (!_closing) ApplyStatus(status);
        }
        catch
        {
            if (!_closing)
            {
                _ownerPid = 0;
                _openCodeRunning = false;
                ServiceText.Text = "Could not verify local service status.";
                _modelBusy = false;
                RenderMachine(null);
            }
        }
        finally
        {
            _serial.Release();
            if (!_closing) UpdateControls();
        }
    }

    private async void ServiceAction(object sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string name } && Enum.TryParse<PanelCommand>(name, out var action))
            await ExecuteAsync(action);
    }

    private async void SaveSettings(object sender, RoutedEventArgs e)
    {
        if (_ownerPid <= 0) return;
        var settings = IdleSettings.Parse(Adaptive.IsChecked == true, IdleSeconds.Text, MaximumMinutes.Text, _ownerPid);
        if (settings is null)
        {
            SettingsNotice.Text = "Use whole numbers: 60–1800 seconds and 2–30 maximum minutes.";
            return;
        }
        await ExecuteAsync(PanelCommand.Save, settings);
    }

    private async Task ExecuteAsync(PanelCommand command, IdleSettings? settings = null, bool announceSuccess = true)
    {
        if (_closing || _requestActive) return;
        var notice = command == PanelCommand.Save ? SettingsNotice : ServicesNotice;
        _activeNotice = notice;
        _requestActive = true;
        UpdateControls();
        notice.Text = command switch
        {
            PanelCommand.Start => "Starting services...",
            PanelCommand.Stop => "Stopping services...",
            PanelCommand.Restart => "Restarting services...",
            PanelCommand.Open => "Opening the OpenCode console...",
            PanelCommand.Web => "Opening the local OpenCode web address...",
            PanelCommand.Release => "Releasing model memory...",
            PanelCommand.Save => "Saving idle settings...",
            _ => ""
        };
        await _serial.WaitAsync();
        try
        {
            if (_closing) return;
            if (settings is not null && _ownerPid != settings.OwnerPid)
                throw new InvalidOperationException("The local service changed before saving. Check the settings and try again.");
            var status = await _adapter.RunAsync(command, settings);
            if (!_closing)
            {
                ApplyStatus(status, command == PanelCommand.Save);
                notice.Text = status.Message ?? (announceSuccess ? command switch
                {
                    PanelCommand.Start => "Services started.",
                    PanelCommand.Stop => "Services stopped.",
                    PanelCommand.Restart => "Services restarted.",
                    PanelCommand.Open => "OpenCode launched.",
                    PanelCommand.Web => "Web address opened. Browser authorisation is required.",
                    PanelCommand.Release => "Model memory released.",
                    PanelCommand.Save => "Idle settings saved.",
                    _ => ""
                } : "");
            }
        }
        catch (Exception e)
        {
            if (!_closing) notice.Text = e is InvalidOperationException
                ? e.Message : "The local operation did not complete. Check the service status and try again.";
        }
        finally
        {
            _serial.Release();
            _activeNotice = null;
            _requestActive = false;
            if (!_closing) UpdateControls();
        }
    }

    private async Task RefreshMachineAsync()
    {
        if (_monitor is null) return;
        // Never stall the panel or queue more queries if Windows WMI is slow.
        var poll = _machinePoll ??= Task.Run(_monitor.Read);
        try
        {
            _machine = await poll.WaitAsync(TimeSpan.FromMilliseconds(300));
            _machinePoll = null;
        }
        catch (TimeoutException) { }
        catch (Exception e) when (e is InvalidOperationException or Win32Exception or UnauthorizedAccessException)
        {
            _machine = new(0, [], null);
            _machinePoll = null;
        }
    }

    private void RenderMachine(PanelStatus? managed)
    {
        WorkloadText.Text = _machine.Describe(managed);
        LiveTelemetryText.Text = _machine.LiveTelemetry;
        LastTelemetryText.Text = _machine.LastTelemetry;
        ModelText.Text = MachineActivity.ManagedModel(managed);
        var available = _machine.AvailableGiB ?? managed?.AvailableGiB;
        MemoryText.Text = available is double free
            ? $"Available system memory: {free:N1} GiB"
            : "Available system memory: unavailable";
    }

    private void ApplyStatus(PanelStatus status, bool refreshFields = false)
    {
        _ownerPid = status.BrokerPid;
        _openCodeRunning = _ownerPid > 0 && status.OpenCode == "running";
        _modelBusy = status.Active > 0 || status.Model == "starting";
        RenderMachine(status);
        if (_ownerPid <= 0)
        {
            _fieldsOwner = 0;
            ServiceText.Text = "Services stopped";
            return;
        }
        ServiceText.Text = $"Services running  ·  OpenCode: {status.OpenCode}";
        if (_ownerPid == _fieldsOwner && !refreshFields) return;
        _fieldsOwner = _ownerPid;
        Adaptive.IsChecked = status.IdleMode == "adaptive";
        IdleSeconds.Text = status.RequestedSeconds.ToString(CultureInfo.InvariantCulture);
        MaximumMinutes.Text = status.CapMinutes.ToString(CultureInfo.InvariantCulture);
    }

    private void UpdateControls()
    {
        var ready = !_requestActive;
        OpenButton.IsEnabled = StartButton.IsEnabled = ready;
        WebButton.IsEnabled = ready && _openCodeRunning;
        StopButton.IsEnabled = RestartButton.IsEnabled = ReleaseButton.IsEnabled = ready && _ownerPid > 0 && !_modelBusy;
        Adaptive.IsEnabled = IdleSeconds.IsEnabled = MaximumMinutes.IsEnabled = SaveButton.IsEnabled = ready && _ownerPid > 0;
    }

    private void VerifyServicesHeader()
    {
        double originalWidth = Width;
        try
        {
            foreach (double width in new[] { originalWidth, MinWidth })
            {
                Width = width;
                UpdateLayout();
                var title = ServicesTitle.TranslatePoint(new Point(), ServicesContent);
                var launchers = OpenCodeActions.TranslatePoint(new Point(), ServicesContent);
                var console = OpenButton.TranslatePoint(new Point(), ServicesContent);
                var web = WebButton.TranslatePoint(new Point(), ServicesContent);
                var start = StartButton.TranslatePoint(new Point(), ServicesContent);
                if (title.X + ServicesTitle.ActualWidth + 12 > launchers.X ||
                    launchers.X + OpenCodeActions.ActualWidth > ServicesContent.ActualWidth + 1 ||
                    launchers.Y + OpenCodeActions.ActualHeight >= start.Y ||
                    web.X < console.X + OpenButton.ActualWidth + 4 ||
                    ServicesHeader.ActualWidth <= OpenCodeActions.ActualWidth)
                    throw new InvalidOperationException("Both OpenCode launchers must fit separately at the top right.");
            }
        }
        finally { Width = originalWidth; UpdateLayout(); }
    }

    private void VerifyStableStatusLayout()
    {
        var controls = new FrameworkElement[] { ServicesCard, SettingsCard, StartButton, ReleaseButton, SaveButton };
        Rect[] Bounds()
        {
            UpdateLayout();
            return controls.Select(c => new Rect(c.TranslatePoint(new Point(), PanelScroll), c.RenderSize)).ToArray();
        }
        double width = Width;
        var original = (ServiceText.Text, WorkloadText.Text, LiveTelemetryText.Text, LastTelemetryText.Text, ModelText.Text, MemoryText.Text, ServicesNotice.Text, SettingsNotice.Text);
        try
        {
            foreach (double testWidth in new[] { width, MinWidth })
            {
                Width = testWidth;
                ServiceText.Text = "Checking local services.";
                WorkloadText.Text = LiveTelemetryText.Text = LastTelemetryText.Text = ModelText.Text = MemoryText.Text = ServicesNotice.Text = SettingsNotice.Text = "";
                var initial = Bounds();
                ServiceText.Text = "Services running; OpenCode: running";
                WorkloadText.Text = "Benchmark server: qwen-iq2-s";
                LiveTelemetryText.Text = "Live: GPU observed + CPU process active · Ingest 500.0 tok/s · Generation 40.0 tok/s";
                LastTelemetryText.Text = "Last: Benchmark qwen-iq2-s · Ingest 500.0 tok/s · Generation 40.0 tok/s";
                ModelText.Text = "OpenCode model: unloaded";
                MemoryText.Text = "Available system memory: 19.5 GiB";
                ServicesNotice.Text = "The model belongs to another session and was not stopped.";
                SettingsNotice.Text = "Could not verify the saved settings. Check the panel before retrying.";
                if (!initial.SequenceEqual(Bounds()))
                    throw new InvalidOperationException($"Status text moved a card or control at width {testWidth}.");
                ServicesNotice.Text = SettingsNotice.Text = "";
                if (!initial.SequenceEqual(Bounds()))
                    throw new InvalidOperationException($"Clearing status moved a card or control at width {testWidth}.");
            }
        }
        finally
        {
            Width = width;
            (ServiceText.Text, WorkloadText.Text, LiveTelemetryText.Text, LastTelemetryText.Text, ModelText.Text, MemoryText.Text, ServicesNotice.Text, SettingsNotice.Text) = original;
            UpdateLayout();
        }
    }

    private void VerifyWorkloadSummary()
    {
        var sample = new MachineActivity(1, ["qwen-iq2-s"], 19.5);
        var saved = _machine;
        try
        {
            _machine = sample;
            RenderMachine(new PanelStatus { BrokerPid = 1, Model = "unloaded", IdleForSeconds = 123 });
            if (WorkloadText.Text != "Benchmark server: qwen-iq2-s" || ModelText.Text.Contains("idle:", StringComparison.OrdinalIgnoreCase) ||
                !MemoryText.Text.StartsWith("Available system memory:"))
                throw new InvalidOperationException("A running benchmark was hidden by OpenCode idle status.");
            RenderMachine(new PanelStatus());
            if (WorkloadText.Text != "Benchmark server: qwen-iq2-s" || !MemoryText.Text.Contains("GiB"))
                throw new InvalidOperationException("Monitoring depended on OpenCode being started.");
            _machine = new(1, [], 19.5);
            RenderMachine(new PanelStatus { BrokerPid = 1, Model = "loaded", ModelId = "bonsai-2.5-27b", IdleForSeconds = 48 });
            if (!ModelText.Text.Contains("OpenCode idle: 48s") || !ModelText.Text.Contains("(bonsai-2.5-27b)"))
                throw new InvalidOperationException("The OpenCode idle timer or loaded-model alias was missing.");
            RenderMachine(new PanelStatus { BrokerPid = 1, Model = "unloaded", ModelId = "bonsai-2.5-27b" });
            if (ModelText.Text.Contains("bonsai-2.5-27b"))
                throw new InvalidOperationException("An unloaded model must not show the configured alias.");
            RenderMachine(new PanelStatus { BrokerPid = 1, Model = "loaded", ModelId = @"fixture\not-a-model.gguf" });
            if (ModelText.Text.Contains("fixture") || ModelText.Text.Contains(".gguf"))
                throw new InvalidOperationException("A model path must not be presented as an alias.");
            RenderMachine(new PanelStatus { BrokerPid = 1, Model = "loaded", Active = 2, IdleForSeconds = 48 });
            if (ModelText.Text.Contains("idle:") || !WorkloadText.Text.Contains("processing"))
                throw new InvalidOperationException("Active OpenCode showed an idle timer.");
            var command = "llama-server.exe --alias qwen-iq2-s --host 127.0.0.1 " +
                "--api-key-file \"C:\\Temporary Files\\silicon-handoff-warm-engine-abc123\\local.key\" --no-cache-prompt --offline";
            if (MachineActivityMonitor.ParseBenchmarkAlias(command) != "qwen-iq2-s" ||
                MachineActivityMonitor.ParseBenchmarkAlias(command + " --alias bonsai-q2") is not null ||
                MachineActivityMonitor.ParseBenchmarkAlias(command.Replace("local.key", "private.key")) is not null ||
                MachineActivityMonitor.ParseBenchmarkAlias(command.Replace("qwen-iq2-s", "not-a-benchmark-model")) is not null)
                throw new InvalidOperationException("Benchmark process identity checks failed.");
        }
        finally
        {
            _machine = saved;
            RenderMachine(new PanelStatus { BrokerPid = 1 });
        }
    }

    private static void VerifyTelemetryLabels()
    {
        var last = MachineActivityMonitor.DescribeLive(null, false, false, false, true);
        if (last.Contains("GPU observed") || last.Contains("CPU process active") || last.Contains("tok/s"))
            throw new InvalidOperationException("Benchmark detection alone must not invent live metrics.");
        var reading = new InferenceSample(1, "broker", 1, 2, "bonsai-2.5-27b", "generating", null,
            new() { ["prompt_per_second"] = 240, ["predicted_per_second"] = 22 }, 1, 2);
        string live = MachineActivityMonitor.DescribeLive(reading, true, true, true, false);
        if (!live.Contains("GPU observed") || !live.Contains("NPU ranking") ||
            !live.Contains("Ingest") || !live.Contains("Generation") || !live.Contains("tok/s"))
            throw new InvalidOperationException("Missing live throughput or verified device labels.");

        string dir = System.IO.Directory.CreateTempSubdirectory("sh-local-timing-test-").FullName;
        string log = System.IO.Path.Combine(dir, "engine.log");
        try
        {
            var reader = new BenchmarkTimings();
            var now = DateTime.UtcNow;
            System.IO.File.WriteAllText(log,
                "prompt eval time = 10.00 ms / 10 tokens ( 1.00 ms per token, 100.00 tokens per second)\n" +
                "       eval time = 20.00 ms / 10 tokens ( 2.00 ms per token, 50.00 tokens per second)\n" +
                "prompt eval time = 10.00 ms / 20 tokens ( 0.50 ms per token, 200.00 tokens per second)\n");
            reader.Sample("qwen-iq2-xs", log, now);
            var first = reader.Last;
            if (first?.Rate("prompt_per_second") != 100 || first.Rate("predicted_per_second") != 50)
                throw new InvalidOperationException("Benchmark reader paired timings from different generations.");
            System.IO.File.AppendAllText(log, "Server log with no timing result.\n");
            reader.Sample("qwen-iq2-xs", log, now);
            if (!ReferenceEquals(reader.Last, first))
                throw new InvalidOperationException("A non-timing event republished an old result.");
        }
        finally
        {
            System.IO.File.Delete(log);
            System.IO.Directory.Delete(dir);
        }
    }

    internal async Task<double[]> VerifyPreviewAsync(PreviewAdapter adapter)
    {
        // The same native selectors and application resources used in the preview.
        await RefreshAsync();
        VerifyServicesHeader();
        VerifyStableStatusLayout();
        VerifyWorkloadSummary();
        VerifyTelemetryLabels();
        if (Icon is not BitmapFrame { Decoder: { } decoder } ||
            !new[] { 16, 20, 24, 32, 40, 48, 64, 96, 128, 256 }.All(
                size => decoder.Frames.Any(f => f.PixelWidth == size && f.PixelHeight == size)))
            throw new InvalidOperationException("The window icon did not retain its Windows size variants.");
        var times = new List<double>();
        ThemePicker.SelectedIndex = (int)ThemeChoice.Dark;
        await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.ApplicationIdle);
        var initialActions = adapter.Actions;
        foreach (var choice in new[] { ThemeChoice.Light, ThemeChoice.Dark, ThemeChoice.System })
        {
            var start = Stopwatch.GetTimestamp();
            ThemePicker.SelectedIndex = (int)choice;
            await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Loaded);
            times.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
            if (TryFindResource("SolidBackgroundFillColorBaseBrush") is not SolidColorBrush brush)
                throw new InvalidOperationException("The Fluent background resource was not loaded.");
            if (!SystemParameters.HighContrast &&
                (choice == ThemeChoice.Dark && brush.Color.R >= 100 ||
                 choice == ThemeChoice.Light && brush.Color.R <= 155))
                throw new InvalidOperationException("The Fluent resource did not follow the selected theme.");
            if (TryFindResource("AccentButtonStyle") is not Style accentStyle || OpenButton.Style == accentStyle ||
                OpenButton.Template != StartButton.Template || WebButton.Template != OpenButton.Template)
                throw new InvalidOperationException("All action buttons must use the standard Fluent template.");
            if (!SystemParameters.HighContrast &&
                (!ReferenceEquals(TryFindResource("ButtonBackgroundPointerOver"), TryFindResource("AccentButtonBackgroundPointerOver")) ||
                 !ReferenceEquals(TryFindResource("ButtonForegroundPointerOver"), TryFindResource("AccentButtonForegroundPointerOver")) ||
                 _hoverOverrides.Count != 3))
                throw new InvalidOperationException("Hover colours did not follow the current Fluent accent.");
            UpdateHoverResources(contrastTheme: true);
            if (_hoverOverrides.Count != 0)
                throw new InvalidOperationException("Custom hover must not override Windows contrast themes.");
            UpdateHoverResources(SystemParameters.HighContrast);
        }
        if (adapter.Actions != initialActions) throw new InvalidOperationException("Theme switching called a service action.");
        if (IdleSettings.Parse(true, "59", "15", _ownerPid) is not null ||
            IdleSettings.Parse(false, "300", "31", _ownerPid) is not null)
            throw new InvalidOperationException("Out-of-range idle settings were not rejected.");
        await ExecuteAsync(PanelCommand.Stop);
        if (_ownerPid != 0 || SaveButton.IsEnabled || WebButton.IsEnabled || !OpenButton.IsEnabled)
            throw new InvalidOperationException("Stopped controls were not updated.");
        await ExecuteAsync(PanelCommand.Open);
        var settings = IdleSettings.Parse(false, "440", "12", _ownerPid)
            ?? throw new InvalidOperationException("Valid idle settings were rejected.");
        await ExecuteAsync(PanelCommand.Save, settings);
        if (_ownerPid <= 0 || Adaptive.IsChecked != false || IdleSeconds.Text != "440" || MaximumMinutes.Text != "12")
            throw new InvalidOperationException("Simulated idle settings did not persist.");
        if (ServicesNotice.Text != "OpenCode launched." || SettingsNotice.Text != "Idle settings saved.")
            throw new InvalidOperationException("Service and settings feedback did not stay with their own controls.");
        if (!WebButton.IsEnabled)
            throw new InvalidOperationException("Running OpenCode did not enable the web address action.");
        if (WebButton.Content is not "Open _Web Address" ||
            WebButton.ToolTip is not string tip || !tip.Contains("already be authorised") || !tip.Contains("use Open OpenCode"))
            throw new InvalidOperationException("The web address action must explain browser authorisation and the terminal fallback.");
        await ExecuteAsync(PanelCommand.Web);
        if (ServicesNotice.Text != "Web address opened. Browser authorisation is required." || _ownerPid != settings.OwnerPid)
            throw new InvalidOperationException("Opening the web address must not claim sign-in or change the service.");
        await ExecuteAsync(PanelCommand.Restart);
        if (_ownerPid == settings.OwnerPid || _ownerPid <= 0)
            throw new InvalidOperationException("The simulated broker identity did not change after restart.");
        await ExecuteAsync(PanelCommand.Release);
        if (adapter.Actions != initialActions + 6)
            throw new InvalidOperationException("The preview control count was wrong.");
        UpdateLayout();
        if (ServicesNotice.Text != "Model memory released." || PanelScroll.ScrollableHeight > 0.5)
            throw new InvalidOperationException($"Panel should fit with both notices visible; overflow {PanelScroll.ScrollableHeight:F1}.");
        double height = Height;
        Height = MinHeight;
        UpdateLayout();
        if (PanelScroll.ScrollableHeight <= 0)
            throw new InvalidOperationException("The panel should still scroll when resized too short.");
        Height = height;
        await ExecuteAsync(PanelCommand.Start, announceSuccess: false);
        if (ServicesNotice.Text != "")
            throw new InvalidOperationException("Automatic successful startup should not leave a redundant notice.");
        return [..times];
    }
}
