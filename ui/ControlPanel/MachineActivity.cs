using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace SiliconHandoff.Control;

internal sealed record MachineActivity(int EngineCount, string[] BenchmarkModels, double? AvailableGiB)
{
    internal string Describe(PanelStatus? managed)
    {
        if (BenchmarkModels.Length > 0)
            return "Benchmark server: " + string.Join(", ", BenchmarkModels);
        if (managed?.Active > 0) return "Local AI workload: OpenCode processing a request";
        if (managed?.Model == "starting") return "Local AI workload: OpenCode loading its model";
        var known = managed?.Model is "loaded" or "borrowed" ? 1 : 0;
        return EngineCount > known
            ? "Local AI workload: external llama.cpp server detected (activity unknown)"
            : "Local AI workload: none detected";
    }

    internal string LiveTelemetry { get; init; } = "Live: no verified inference activity\nIngest —  ·  Generation —";
    internal string LastTelemetry { get; init; } = "Last: no measured completion";

    internal static string ManagedModel(PanelStatus? status)
    {
        if (status is null) return "OpenCode model: status unavailable";
        if (status.BrokerPid <= 0) return "OpenCode model: services stopped";
        // Display bounded aliases only, never a model path or arbitrary status text.
        var alias = status.ModelId is { Length: > 0 and <= 64 } id &&
            Regex.IsMatch(id, @"\A[a-z0-9][a-z0-9-]*(?:\.[a-z0-9][a-z0-9-]*)*\z") ? $" ({id})" : "";
        return status.Model switch
        {
            "loaded" when status.Active == 0 =>
                $"OpenCode model: loaded{alias}  ·  OpenCode idle: {status.IdleForSeconds}s / {status.IdleSeconds}s",
            "loaded" => $"OpenCode model: loaded{alias}  ·  {status.Active} active requests",
            "starting" => "OpenCode model: loading",
            "borrowed" => $"OpenCode model: using an external model{alias}  ·  {status.Active} active requests",
            _ => "OpenCode model: unloaded"
        };
    }
}

internal sealed partial class MachineActivityMonitor
{
    private static readonly HashSet<string> BenchmarkIds = new(StringComparer.Ordinal)
    {
        "bonsai-ptq1", "bonsai-ptq1-mtp", "bonsai-q2", "bonsai-q2-mtp",
        "qwen-iq2-s", "qwen-iq2-xs", "qwen-iq2-xxs"
    };

    private readonly Dictionary<int, Entry> _seen = new();
    private readonly int _session = CurrentSession();
    private readonly GpuEngineSampler _gpu = new();
    private readonly WorkloadReader _workloads;
    private readonly BenchmarkTimings _bench = new();
    private readonly Dictionary<int, (DateTime Start, TimeSpan Cpu)> _cpu = new();
    private record Launch(string Alias, string? Log);
    private record Entry(DateTime Start, Launch? Benchmark, long LastChecked);
    internal MachineActivityMonitor() => _workloads = new(_session);

    private static int CurrentSession()
    {
        using var me = Process.GetCurrentProcess();
        return me.SessionId;
    }

