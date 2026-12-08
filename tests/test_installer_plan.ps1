#requires -Version 7.2
[CmdletBinding()]
param([string]$PythonExe, [switch]$TestPrompts)

# Tests the public installer against synthetic local trees only.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$installer = Join-Path $repo 'scripts\Install.ps1'
. (Join-Path $repo 'scripts\Install-Plan.ps1')

function Require($Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}

function Snapshot([string]$Path) {
    @(Get-ChildItem -LiteralPath $Path -Force -Recurse | Sort-Object FullName |
        ForEach-Object {
            $relative = [IO.Path]::GetRelativePath($Path, $_.FullName)
            if ($_.PSIsContainer) { "$relative directory" }
            else { "$relative $((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)" }
        }) -join [Environment]::NewLine
}

function RunPlan([string]$Path, [hashtable]$Options = @{}) {
    $argsForPlan = @{
        RuntimeRoot=$Path; PlanOnly=$true; NoShortcut=$true; SkipCSharpGraph=$true
    }
    if ($PythonExe) { $argsForPlan.PythonExe=$PythonExe }
    foreach ($key in $Options.Keys) { $argsForPlan[$key] = $Options[$key] }
    (& $installer @argsForPlan *>&1 | ForEach-Object { [string]$_ }) -join [Environment]::NewLine
}

function WriteFixture([string]$Root, [string]$Path, [string]$Value) {
    $dest = Join-Path $Root $Path
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $dest))
    [IO.File]::WriteAllText($dest, $Value)
}

$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$scratch = Join-Path $temp ('silicon-install-plan-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($scratch)
try {
    $new = Join-Path $scratch 'fresh'
    $skipped = RunPlan $new @{SkipNpu=$true}
    Require ($skipped.Contains('Runtime folder [new]')) 'Fresh folder was not classed as new.'
    Require ($skipped.Contains('Intel NPU embedding model [skip]') -and
             $skipped.Contains('Intel NPU Python packages [skip]')) 'Explicit NPU skip was ignored.'
    Require ($skipped.Contains('Roslyn code graph [skip]')) 'Explicit Roslyn skip was ignored.'
    Require (!(Test-Path -LiteralPath $new)) 'PlanOnly created the new runtime.'

    $enabled = RunPlan $new @{EnableNpu=$true}
    Require ($enabled.Contains('Intel NPU embedding model [new]') -and
             $enabled.Contains('Intel NPU Python packages [new]')) 'Explicit NPU enable was ignored.'
    Require (!(Test-Path -LiteralPath $new)) 'NPU-enabled PlanOnly created the new runtime.'

    $existing = Join-Path $scratch 'existing'
    WriteFixture $existing '.silicon-handoff-runtime' 'silicon-handoff runtime v1'
    WriteFixture $existing 'OpenCode\v0.0.1\opencode.exe' 'synthetic, never executed'
    WriteFixture $existing 'ReviewBridge\jobs-v2\job.py' 'synthetic old bridge'
    WriteFixture $existing 'models\Ternary-Bonsai-fixture.gguf' 'synthetic old weights'
    $before = Snapshot $existing
    $planned = RunPlan $existing @{SkipNpu=$true}
    Require ($planned.Contains('Runtime folder [reuse]') -and $planned.Contains('OpenCode harness [replace]') -and
             $planned.Contains('Bonsai model [replace]') -and $planned.Contains('Bridge and control UI [replace]')) 'Existing components were not classified separately.'
    Require ($planned.Contains('fresh local folder')) 'Immutable differences did not prompt a safe side-by-side plan.'
    Require ((Snapshot $existing) -ceq $before) 'A recognized runtime changed during PlanOnly.'

    $foreign = Join-Path $scratch 'unrecognized'
    WriteFixture $foreign 'untouched.txt' 'synthetic unrecognized runtime data'
    $before = Snapshot $foreign
    $blocked = $false
    try { $null = RunPlan $foreign @{SkipNpu=$true} }
    catch { $blocked = $_.Exception.Message -match 'does not belong|unrecognized|empty folder' }
    Require $blocked 'The installer did not reject an unrecognized, non-empty runtime folder.'
    Require ((Snapshot $foreign) -ceq $before) 'An unrecognized runtime changed during PlanOnly.'

    $replace = New-SHInstallRow sample 'Synthetic bridge' replace old new 'Fixture only' update
    $other = New-SHInstallRow sample2 'Synthetic optional kit' replace old new 'Fixture only' repair
    function Read-Host { throw 'Non-interactive component policy must not prompt.' }
    Require (!(Confirm-SHInstallComponent -Component $replace -NonInteractive)) 'Unattended update was implicitly approved.'
    Require (!(Confirm-SHInstallComponent -Component $other -NonInteractive)) 'Unattended repair was implicitly approved.'
    foreach ($state in ('new', 'reuse', 'skip', 'blocked')) {
        $row = New-SHInstallRow sample 'Synthetic component' $state '' '' ''
        Require ((Confirm-SHInstallComponent -Component $row -NonInteractive) -eq ($state -in ('new','reuse'))) 'Nonreplacement state did not follow its documented selection policy.'
    }
    if ($TestPrompts) {
        Require (![Console]::IsInputRedirected) 'Run -TestPrompts in an interactive terminal.'
        $script:answers = [Collections.Generic.Queue[string]]::new()
        $script:answers.Enqueue('Yes')
        $script:answers.Enqueue('No')
        function Read-Host { $script:answers.Dequeue() }
        Require (Confirm-SHInstallComponent -Component $replace) 'Explicit yes did not approve its own component.'
        Require (!(Confirm-SHInstallComponent -Component $other)) 'The second component inherited approval.'
        Require ($script:answers.Count -eq 0) 'Expected separate approval prompts for both components.'
    }
    Write-Host 'PASS: real PlanOnly performed no runtime writes; mutable/immutable plans and component selection were checked.'
} finally {
    $proposed = [IO.Path]::GetFullPath($scratch)
    $prefix = [IO.Path]::Combine($temp, 'silicon-install-plan-')
    if ($proposed.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
        [IO.Path]::GetFileName($proposed) -cmatch '^silicon-install-plan-[0-9a-f]{32}$' -and
        (Test-Path -LiteralPath $proposed -PathType Container)) {
        Remove-Item -LiteralPath $proposed -Recurse -Force
    }
}
