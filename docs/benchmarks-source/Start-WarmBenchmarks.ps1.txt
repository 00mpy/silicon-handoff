[CmdletBinding()]
param(
    [ValidatePattern('^(all|bonsai-(ptq1|q2)(-mtp)?|qwen-iq2-(s|xs|xxs))$')][string]$Model,
    [switch]$Menu,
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
    [switch]$PrintMatrix
)
$ErrorActionPreference = 'Stop'
$forward = @{}
foreach ($key in $PSBoundParameters.Keys) {
    if ($key -notin @('Menu','Model')) { $forward[$key] = $PSBoundParameters[$key] }
}
$ids = @(
    'bonsai-ptq1', 'bonsai-ptq1-mtp', 'bonsai-q2', 'bonsai-q2-mtp',
    'qwen-iq2-s', 'qwen-iq2-xs', 'qwen-iq2-xxs'
)

function Ask-Default([string]$Label,[string]$Current) {
    $reply = Read-Host "$Label [$Current]"
    if ([string]::IsNullOrWhiteSpace($reply)) { return $Current }
    return $reply.Trim()
}

function Ask-Path([string]$Parameter,[string]$EnvSuffix,[string]$Label,[bool]$Required) {
    if ($forward.ContainsKey($Parameter) -or [Environment]::GetEnvironmentVariable("SILICON_HANDOFF_BENCH_$EnvSuffix")) { return }
    $reply = Read-Host $Label
    if (![string]::IsNullOrWhiteSpace($reply)) { $forward[$Parameter] = $reply.Trim() }
    elseif ($Required) { throw "No $Parameter selected. Nothing was started." }
}

if (!$Model) {
    Write-Host 'Silicon Handoff warm benchmarks. CPU-only generation is excluded.'
    Write-Host 'Order: CPU + Arc + NPU, then Arc + NPU, then Arc only. Raw prompts do not use NPU.'
    for ($i=0; $i -lt $ids.Count; $i++) { Write-Host ("  {0}. {1}" -f ($i+1),$ids[$i]) }
    $allNumber = $ids.Count + 1
    Write-Host ("  {0}. All models (one shared batch)" -f $allNumber)
    $chosen = Read-Host 'Select a model, All, or Q to quit'
    if ([string]::IsNullOrWhiteSpace($chosen) -or $chosen.Trim() -ieq 'q') { exit 0 }
    $chosen = $chosen.Trim()
    if ($chosen -ieq 'all' -or $chosen -eq [string]$allNumber) { $Model = 'all' }
    elseif ($chosen -match '^[1-7]$') { $Model = $ids[[int]$chosen-1] }
    else { throw "Select a valid model number (1-$allNumber)." }
    $Menu = $true
}

if ($Menu) {
    if (!$forward.ContainsKey('Stage')) {
        $action = Ask-Default 'Choose Plan (preview only), Run (start/resume) or Quit' 'Plan'
        if ($action -in @('q','quit')) { exit 0 }
        if ($action -notin @('plan','run')) { throw 'Choose Plan or Run.' }
        $forward['Stage'] = $Stage = $action
    }
    if (!$forward.ContainsKey('BatchSize')) {
        $batch = Ask-Default 'Maximum unfinished trials this batch' ([string]$BatchSize)
        $parsedBatch = 0
        if (![int]::TryParse($batch,[ref]$parsedBatch) -or $parsedBatch -lt 1 -or $parsedBatch -gt 10000) {
            throw 'Enter a batch size between 1 and 10000.'
        }
        $forward['BatchSize'] = $parsedBatch
    }
    if (!$forward.ContainsKey('Devices')) {
        $forward['Devices'] = $Devices = @( (Ask-Default 'Generation routes (mixed,arc)' ($Devices -join ',')) -split ',' |
            ForEach-Object Trim )
    }
    if (!$forward.ContainsKey('Suites')) {
        $forward['Suites'] = $Suites = @( (Ask-Default 'Suites (reference,review)' ($Suites -join ',')) -split ',' |
            ForEach-Object Trim )
    }
    if ($Suites -contains 'review') {
        if (!$forward.ContainsKey('Npu')) { $forward['Npu'] = $Npu = Ask-Default 'NPU ranking (off,on,both)' $Npu }
        if (!$forward.ContainsKey('Knowledge')) { $forward['Knowledge'] = Ask-Default 'Knowledge graph (off,on,both)' $Knowledge }
    }
    if (($Model -eq 'all' -or $Model -like '*-mtp') -and !$forward.ContainsKey('Specs')) {
        $forward['Specs'] = @( (Ask-Default 'Speculation (off,mtp)' ($Specs -join ',')) -split ',' |
            ForEach-Object Trim )
    }
    if ($Stage -ieq 'Run') {
        Ask-Path 'ModelsRoot' 'MODELS_ROOT' 'Path to the GGUF folder (required)' $true
        Ask-Path 'Engine' 'ENGINE' 'Path to installed llama-server.exe (required)' $true
        Ask-Path 'OneApiBin' 'ONEAPI_BIN' 'Path to oneAPI DLL folder (optional if its environment is already loaded)' $false
        if ($Suites -contains 'reference') {
            Ask-Path 'ReferencePrompts' 'REFERENCE_PROMPTS' 'Path to the verified reference JSONL (required)' $true
        }
        if ($Suites -contains 'review' -and $Npu -ine 'off') {
            Ask-Path 'NpuModelDir' 'NPU_MODEL_DIR' 'Path to the NPU embedding model folder (optional; skip only to record unsupported)' $false
        }
        if ($Model -ne 'all' -and !$forward.ContainsKey('Output')) {
            $custom = Read-Host 'Existing or alternate .jsonl checkpoint path (Enter for this model and matrix default)'
            if (![string]::IsNullOrWhiteSpace($custom)) { $forward['Output'] = $custom.Trim() }
        }
    }
}
if ($Model -eq 'all') {
    . (Join-Path $PSScriptRoot 'bench-models\Invoke-AllModelBatch.ps1')
    Invoke-AllModelBatch -Ids $ids -Options $forward -CommonScript (Join-Path $PSScriptRoot 'bench-models\Invoke-WarmBenchmark.ps1')
    exit 0
}
$entryPoint = Join-Path (Join-Path $PSScriptRoot 'bench-models') "Run-$($Model.ToLowerInvariant()).ps1"
& $entryPoint @forward
exit $LASTEXITCODE
