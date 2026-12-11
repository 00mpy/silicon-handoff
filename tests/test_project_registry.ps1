#requires -Version 7.2
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'Run this PowerShell registry test on Windows.' }
$register = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts\Register-Project.ps1'

function Require($Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}

$tempRoot = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath([IO.Path]::GetTempPath()))
$scratch = Join-Path $tempRoot ('silicon-register-test-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($scratch)
try {
    $runtime = Join-Path $scratch 'runtime'
    $bridge = Join-Path $runtime 'ReviewBridge'
    [void][IO.Directory]::CreateDirectory((Join-Path $bridge 'jobs-v2'))
    # The registration script only checks for this marker. No bridge code runs.
    [IO.File]::WriteAllText((Join-Path $bridge 'jobs-v2\job.py'), '# synthetic marker')
    $first = Join-Path $scratch 'first-checkout'
    $second = Join-Path $scratch 'second-checkout'
    foreach ($checkout in @($first, $second)) {
        [void][IO.Directory]::CreateDirectory($checkout)
        & git -C $checkout init --quiet --template=
        Require ($LASTEXITCODE -eq 0) 'Failed to initialize a synthetic checkout.'
    }

    $file = Join-Path $bridge 'projects.json'
    $null = & $register -Id 'first-project' -Path $first -RuntimeRoot $runtime -Confirm:$false
    $one = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json -AsHashtable
    Require ($one.Count -eq 1 -and $one['first-project'] -ceq (Resolve-Path -LiteralPath $first).ProviderPath) 'The first project was not registered.'

    $null = & $register -Id 'second-project' -Path $second -RuntimeRoot $runtime -Confirm:$false
    $both = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json -AsHashtable
    Require ($both.Count -eq 2 -and $both['first-project'] -ceq $one['first-project'] -and
        $both['second-project'] -ceq (Resolve-Path -LiteralPath $second).ProviderPath) 'Adding a second project did not preserve both registrations.'

    $before = (Get-FileHash -LiteralPath $file).Hash
    $conflict = $false
    try { $null = & $register -Id 'first-project' -Path $second -RuntimeRoot $runtime -Confirm:$false }
    catch { $conflict = $_.Exception.Message -like '*already registered*' }
    Require $conflict 'A registration must not overwrite an existing ID with a different checkout.'
    Require ((Get-FileHash -LiteralPath $file).Hash -ceq $before) 'Conflicting registration modified the registry.'

    # Keep read access but deny deletion so reading succeeds and the atomic replacement fails.
    $registryReader = [IO.File]::Open($file, 'Open', 'Read', 'Read')
    try {
        $replaceFailed = $false
        try { $null = & $register -Id 'third-project' -Path $first -RuntimeRoot $runtime -Confirm:$false }
        catch { $replaceFailed = $_.FullyQualifiedErrorId -like '*IOException*' -or
            ($_.Exception.InnerException -is [IO.IOException]) }
        Require $replaceFailed 'Expected an I/O error while replacing the locked registry.'
    } finally { $registryReader.Dispose() }
    Require ((Get-FileHash -LiteralPath $file).Hash -ceq $before) 'A failed atomic replacement changed the registry.'
    Require (@(Get-ChildItem -LiteralPath $bridge -Filter '.registry-*.tmp' -Force).Count -eq 0) 'Failed registration left a temporary file.'
    Write-Host 'PASS: project registry adds two IDs, rejects conflicts, and preserves the original on failed replacement.'
} finally {
    $resolved = Resolve-Path -LiteralPath $scratch -ErrorAction SilentlyContinue
    if ($resolved -and [IO.Path]::GetDirectoryName($resolved.ProviderPath) -eq $tempRoot -and
        [IO.Path]::GetFileName($resolved.ProviderPath) -cmatch '^silicon-register-test-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $resolved.ProviderPath -Recurse -Force
    }
}
