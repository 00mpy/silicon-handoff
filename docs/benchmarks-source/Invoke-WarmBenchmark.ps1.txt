[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^(bonsai-(ptq1|q2)(-mtp)?|qwen-iq2-(s|xs|xxs))$')][string]$Model,
    [ValidateSet('Plan','Run')][string]$Stage = 'Plan',
    [ValidateRange(1,10000)][int]$BatchSize = 10,
    [ValidateSet('mixed','arc')][string[]]$Devices = @('mixed','arc'),
    [ValidateSet('reference','review')][string[]]$Suites = @('reference','review'),
    [ValidateSet('short-1','short-2','code-1','code-2','math-1','short-3','head','working','stale')][string[]]$Cases,
    [ValidateRange(4096,65536)][int[]]$Contexts = @(4096),
    [ValidateRange(1,32)][int[]]$Threads = @(8),
    [ValidateSet('off','mtp')][string[]]$Specs = @('off','mtp'),
    [ValidateRange(1,63)][int]$MixedLayers = 32,
    [ValidatePattern('^SYCL[0-9]{1,2}$')][string]$GpuDevice = 'SYCL0',
    [ValidateSet('off','on','both')][string]$Npu = 'both',
    [ValidateSet('off','on','both')][string]$Knowledge = 'both',
    [ValidateRange(1,10)][int]$Repeats = 3,
    [string]$ModelsRoot,
    [string]$Python,
    [string]$Engine,
    [string]$OneApiBin,
    [string]$ReferencePrompts,
    [string]$NpuModelDir,
    [string]$CheckpointRoot,
    [string]$Output,
    [switch]$PrintMatrix,
    [switch]$DescribePlan,
    [ValidateSet('mixed-npu','arc-npu','arc-only')][string]$HardwareStage,
    [ValidateRange(0,10000000)][int]$ExpectedCompleted,
    [string]$SharedPause
)
$ErrorActionPreference = 'Stop'
# Handle the runner's exit code explicitly in both Windows PowerShell and PowerShell 7.
$PSNativeCommandUseErrorActionPreference = $false

function Use-Setting([string]$Value, [string]$Name) {
    if ($Value) { return $Value }
    return [Environment]::GetEnvironmentVariable("SILICON_HANDOFF_BENCH_$Name")
}

function Full-LocalPath([string]$Path) {
    return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
}

function Csv-Argument($Values) {
    return (($Values | Select-Object -Unique | ForEach-Object {
        ([string]$_).ToLowerInvariant()
    }) -join ',')
}

$Model = $Model.ToLowerInvariant()
$pythonCommand = Use-Setting $Python 'PYTHON'
$pythonArgs = @()
if (!$pythonCommand) {
    $foundPython = Get-Command -Name 'python.exe' -CommandType Application -ErrorAction SilentlyContinue |
        Where-Object Source -NotLike '*\WindowsApps\*' | Select-Object -First 1
    if ($foundPython) {
        $pythonCommand = $foundPython.Source
    } else {
        $pyLauncher = Get-Command -Name 'py.exe' -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (!$pyLauncher) {
            throw 'Python 3.11+ is required. Pass -Python or set SILICON_HANDOFF_BENCH_PYTHON to python.exe.'
        }
        $pythonCommand = $pyLauncher.Source
        $pythonArgs += '-3'
    }
}
if ([IO.Path]::IsPathRooted($pythonCommand) -or $pythonCommand -match '[\\/]') {
    $pythonCommand = Full-LocalPath $pythonCommand
}
$pythonCommand = (Get-Command -Name $pythonCommand -CommandType Application -ErrorAction Stop |
    Select-Object -First 1).Source
if ((Split-Path -Leaf $pythonCommand) -ieq 'py.exe' -and $pythonArgs.Count -eq 0) {
    $pythonArgs += '-3'
}

$runner = Join-Path (Split-Path -Parent $PSScriptRoot) 'run_warm_benchmarks.py'
$ModelRootValue = Use-Setting $ModelsRoot 'MODELS_ROOT'
$enginePath = Use-Setting $Engine 'ENGINE'
$intelPath = Use-Setting $OneApiBin 'ONEAPI_BIN'
$promptPath = Use-Setting $ReferencePrompts 'REFERENCE_PROMPTS'
$npuPath = Use-Setting $NpuModelDir 'NPU_MODEL_DIR'
$root = Use-Setting $CheckpointRoot 'CHECKPOINT_ROOT'
if (!$root) {
    $appData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
    if (!$appData) { throw 'Pass -CheckpointRoot to choose a private local folder.' }
    $root = Join-Path $appData 'SiliconHandoffBench\checkpoints'
}

