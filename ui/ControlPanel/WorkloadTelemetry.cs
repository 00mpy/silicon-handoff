using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace SiliconHandoff.Control;

internal sealed record InferenceSample(
    int Schema, string Source, int Pid, int? EnginePid, string? Model, string State,
    string? Device, Dictionary<string, double>? Rates, double Started, double Updated)
{
    internal static readonly JsonSerializerOptions JsonOptions =
        new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
    internal double? Rate(string name) =>
        Rates?.TryGetValue(name, out var n) is true && double.IsFinite(n) && n is > 0 and <= 1_000_000
            ? n : null;

    internal static bool IsKnown(string source) => source is "broker" or "benchmark" or "bridge" or "npu";
    internal string RateText() =>
        $"Ingest {Format(Rate("prompt_per_second"))}  ·  Generation {Format(Rate("predicted_per_second"))}";
    private static string Format(double? speed) => speed is double value ? $"{value:N1} tok/s" : "—";
    internal string Label => Source switch
    {
        "broker" => "Managed model", "benchmark" => Model is not null ? $"Benchmark {Model}" : "Benchmark",
        "npu" => "NPU ranking", _ => "Bridge"
    };
}

internal sealed partial class WorkloadReader
{
    private readonly string _folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "SiliconHandoff", "control-telemetry");
    private readonly int _session;
    internal WorkloadReader(int session) => _session = session;

    internal (InferenceSample[] Current, InferenceSample? Last, InferenceSample? LastRank) Read()
    {
        var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000d;
        var active = new List<InferenceSample>();
        InferenceSample? last = null, rank = null;
        try
        {
            if (!Directory.Exists(_folder) || IsLink(_folder) || IsLink(Path.GetDirectoryName(_folder)!))
                return ([], null, null);
            foreach (var name in new[] { "broker", "benchmark", "bridge", "npu" })
            {
                var result = ReadRecord(Path.Combine(_folder, $"last-{name}.json"), now, complete: true);
                if (result?.Source != name) continue;
                if (name == "npu" && result.Device == "npu") rank = result;
                if ((result.Rate("prompt_per_second") is not null || result.Rate("predicted_per_second") is not null) &&
                    (last is null || result.Updated > last.Updated)) last = result;
            }
            foreach (var file in Directory.EnumerateFiles(_folder, "*.json").Take(128))
            {
                var match = ActiveName().Match(Path.GetFileName(file));
                if (!match.Success) continue;
                var item = ReadRecord(file, now, complete: false);
                if (item is not null && item.Source == match.Groups[1].Value &&
                    item.Pid.ToString(CultureInfo.InvariantCulture) == match.Groups[2].Value &&
                    IsCurrentProcess(item.Pid, item.Started))
                    active.Add(now - item.Updated > 6 ? item with { Rates = null } : item);
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { }
        return (active.OrderByDescending(s => s.Updated).ToArray(), last, rank);
    }

    private bool IsCurrentProcess(int pid, double started)
    {
        try
        {
            using var process = Process.GetProcessById(pid);
            return !process.HasExited && process.SessionId == _session &&
                (process.ProcessName is "python" or "pythonw") &&
                new DateTimeOffset(process.StartTime.ToUniversalTime()).ToUnixTimeMilliseconds() / 1000d <= started + .05;
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException or Win32Exception) { return false; }
    }

    private static InferenceSample? ReadRecord(string file, double now, bool complete)
    {
        try
        {
            if (IsLink(file)) return null;
            using var reader = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            if (reader.Length is < 2 or > 4096) return null;
            var row = JsonSerializer.Deserialize<InferenceSample>(reader, InferenceSample.JsonOptions);
            if (row is null || row.Schema != 1 || !InferenceSample.IsKnown(row.Source) || row.Pid <= 0 ||
                row.EnginePid is <= 0 || row.Device is not (null or "cpu" or "gpu" or "mixed" or "npu") ||
                row.Model is not null && !ModelName().IsMatch(row.Model) ||
                !double.IsFinite(row.Started) || !double.IsFinite(row.Updated) ||
                row.Updated < row.Started || row.Updated > now + 2 ||
                now - row.Updated > (complete ? 86400 : 300) ||
                (complete ? row.State != "complete" : row.State is not ("loading" or "ingest" or "generating" or "ranking")))
                return null;
            return row;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { return null; }
    }

    internal static bool IsLink(string path) => (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
    [GeneratedRegex(@"\A(broker|benchmark|bridge|npu)-([0-9]{1,10})-[0-9a-f]{32}\.json\z")]
    private static partial Regex ActiveName();
    [GeneratedRegex(@"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\z")]
    private static partial Regex ModelName();
}

internal sealed partial class GpuEngineSampler
{
    private readonly SafePdhQuery _query = new();
    private nint _counter;
    private uint _reads;

    internal GpuEngineSampler()
    {
        try
        {
            if (PdhOpenQueryW(nint.Zero, nint.Zero, out var query) != 0) return;
            _query.Initialize(query);
            if (PdhAddEnglishCounterW(_query, @"\GPU Engine(*)\Utilization Percentage", nint.Zero, out _counter) != 0)
                _counter = 0;
        }
        catch (Exception e) when (e is DllNotFoundException or EntryPointNotFoundException) { }
    }

    internal HashSet<int>? BusyProcesses()
    {
        if (_counter == 0 || PdhCollectQueryData(_query) != 0) return null;
        if (++_reads < 2) return null; // Rate counters need two samples.
        uint size = 0, count = 0;
        const uint moreData = 0x800007d2, asDouble = 0x200;
        var status = PdhGetFormattedCounterArrayW(_counter, asDouble, ref size, ref count, nint.Zero);
        if (status == 0 && size == 0) return [];
        if (status != moreData || size is 0 or > 1_048_576) return null;
        nint buffer = Marshal.AllocHGlobal((int)size);
        try
        {
            if (PdhGetFormattedCounterArrayW(_counter, asDouble, ref size, ref count, buffer) != 0) return null;
            int entrySize = Marshal.SizeOf<CounterEntry>();
            if (count > size / entrySize) return null;
            var active = new HashSet<int>();
            for (int i = 0; i < count; i++)
            {
                var row = Marshal.PtrToStructure<CounterEntry>(buffer + i * entrySize);
                if (row.Status is not (0 or 1) || !double.IsFinite(row.Value) || row.Value < .05)
                    continue;
                var match = PidTag().Match(Marshal.PtrToStringUni(row.Name) ?? "");
                if (match.Success && int.TryParse(match.Groups[1].Value, out var pid))
                    active.Add(pid);
            }
            return active;
        }
        finally { Marshal.FreeHGlobal(buffer); }
    }

    [GeneratedRegex(@"\Apid_([0-9]{1,10})_")]
    private static partial Regex PidTag();
    [StructLayout(LayoutKind.Sequential)]
    private struct CounterEntry { internal nint Name; internal uint Status; internal double Value; }
    private sealed class SafePdhQuery : Microsoft.Win32.SafeHandles.SafeHandleZeroOrMinusOneIsInvalid
    {
        internal SafePdhQuery() : base(true) { }
        internal void Initialize(nint value) => SetHandle(value);
        protected override bool ReleaseHandle() => PdhCloseQuery(handle) == 0;
    }
    [DllImport("pdh.dll", ExactSpelling = true)]
    private static extern uint PdhOpenQueryW(nint source, nint user, out nint query);
    [DllImport("pdh.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint PdhAddEnglishCounterW(SafePdhQuery query, string path, nint user, out nint counter);
    [DllImport("pdh.dll", ExactSpelling = true)]
    private static extern uint PdhCollectQueryData(SafePdhQuery query);
    [DllImport("pdh.dll", ExactSpelling = true)]
    private static extern uint PdhGetFormattedCounterArrayW(nint counter, uint format, ref uint size, ref uint items, nint buffer);
    [DllImport("pdh.dll", ExactSpelling = true)]
    private static extern uint PdhCloseQuery(nint query);
}

internal sealed partial class BenchmarkTimings
{
    private readonly Dictionary<string, long> _offsets = new(StringComparer.OrdinalIgnoreCase);
    internal InferenceSample? Last { get; private set; }

    internal void Sample(string alias, string? log, DateTime started)
    {
        if (log is null) return;
        try
        {
            if (WorkloadReader.IsLink(log) || WorkloadReader.IsLink(Path.GetDirectoryName(log)!)) return;
            using var input = new FileStream(log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            long end = input.Length;
            if (end <= 0) return;
            long start = Math.Max(0, end - 32768);
            input.Seek(start, SeekOrigin.Begin);
            byte[] bytes = new byte[end - start];
            int read = input.ReadAtLeast(bytes, bytes.Length, false);
            double? ingest = null, generation = null, pairedIngest = null;
            long count = 0;
            int offset = 0;
            while (offset < read)
            {
                int newline = Array.IndexOf(bytes, (byte)'\n', offset, read - offset);
                if (newline < 0) break; // Don't parse an unfinished append.
                var line = System.Text.Encoding.UTF8.GetString(bytes, offset, newline - offset);
                bool cut = start > 0 && offset == 0;
                offset = newline + 1;
                if (cut) continue;
                var match = TimingLine().Match(line);
                if (!match.Success || !double.TryParse(match.Groups[3].Value, NumberStyles.AllowDecimalPoint,
                    CultureInfo.InvariantCulture, out var speed) || speed is <= 0 or > 1_000_000) continue;
                if (match.Groups[1].Success)
                {
                    ingest = speed;
                }
                else if (ingest is not null)
                {
                    generation = speed;
                    pairedIngest = ingest;
                    ingest = null;
                    count = start + offset;
                }
            }
            if (generation is null) return;
            if (_offsets.GetValueOrDefault(log) >= count) return;
            if (_offsets.Count >= 24 && !_offsets.ContainsKey(log)) _offsets.Remove(_offsets.Keys.First());
            _offsets[log] = count;
            var when = new DateTimeOffset(File.GetLastWriteTimeUtc(log)).ToUnixTimeMilliseconds() / 1000d;
            var rates = new Dictionary<string, double> { ["predicted_per_second"] = generation.Value };
            if (pairedIngest is double pp) rates["prompt_per_second"] = pp;
            Last = new(1, "benchmark", 0, null, alias, "complete", null, rates,
                new DateTimeOffset(started).ToUnixTimeMilliseconds() / 1000d, when);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { }
    }

    [GeneratedRegex(@"(?:^|\s)(prompt\s+)?eval time\s*=\s*[0-9.]+\s+ms\s*/\s*([1-9][0-9]*)\s+tokens?\s*\([^,\r\n]+,\s*([0-9]+(?:\.[0-9]+)?)\s+tokens per second\)", RegexOptions.CultureInvariant)]
    private static partial Regex TimingLine();
}
