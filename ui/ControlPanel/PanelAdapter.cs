using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace SiliconHandoff.Control;

internal enum PanelCommand { Status, Start, Stop, Restart, Open, Web, Release, Save }

internal sealed record IdleSettings(
    [property: JsonPropertyName("mode")] string Mode,
    [property: JsonPropertyName("seconds")] int Seconds,
    [property: JsonPropertyName("minutes_max")] int CapMinutes,
    [property: JsonPropertyName("expected_broker_pid")] int OwnerPid)
{
    internal static IdleSettings? Parse(bool adaptive, string seconds, string cap, int owner)
    {
        if (owner <= 0 ||
            !int.TryParse(seconds, NumberStyles.None, CultureInfo.InvariantCulture, out var secs) ||
            !int.TryParse(cap, NumberStyles.None, CultureInfo.InvariantCulture, out var mins) ||
            secs is < 60 or > 1800 || mins is < 2 or > 30)
            return null;
        return new(adaptive ? "adaptive" : "fixed", secs, mins, owner);
    }
}

internal sealed record PanelStatus
{
    [JsonPropertyName("broker_pid")] public int BrokerPid { get; init; }
    [JsonPropertyName("model_state")] public string Model { get; init; } = "unloaded";
    [JsonPropertyName("model")] public string? ModelId { get; init; }
    [JsonPropertyName("opencode")] public string OpenCode { get; init; } = "stopped";
    [JsonPropertyName("active")] public int Active { get; init; }
    [JsonPropertyName("available_gib")] public double? AvailableGiB { get; init; }
    [JsonPropertyName("idle_mode")] public string IdleMode { get; init; } = "adaptive";
    [JsonPropertyName("requested_seconds")] public int RequestedSeconds { get; init; } = 300;
    [JsonPropertyName("cap_minutes")] public int CapMinutes { get; init; } = 15;
    [JsonPropertyName("idle_seconds")] public int IdleSeconds { get; init; } = 300;
    [JsonPropertyName("idle_for_seconds")] public int IdleForSeconds { get; init; }
    [JsonPropertyName("message")] public string? Message { get; init; }
    [JsonPropertyName("error")] public string? Error { get; init; }
}

internal interface IPanelAdapter
{
    Task<PanelStatus> RunAsync(PanelCommand command, IdleSettings? settings = null);
}

internal sealed class PreviewAdapter : IPanelAdapter
{
    internal int Calls { get; private set; }
    internal int Actions { get; private set; }
    private PanelStatus _state = new() { BrokerPid = 1, OpenCode = "running", AvailableGiB = 16.0 };
    private int _nextPid = 1;

    public async Task<PanelStatus> RunAsync(PanelCommand command, IdleSettings? settings = null)
    {
        Calls++;
        if (command == PanelCommand.Status) return _state;
        Actions++;
        await Task.Delay(140);
        _state = command switch
        {
            PanelCommand.Start or PanelCommand.Open => _state with {
                BrokerPid = _state.BrokerPid > 0 ? _state.BrokerPid : ++_nextPid, OpenCode = "running" },
            PanelCommand.Stop => _state with { BrokerPid = 0, OpenCode = "stopped", Model = "unloaded" },
            PanelCommand.Restart => _state with { BrokerPid = ++_nextPid, OpenCode = "running", Model = "unloaded" },
            PanelCommand.Release => _state with { Model = "unloaded", ModelId = null },
            PanelCommand.Web when _state.OpenCode == "running" => _state,
            PanelCommand.Save when settings is not null && settings.OwnerPid == _state.BrokerPid =>
                _state with { IdleMode = settings.Mode, RequestedSeconds = settings.Seconds,
                              CapMinutes = settings.CapMinutes, IdleSeconds = settings.Seconds },
            _ => throw new InvalidOperationException("The preview rejected this action.")
        };
        return _state;
    }
}

internal sealed class PythonAdapter : IPanelAdapter, IDisposable
{
    private readonly string _python;
    private readonly string _helper;
    private readonly bool _apex;
    private Process? _worker;