# A batch size adjusts scheduling, not the matrix. Exclude it from the tag.
# Machine evidence and the exact trial list are still verified by the runner.
$criteria = [ordered]@{
    schema = 2; model = $Model; devices = (Csv-Argument @('mixed','arc' | Where-Object { $_ -in $Devices }))
    suites = (Csv-Argument $Suites); cases = (Csv-Argument $Cases)
    contexts = (Csv-Argument $Contexts); threads = (Csv-Argument $Threads)
    specs = (Csv-Argument $Specs); mixed = $MixedLayers; gpu = $GpuDevice.ToUpperInvariant()
    npu = $Npu.ToLowerInvariant(); knowledge = $Knowledge.ToLowerInvariant(); repeats = $Repeats
}
$bytes = [Text.Encoding]::UTF8.GetBytes(($criteria | ConvertTo-Json -Compress))
$sha = [Security.Cryptography.SHA256]::Create()
try { $tag = ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-','').ToLowerInvariant().Substring(0,12) }
finally { $sha.Dispose() }
$resultPath = if ($Output) { Full-LocalPath $Output } else { Full-LocalPath (Join-Path $root "$Model--$tag.jsonl") }
$pausePath = [IO.Path]::ChangeExtension($resultPath, '.pause')
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..')).TrimEnd('\')
if ([IO.Path]::GetExtension($resultPath) -ine '.jsonl' -or $resultPath.StartsWith('\\') -or
    $resultPath.StartsWith("$repo\", [StringComparison]::OrdinalIgnoreCase) -or
    $resultPath -match '(?i)[\\/](OneDrive(?: - [^\\/]+)?)[\\/]') {
    throw 'Choose a private local .jsonl checkpoint outside this checkout and OneDrive.'
}

if ($DescribePlan -and $Stage -ine 'Plan') { throw 'DescribePlan cannot run a benchmark.' }
if (!$DescribePlan) {
    Write-Host "Model: $Model    Stage: $Stage    Batch: up to $BatchSize unfinished trials"
    if (Test-Path -LiteralPath $resultPath -PathType Leaf) { Write-Host "Checkpoint (resume): $resultPath" }
    else { Write-Host "Checkpoint (new): $resultPath" }
    Write-Host "Pause marker: $pausePath"
}
$runnerArgs = @(
    '-u','-B',$runner,'--stage',$Stage.ToLowerInvariant(),'--models',$Model,
    '--devices',$criteria.devices,'--suites',$criteria.suites,
    '--contexts',$criteria.contexts,'--threads',$criteria.threads,
    '--specs',$criteria.specs,'--mixed-layers',[string]$MixedLayers,'--gpu-device',$criteria.gpu,
    '--npu',$criteria.npu,'--knowledge',$criteria.knowledge,'--repeats',[string]$Repeats,
    '--batch-size',[string]$BatchSize
)
if ($criteria.cases) { $runnerArgs += @('--cases',$criteria.cases) }
if ($PrintMatrix -or $DescribePlan) { $runnerArgs += '--print-matrix' }
if ($ModelRootValue) {
    $ModelRootValue = Full-LocalPath $ModelRootValue
    if (!(Test-Path -LiteralPath $ModelRootValue -PathType Container)) {
        throw 'The supplied model folder does not exist. Pass -ModelsRoot or set SILICON_HANDOFF_BENCH_MODELS_ROOT.'
    }
    $runnerArgs += @('--models-root',$ModelRootValue)
}

if ($Stage -ieq 'Run') {
    if (!$ModelRootValue) { throw 'Pass -ModelsRoot or set SILICON_HANDOFF_BENCH_MODELS_ROOT to the GGUF folder.' }
    if (!$enginePath -or !(Test-Path -LiteralPath $enginePath -PathType Leaf)) {
        throw 'Pass -Engine or set SILICON_HANDOFF_BENCH_ENGINE to the installed Windows llama-server.exe.'
    }
    $runnerArgs += @('--engine',(Full-LocalPath $enginePath),'--output',$resultPath,'--pause-file',$pausePath)
    if ($HardwareStage) {
        $runnerArgs += @('--batch-hardware-stage',$HardwareStage,'--expected-completed',[string]$ExpectedCompleted)
    }
    if ($SharedPause) { $runnerArgs += @('--shared-pause-file',(Full-LocalPath $SharedPause)) }
    if ($intelPath) {
        if (!(Test-Path -LiteralPath $intelPath -PathType Container)) { throw 'The selected oneAPI DLL folder does not exist.' }
        $runnerArgs += @('--oneapi-bin',(Full-LocalPath $intelPath))
    }
    if ($Suites -contains 'reference') {
        if (!$promptPath -or !(Test-Path -LiteralPath $promptPath -PathType Leaf)) {
            throw 'Reference runs need the verified JSONL. Pass -ReferencePrompts or set SILICON_HANDOFF_BENCH_REFERENCE_PROMPTS.'
        }
        $runnerArgs += @('--reference-prompts',(Full-LocalPath $promptPath))
    }
    if ($Suites -contains 'review' -and $Npu -ine 'off') {
        if (!$npuPath) {
            Write-Warning 'No NPU model folder was selected. The runner will mark unavailable NPU trials unsupported, not time them as CPU.'
        } elseif (!(Test-Path -LiteralPath $npuPath -PathType Container)) {
            throw 'The selected NPU model folder does not exist.'
        } else {
            $runnerArgs += @('--npu-model-dir',(Full-LocalPath $npuPath))
        }
    }
} elseif (!$DescribePlan) {
    Write-Host 'Plan only: no model load and no checkpoint changes.'
}
if ($DescribePlan) {
    $lines = @(& $pythonCommand @pythonArgs @runnerArgs)
    if ($LASTEXITCODE -ne 0) { throw "Could not preview the matrix for $Model." }
    $rows = @($lines | Where-Object { $_ -match '^\{"case_id":' } | ForEach-Object { $_ | ConvertFrom-Json })
    $header = ($lines | Where-Object { $_ -notmatch '^\{"case_id":' }) -join [Environment]::NewLine
    $summary = $header | ConvertFrom-Json
    if (!$rows.Count -or @($rows | Where-Object { $_.model_id -cne $Model }).Count) {
        throw "Unexpected or empty matrix for $Model."
    }
    $availability = $summary.model_files.$Model
    if (!$availability) { $availability = 'unknown' }
    return [pscustomobject]@{Model=$Model; Output=$resultPath; Pause=$pausePath; Trials=$rows; Availability=$availability}
}
& $pythonCommand @pythonArgs @runnerArgs
exit $LASTEXITCODE
