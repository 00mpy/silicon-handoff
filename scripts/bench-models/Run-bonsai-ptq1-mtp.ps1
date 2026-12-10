# Defaults to a no-load preview. Use -Stage Run for a visible, checkpointed batch.
[CmdletBinding()]
param(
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
& (Join-Path $PSScriptRoot 'Invoke-WarmBenchmark.ps1') -Model 'bonsai-ptq1-mtp' @PSBoundParameters
exit $LASTEXITCODE