    // No model endpoint or service action. Resolve command lines only when the
    // set of engine processes changes (bounded retries if WMI was unavailable).
    internal MachineActivity Read()
    {
        var alive = new Dictionary<int, DateTime>();
        bool cpuObserved = false;
        foreach (var process in Process.GetProcessesByName("llama-server"))
        {
            using (process)
            {
                try
                {
                    if (process.SessionId == _session && !process.HasExited)
                    {
                        var start = process.StartTime.ToUniversalTime();
                        alive[process.Id] = start;
                        var cpu = process.TotalProcessorTime;
                        if (_cpu.TryGetValue(process.Id, out var prior) && prior.Start == start &&
                            (cpu - prior.Cpu).TotalMilliseconds >= 16)
                            cpuObserved = true;
                        _cpu[process.Id] = (start, cpu);
                    }
                }
                catch (Exception e) when (e is InvalidOperationException or Win32Exception) { }
            }
        }
        foreach (var pid in _seen.Keys.Where(pid => !alive.ContainsKey(pid)).ToArray()) _seen.Remove(pid);
        foreach (var pid in _cpu.Keys.Where(pid => !alive.ContainsKey(pid)).ToArray()) _cpu.Remove(pid);
        var now = Stopwatch.GetTimestamp();
        var newIds = alive.Where(item => !_seen.TryGetValue(item.Key, out var e) || e.Start != item.Value ||
            e.Benchmark is null && Stopwatch.GetElapsedTime(e.LastChecked, now) >= TimeSpan.FromSeconds(60))
            .Select(item => item.Key).Take(24).ToArray();
        if (newIds.Length > 0)
        {
            var labels = ReadBenchmarkAliases(newIds);
            foreach (var pid in newIds)
            {
                // Do not reuse a label for a replaced process.
                try
                {
                    using var process = Process.GetProcessById(pid);
                    if (!process.HasExited && process.StartTime.ToUniversalTime() == alive[pid])
                        _seen[pid] = new(alive[pid], labels.GetValueOrDefault(pid), now);
                    else _seen.Remove(pid);
                }
                catch (Exception e) when (e is ArgumentException or InvalidOperationException or Win32Exception)
                { _seen.Remove(pid); }
            }
        }
        var aliases = _seen.Values.Select(e => e.Benchmark?.Alias).OfType<string>().Distinct(StringComparer.Ordinal)
            .Order(StringComparer.Ordinal).ToArray();
        foreach (var e in _seen.Values)
            if (e.Benchmark is { } b) _bench.Sample(b.Alias, b.Log, e.Start);
        var (active, latest, rank) = _workloads.Read();
        var gpu = _gpu.BusyProcesses();
        var gpuObserved = gpu?.Overlaps(alive.Keys) == true;
        var rankObserved = active.Any(x => x.Source == "npu" && x.Device == "npu" && x.State == "ranking");
        var liveReading = active.FirstOrDefault(x => x.Source != "npu");
        var newest = latest;
        if (_bench.Last is { } benchmark && (newest is null || benchmark.Updated > newest.Updated))
            newest = benchmark;
        var last = newest is null ? "Last: no measured completion"
            : $"Last {DateTimeOffset.FromUnixTimeSeconds((long)newest.Updated).ToLocalTime():HH:mm:ss}: " +
              $"{newest.Label}  ·  {newest.RateText()}";
        if (rank is not null)
            last += $"  ·  NPU rank verified {DateTimeOffset.FromUnixTimeSeconds((long)rank.Updated).ToLocalTime():HH:mm:ss}";
        return new(alive.Count, aliases, ReadSystemMemory())
        {
            LiveTelemetry = DescribeLive(liveReading, cpuObserved, gpuObserved, rankObserved, aliases.Length > 0),
            LastTelemetry = last
        };
    }

    internal static string DescribeLive(InferenceSample? reading, bool cpu, bool gpu, bool npu, bool benchmark)
    {
        var parts = new List<string>();
        if (gpu) parts.Add("GPU observed");
        if (cpu) parts.Add("CPU process active");
        if (npu) parts.Add("NPU ranking");
        if (reading is not null)
        {
            var phase = reading.State switch { "loading" => "starting / queued", "generating" => "generating", _ => "waiting for engine timings" };
            parts.Add($"{reading.Label}: {phase}");
        }
        if (parts.Count == 0)
            parts.Add(benchmark ? "benchmark timings available after each generation" : "no verified inference activity");
        return "Live: " + string.Join("  ·  ", parts) + "\n" +
            (reading?.RateText() ?? "Ingest —  ·  Generation —");
    }

    internal static bool VerifyLocalObserver()
    {
        using var self = Process.GetCurrentProcess();
        return ReadSystemMemory() > 0 &&
            ReadBenchmarkAliases([self.Id], self.ProcessName + ".exe").GetValueOrDefault(self.Id)?.Alias == "qwen-iq2-s";
    }

