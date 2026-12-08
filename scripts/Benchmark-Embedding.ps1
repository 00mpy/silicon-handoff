[CmdletBinding()]
param(
    [ValidateSet('CPU','NPU','GPU')][string[]]$Devices = @('CPU','NPU'),
    [ValidateRange(1,12)][int]$Repeats = 3,
    [ValidateRange(8,256)][int]$Snippets = 128,
    [string]$OutputPath,
    [string]$RuntimeRoot = (Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime')
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$base = Join-Path $RuntimeRoot 'NPU-Bench\2026-12-08-portable'
$py = Join-Path $base 'venv\Scripts\python.exe'
$model = Join-Path $base 'bge-base-int8-9a76c2f'
if (-not (Test-Path -LiteralPath (Join-Path $model 'openvino_model.xml'))) {
    throw 'Install optional embedding dependencies with Install.ps1 -EnableNpu.'
}
$argsList = @('--model',$model,'--repeats',$Repeats,'--snippets',$Snippets,'--devices') + $Devices
if ($OutputPath) {
    $out = [IO.Path]::GetFullPath($OutputPath)
    $checkout = (Split-Path -Parent $PSScriptRoot).TrimEnd('\') + '\'
    if ($out.StartsWith($checkout, [StringComparison]::OrdinalIgnoreCase)) { throw 'Save machine measurements outside the repository.' }
    $argsList += @('--output',$out)
}
& $py -I -B (Join-Path $PSScriptRoot 'benchmark_embedding.py') @argsList
exit $LASTEXITCODE
