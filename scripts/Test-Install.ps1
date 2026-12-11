#requires -Version 7.2
[CmdletBinding()]
param(
    [string]$RuntimeRoot = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SiliconHandoff\runtime'),
    [switch]$Unit, [switch]$Live, [switch]$Npu, [switch]$VerifyArtifacts
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Install-Dependencies.ps1')
Assert-SHWindows
if ($Live -and $Npu) { throw 'Run the NPU test separately with no Bonsai inference active.' }
$marker = Join-Path $RuntimeRoot '.silicon-handoff-runtime'
if (!(Test-Path -LiteralPath $marker -PathType Leaf) -or
    (Get-Content -LiteralPath $marker -Raw).Trim() -cne 'silicon-handoff runtime v1') {
    throw 'No supported Silicon Handoff runtime at this path. Run Install.ps1 first.'
}
$jobs = Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2'
$job = Join-Path $jobs 'job.py'
$service = Join-Path $jobs 'service-manager'
$control = Join-Path $service 'control.py'
$python = Join-Path $RuntimeRoot 'NPU-Bench\2026-12-08-portable\venv\Scripts\python.exe'
$server = Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\build-sycl2026\bin\llama-server.exe'
$manifest = Get-Content -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'dependencies.json') -Raw | ConvertFrom-Json
$opencode = Join-Path $RuntimeRoot ('OpenCode\v' + $manifest.opencode.version + '\opencode.exe')
$weights = Join-Path $RuntimeRoot ('models\' + $manifest.bonsai.file)
$npuModelDir = Join-Path $RuntimeRoot $manifest.npu.modelDirectory
foreach ($file in @($job, $control, (Join-Path $service 'panel_theme.py'), $python, $server, $opencode, $weights)) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf) -or (Get-Item -LiteralPath $file).Length -eq 0) { throw "Missing or empty: $file" }
}
$null = Invoke-SHNative $python @('-I', '-B', '-c', 'import tkinter, sqlite3; print("Python/Tk/SQLite pass")') 'Runtime imports'
$null = Invoke-SHNative $python @('-I', '-B', $job, '--help') 'Bridge CLI help'
Write-Host 'PASS: installed files, Python/Tk/SQLite and bridge CLI. No models were started.'