    internal PythonAdapter(string runtime, bool apex = false)
    {
        _apex = apex;
        if (!Path.IsPathFullyQualified(runtime))
            throw new InvalidOperationException("Use the full path to the installed local runtime.");
        var root = Path.GetFullPath(runtime);
        var services = Path.Combine(root, "ReviewBridge", "jobs-v2", "service-manager");
        var marker = apex ? Path.Combine(services, "enabled-for-jobs") : Path.Combine(root, ".silicon-handoff-runtime");
        var markerText = apex ? "local managed broker; Python runner v2.1" : "silicon-handoff runtime v1";
        _python = Path.Combine(root, "NPU-Bench", "2026-12-08-portable", "venv", "Scripts", "python.exe");
        _helper = Path.Combine(services, "native_control.py");
        if (!File.Exists(marker) || new FileInfo(marker).Length > 96 ||
            File.ReadAllText(marker).Trim() != markerText ||
            !File.Exists(_python) || !File.Exists(_helper))
            throw new InvalidOperationException("This installation does not have the native control helper. Open the preview instead.");
    }

    private Process StartWorker()
    {
        var info = new ProcessStartInfo(_python)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            WorkingDirectory = Path.GetDirectoryName(_helper)!
        };
        info.ArgumentList.Add("-I");
        info.ArgumentList.Add("-B");
        info.ArgumentList.Add(_helper);
        info.ArgumentList.Add(_apex ? "--stdio-apex" : "--stdio");
        var worker = Process.Start(info) ?? throw new InvalidOperationException("Could not start the local control helper.");
        worker.ErrorDataReceived += (_, _) => { }; // Drain diagnostics; never display raw stderr.
        worker.BeginErrorReadLine();
        return worker;
    }

    public async Task<PanelStatus> RunAsync(PanelCommand command, IdleSettings? settings = null)
    {
        if ((command == PanelCommand.Save) != (settings is not null))
            throw new InvalidOperationException("Missing or unexpected settings.");
        // One trusted, windowless worker retains the broker-owner cache. The
        // window serializes requests. Only the broker handles real lifecycle changes.
        if (_worker is { HasExited: true }) DropWorker(terminate: false);
        var pipe = _worker ??= StartWorker();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(100));
        string payload = JsonSerializer.Serialize(new { command = command.ToString().ToLowerInvariant(), settings });
        PanelStatus result;
        try
        {
            await pipe.StandardInput.WriteLineAsync(payload.AsMemory(), timeout.Token);
            await pipe.StandardInput.FlushAsync(timeout.Token);
            var response = await ReadReplyAsync(pipe.StandardOutput, timeout.Token);
            result = JsonSerializer.Deserialize<PanelStatus>(response)
                ?? throw new IOException("The control reply was empty.");
        }
        catch (Exception e) when (e is OperationCanceledException or IOException or JsonException)
        {
            DropWorker(terminate: true);
            // Never retry a mutation automatically: the broker may have received it.
            throw new InvalidOperationException("The local control request did not finish. Check the refreshed status before retrying.");
        }
        if (result.Error is not null) throw new InvalidOperationException(result.Error);
        return result;
    }

    private static async Task<string> ReadReplyAsync(StreamReader reader, CancellationToken cancellation)
    {
        var text = new StringBuilder();
        var buffer = new char[1];
        while (text.Length < 16384 && await reader.ReadAsync(buffer.AsMemory(), cancellation) != 0)
        {
            if (buffer[0] == '\n') return text.ToString();
            text.Append(buffer[0]);
        }
        throw new IOException("Missing or oversized control reply.");
    }

    private void DropWorker(bool terminate)
    {
        var worker = _worker;
        _worker = null;
        if (worker is null) return;
        try
        {
            if (terminate && !worker.HasExited) worker.Kill(); // Never kill service children.
            worker.StandardInput.Close();
        }
        catch (Exception e) when (e is IOException or InvalidOperationException or System.ComponentModel.Win32Exception)
        { }
        finally { worker.Dispose(); }
    }

    public void Dispose() => DropWorker(terminate: false);
}