    private static Dictionary<int, Launch> ReadBenchmarkAliases(int[] processIds, string imageName = "llama-server.exe")
    {
        var labels = new Dictionary<int, Launch>();
        if (!Regex.IsMatch(imageName, @"\A[a-zA-Z0-9._-]{1,120}\.exe\z")) return labels;
        var only = string.Join(" OR ", processIds.Select(pid => FormattableString.Invariant($"ProcessId = {pid}")));
        // Resolve only the known PIDs in this desktop session. Use the system
        // CIM cmdlet with no profile or provider credentials. Everything it
        // reads stays in this helper; only recognised aliases reach the panel.
        var query = $"Name = '{imageName}' AND ({only})";
        var script = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); " +
            $"ConvertTo-Json -Compress -InputObject @(Get-CimInstance -ClassName Win32_Process -Filter \"{query}\" " +
            "-Property ProcessId,CommandLine | Select-Object ProcessId,CommandLine)";
        var config = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,
            @"WindowsPowerShell\v1.0\powershell.exe"))
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            StandardOutputEncoding = System.Text.Encoding.UTF8
        };
        foreach (var arg in new[] { "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script })
            config.ArgumentList.Add(arg);
        try
        {
            using var helper = Process.Start(config);
            if (helper is null) return labels;
            var output = helper.StandardOutput.ReadToEndAsync();
            if (!helper.WaitForExit(3500))
            {
                try { helper.Kill(); } catch (InvalidOperationException) { } // Only this short-lived helper.
                return labels;
            }
            if (helper.ExitCode != 0) return labels;
            using var doc = JsonDocument.Parse(output.GetAwaiter().GetResult());
            if (doc.RootElement.ValueKind != JsonValueKind.Array) return labels;
            foreach (var row in doc.RootElement.EnumerateArray())
                if (row.TryGetProperty("ProcessId", out var id) && id.TryGetInt32(out var pid) &&
                    processIds.Contains(pid) && row.TryGetProperty("CommandLine", out var line) &&
                    line.ValueKind == JsonValueKind.String && ParseBenchmarkLaunch(line.GetString()) is { } launch)
                    labels[pid] = launch;
        }
        catch (Exception e) when (e is Win32Exception or IOException or InvalidOperationException or JsonException) { }
        return labels;
    }

    // The benchmark engine alone has this combination of loopback, disabled
    // cache, a private warm-engine scratch key path and a known model alias.
    // Inspect strings only. Never open the key, engine logs or model path.
    internal static string? ParseBenchmarkAlias(string? command) => ParseBenchmarkLaunch(command)?.Alias;

    private static Launch? ParseBenchmarkLaunch(string? command)
    {
        if (string.IsNullOrEmpty(command) || command.Length > 32768) return null;
        var args = ArgToken().Matches(command).Select(m => m.Value.Trim('"')).ToArray();
        string? Option(string name)
        {
            var idx = Array.IndexOf(args, name);
            if (idx < 1 || idx + 1 >= args.Length || Array.LastIndexOf(args, name) != idx) return null;
            return args[idx + 1];
        }
        if (Option("--host") != "127.0.0.1" || !args.Contains("--no-cache-prompt") ||
            !args.Contains("--offline")) return null;
        var key = Option("--api-key-file");
        var alias = Option("--alias");
        if (key is null || !WarmKeySuffix().IsMatch(key) || alias is null || !BenchmarkIds.Contains(alias))
            return null;
        string? log = null;
        var reported = Option("--log-file");
        if (reported is not null)
        {
            try
            {
                var parent = Path.GetDirectoryName(Path.GetFullPath(key));
                if (Path.IsPathFullyQualified(key) && Path.IsPathFullyQualified(reported) &&
                    parent is not null &&
                    string.Equals(Path.GetDirectoryName(parent), Path.TrimEndingDirectorySeparator(Path.GetTempPath()),
                        StringComparison.OrdinalIgnoreCase) &&
                    string.Equals(Path.GetFullPath(reported), Path.Combine(parent, "engine.log"),
                        StringComparison.OrdinalIgnoreCase))
                    log = reported;
            }
            catch (Exception e) when (e is ArgumentException or IOException or NotSupportedException) { }
        }
        return new Launch(alias, log);
    }

    [GeneratedRegex("\"[^\"]*\"|[^\\s\"]+")]
    private static partial Regex ArgToken();

    [GeneratedRegex(@"[\\/]silicon-handoff-warm-engine-[a-zA-Z0-9_-]{3,32}[\\/]local\.key\z")]
    private static partial Regex WarmKeySuffix();

    [StructLayout(LayoutKind.Sequential)]
    private struct MemoryStatus
    {
        internal uint Length, Load;
        internal ulong TotalPhysical, AvailablePhysical, TotalPageFile, AvailablePageFile,
            TotalVirtual, AvailableVirtual, AvailableExtendedVirtual;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GlobalMemoryStatusEx(ref MemoryStatus status);

    private static double? ReadSystemMemory()
    {
        var memory = new MemoryStatus { Length = (uint)Marshal.SizeOf<MemoryStatus>() };
        return GlobalMemoryStatusEx(ref memory) ? memory.AvailablePhysical / 1073741824d : null;
    }
}