if ($VerifyArtifacts) {
    $archive = Join-Path $RuntimeRoot ('downloads\' + $manifest.opencode.file)
    $pairs = @(@{path=$weights; hash=$manifest.bonsai.sha256}, @{path=$archive; hash=$manifest.opencode.sha256})
    if (Test-Path -LiteralPath $npuModelDir -PathType Container) {
        $pairs += $manifest.npu.artifacts | ForEach-Object { @{path=(Join-Path $npuModelDir $_.file); hash=$_.sha256} }
    }
    foreach ($pair in $pairs) {
        if ((Get-FileHash -LiteralPath $pair.path -Algorithm SHA256).Hash -ine $pair.hash) {
            throw ("SHA-256 mismatch: " + (Split-Path $pair.path -Leaf))
        }
    }
    Assert-SHOpenCodeExecutable -Archive $archive -Directory (Split-Path -Parent $opencode)
    Write-Host 'PASS: model and OpenCode archive hashes match the manifest, and opencode.exe matches the verified archive.'
}
if ($Unit) {
    $withGraph = Test-Path -LiteralPath (Join-Path $jobs 'bin\Release\net11.0\SourceGraph.dll') -PathType Leaf
    if ($withGraph) { Invoke-SHNative $python @('-I', '-B', (Join-Path $jobs 'test_jobs.py')) 'Bridge tests' }
    else {
        $bridgeTests = @'
import sys, unittest
sys.path.insert(0,sys.argv[1])
from test_jobs import Jobs
suite=unittest.TestSuite(Jobs(n) for n in unittest.defaultTestLoader.getTestCaseNames(Jobs) if n!="test_roslyn_resolves_overloads")
raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
'@
        Invoke-SHNative $python @('-I', '-B', '-c', $bridgeTests, $jobs) 'Bridge tests without optional Roslyn'
        Write-Host 'SKIP: Roslyn overload test; use -BuildCSharpGraph to install the optional graph helper.'
    }
    $knowledgeTest = Join-Path $jobs 'test_opencode_knowledge.py'
    if (Test-Path -LiteralPath $knowledgeTest -PathType Leaf) {
        Invoke-SHNative $python @('-I', '-B', $knowledgeTest) 'Direct OpenCode knowledge lookup and profile tests'
    }
    $brokerTests = @'
import os, runpy, sys, tempfile
from pathlib import Path
entry=str(Path(sys.argv[1])/"test_service.py")
with tempfile.TemporaryDirectory(prefix="silicon-handoff-unit-") as local:
    os.environ["LOCALAPPDATA"]=local
    sys.argv=[entry]
    runpy.run_path(entry,run_name="__main__")
'@
    Invoke-SHNative $python @('-I', '-B', '-c', $brokerTests, $service) 'Broker tests using a synthetic loopback backend'
    Invoke-SHNative $python @('-I', '-B', (Join-Path $service 'test_panel_theme.py')) 'Panel theme preferences and contrast tests'
    $nativeTest = Join-Path $service 'test_native_control.py'
    if (Test-Path -LiteralPath $nativeTest -PathType Leaf) {
        Invoke-SHNative $python @('-I', '-B', $nativeTest) 'Native control command tests'
    }
}

function Test-SHLoopback([int]$Port) {
    $client = [Net.Sockets.TcpClient]::new()
    try { $client.Connect('127.0.0.1', $Port); return $true }
    catch [Net.Sockets.SocketException] {
        if ($_.Exception.SocketErrorCode -ne [Net.Sockets.SocketError]::ConnectionRefused) { throw }
        return $false
    } finally { $client.Dispose() }
}
function Invoke-SHControl([string]$Command) {
    return ((Invoke-SHNative $python @('-I', '-B', $control, $Command) "Control $Command" | Out-String) | ConvertFrom-Json)
}
if ($Npu) {
    if (!(Test-Path -LiteralPath (Join-Path $npuModelDir 'openvino_model.bin') -PathType Leaf)) {
        throw 'The optional BGE artifact is not installed. Rerun Install.ps1 -EnableNpu first.'
    }
    foreach ($activePort in @(18080,18081,18083,18380,18381,18383)) {
        if (Test-SHLoopback $activePort) { throw 'A known Bonsai inference endpoint is active. Stop it normally and run the NPU test again. Nothing was stopped.' }
    }
    if ((Test-SHLoopback 18382) -and (Invoke-SHControl 'status').model_state -ne 'unloaded') {
        throw 'The managed model is not confirmed unloaded. No NPU test was started.'
    }
    $npuProbe = @'
import sys, time
sys.path.insert(0,sys.argv[1])
from NpuSearch import embedder
import numpy as np
t=time.monotonic()
embed=embedder()  # This routine rejects all execution devices except exactly NPU.
a=embed("Checking whether the denominator is zero before division")
b=embed("Validate the divisor before dividing")
c=embed("A cloud produces rain over the mountain")
if a.ndim!=1 or not np.isfinite(a).all() or np.dot(a,b)<=np.dot(a,c):
    raise SystemExit("NPU output did not pass the semantic sanity check")
print(f"PASS: exact Intel NPU, semantic sanity test, warm-up + three embeddings: {time.monotonic()-t:.3f}s")
'@
    Invoke-SHNative $python @('-I', '-B', '-c', $npuProbe, (Join-Path $RuntimeRoot 'OpenCode')) 'NPU task'
    foreach ($activePort in @(18080,18081,18083,18380,18381,18383)) {
        if (Test-SHLoopback $activePort) { throw 'An inference listener appeared during the NPU check; results are not isolated.' }
    }
}
if ($Live) {
    if ((Test-SHLoopback 18382) -or (Test-SHLoopback 18383) -or (Test-SHLoopback 18384)) {
        throw 'Stop this runtime through its control panel before running the cold/live acceptance test. No process was stopped.'
    }
    if ((Test-SHLoopback 18080) -or (Test-SHLoopback 18081) -or (Test-SHLoopback 18083)) {
        throw 'A previous local AI stack is active. Quit it yourself before a cold test. No process was stopped.'
    }
    $owner = $null
    $servicePath = Join-Path $service 'service.py'
    $broker = Start-Process -FilePath $python -ArgumentList ('-I -B "' + $servicePath + '"') -WorkingDirectory $service -PassThru -WindowStyle Hidden
    try {
        $deadline = [DateTime]::UtcNow.AddSeconds(15)
        do {
            if (Test-SHLoopback 18382) {
                $candidate = Invoke-SHControl 'status'
                $candidatePid = [int]$candidate.broker_pid
                $process = Get-CimInstance Win32_Process -Filter "ProcessId=$candidatePid"
                if ($candidatePid -le 0 -or ($candidatePid -ne $broker.Id -and $process.ParentProcessId -ne $broker.Id)) {
                    throw 'Port 18382 no longer belongs to this acceptance run. Nothing was stopped.'
                }
                $owner = $candidatePid
                break
            }
            Start-Sleep -Milliseconds 150
        } until ([DateTime]::UtcNow -ge $deadline -or $broker.HasExited)
        if (!$owner) { throw 'The acceptance broker did not become ready.' }
        $code = Invoke-SHControl 'check-opencode'
        $before = Invoke-SHControl 'status'
        if ($code.open_code -ne 'verified' -or $before.broker_pid -ne $owner -or
            $before.opencode -ne 'running' -or !(Test-SHLoopback 18384)) {
            throw 'The installed OpenCode listener was not verified against the acceptance broker.'
        }
        if ($before.model_state -ne 'unloaded' -or $before.active -ne 0) { throw 'The controlled backend did not start idle with the model unloaded.' }
        $testArgs = @('-I', '-B', $job, 'generate', '--hardware', 'gpu', '--project', 'job-fixture',
            '--focus', 'Answer with just the city name. What is the capital of Australia?', '--tokens', '128', '--show')
        foreach ($phase in @('cold', 'warm')) {
            $timer = [Diagnostics.Stopwatch]::StartNew()
            $result = (Invoke-SHNative $python $testArgs "$phase Bonsai completion" | Out-String) | ConvertFrom-Json
            $timer.Stop()
            if ($result.engine -ne 'gpu' -or $result.output -notmatch '(?i)\bCanberra\b') {
                throw "The $phase GPU path did not return the expected answer."
            }
            Write-Host ('PASS: {0} Arc generation, end to end {1:N2}s' -f $phase,$timer.Elapsed.TotalSeconds)
        }
        $reviewArgs = @('-I', '-B', $job, 'review', '--project', 'job-fixture', '--scope', 'head',
            '--hardware', 'gpu', '--focus', 'Find the concrete correctness bug in divide and explain the behavior.', '--show')
        $review = (Invoke-SHNative $python $reviewArgs 'Local OpenCode synthetic review' | Out-String) | ConvertFrom-Json
        if ($review.engine -ne 'gpu' -or $review.findings -notmatch '(?i)zero.?division|divis\w* by zero|divide by zero|zero divisor') {
            throw 'The OpenCode synthetic review did not identify division by zero.'
        }
        $null = Invoke-SHControl 'unload'
        if ((Invoke-SHControl 'status').model_state -ne 'unloaded') { throw 'The managed model remained resident after unloading.' }
        Write-Host 'PASS: synthetic OpenCode review and explicit unload. This does not test elapsed idle expiry.'
    } finally {
        if ($owner -and (Test-SHLoopback 18382)) {
            $after = Invoke-SHControl 'status'
            if ($after.broker_pid -ne $owner) { throw 'The acceptance broker was replaced. The unrelated service was left untouched.' }
            $null = Invoke-SHControl 'stop'
        }
        if ($owner) {
            $deadline = [DateTime]::UtcNow.AddSeconds(12)
            do {
                $remaining = @(18382..18384 | Where-Object { Test-SHLoopback $_ })
                if (!$remaining.Count) { break }
                Start-Sleep -Milliseconds 200
            } until ([DateTime]::UtcNow -ge $deadline)
            if ($remaining.Count) { throw "A public-stack port remains open after shutdown: $($remaining -join ', ')." }
            Write-Host 'PASS: all acceptance-run broker, model and OpenCode ports closed.'
        }
    }
}
