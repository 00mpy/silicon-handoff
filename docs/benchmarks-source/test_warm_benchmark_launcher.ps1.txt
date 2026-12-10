# Uses a stub runner; it never locates actual weights, starts inference, or writes benchmark results.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Python)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$scratch = Join-Path $temp ('sh-bench-launcher-smoke-'+[guid]::NewGuid().ToString('N'))
$checkout = Join-Path $scratch 'checkout'
$subdir = Join-Path $checkout 'scripts\bench-models'

function Assert-That($Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}
function Read-Stub($Output) {
    return ($Output | Select-Object -Last 1) | ConvertFrom-Json
}

try {
    $null=[IO.Directory]::CreateDirectory($subdir)
    Copy-Item -LiteralPath (Join-Path $project 'scripts\Start-WarmBenchmarks.ps1') -Destination (Join-Path $checkout 'scripts')
    Get-ChildItem -LiteralPath (Join-Path $project 'scripts\bench-models') -File -Filter '*.ps1' |
        Copy-Item -Destination $subdir
    $runnerStub = @"
import json, sys
from pathlib import Path
argv=sys.argv[1:]
args=dict(zip(argv[::2],argv[1::2]))
model=args["--models"]
phases=("mixed-npu","arc-npu","arc-only")
plan=[dict(model_id=model, case_id="head", repetition=i, suite="review",
           run_id=f"{model}-{phase}-{i}", config=dict(device="mixed" if phase=="mixed-npu" else "arc",
               npu=phase!="arc-only"), phase=phase)
      for phase in phases for i in (1,2)]
if "--print-matrix" in argv:
    print(json.dumps({"model_files":{model:"ready"}, "engine_configurations":3}, indent=2))
    for trial in plan: print(json.dumps(trial, sort_keys=True))
elif "--batch-hardware-stage" in args:
    log=Path(args["--output"])
    prior=[json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    assert len(prior)==int(args["--expected-completed"])
    assert Path(args["--shared-pause-file"]).name=="all-models.pause"
    finished={x["run_id"] for x in prior}
    pending=[x for x in plan if x["run_id"] not in finished]
    assert pending[0]["phase"]==args["--batch-hardware-stage"]
    selected=pending[:int(args["--batch-size"])]
    assert all(x["phase"]==args["--batch-hardware-stage"] for x in selected)
    log.parent.mkdir(parents=True,exist_ok=True)
    with log.open("a",encoding="utf-8",newline="\n") as out:
        for x in selected:print(json.dumps(dict(x,state="measured",session_signature="a"*64)),file=out)
else:
    print(json.dumps(args))
"@
    Set-Content -LiteralPath (Join-Path $checkout 'scripts\run_warm_benchmarks.py') -Value $runnerStub
    $fakeEngine = Join-Path $scratch 'not an engine.exe'
    $reference = Join-Path $scratch 'fixture prompts.jsonl'
    Set-Content -LiteralPath $fakeEngine -Value 'Not a binary; the stub does not start it.'
    Set-Content -LiteralPath $reference -Value '{}'
    $checkpointRoot = Join-Path $scratch 'private outputs'
    $settings=@{Python=$Python; CheckpointRoot=$checkpointRoot; ModelsRoot=$scratch}
    $modelIds = @('bonsai-ptq1','bonsai-ptq1-mtp','bonsai-q2','bonsai-q2-mtp','qwen-iq2-s','qwen-iq2-xs','qwen-iq2-xxs')
    foreach ($id in $modelIds) {
        $wrapper = Join-Path $subdir "Run-$id.ps1"
        $actual = Read-Stub (& $wrapper @settings)
        Assert-That ($LASTEXITCODE -eq 0) "Preview returned an error: $id."
        Assert-That ($actual.'--stage' -ceq 'plan' -and $actual.'--models' -ceq $id) "Wrong preview: $id."
        Assert-That ($actual.'--batch-size' -ceq '10') 'Expected the default batch size of 10.'
        Assert-That ($actual.'--devices' -ceq 'mixed,arc') 'CPU-only or a reversed stage order was passed.'
        Assert-That (!$actual.'--output') 'Preview must not forward a path for saving results.'
    }
    $parent = Join-Path $checkout 'scripts\Start-WarmBenchmarks.ps1'
    $launcherSmokeAnswers = [Collections.Generic.Queue[string]]::new()
    foreach ($answer in '6','plan','3','mixed,arc','reference') { $launcherSmokeAnswers.Enqueue($answer) }
    function Read-Host($Prompt) {
        if (!$launcherSmokeAnswers.Count) { throw "Unexpected menu prompt: $Prompt" }
        return $launcherSmokeAnswers.Dequeue()
    }
    $menu = Read-Stub (& $parent @settings)
    Assert-That ($menu.'--models' -ceq 'qwen-iq2-xs' -and $menu.'--batch-size' -ceq '3' -and
        $menu.'--devices' -ceq 'mixed,arc' -and $menu.'--suites' -ceq 'reference' -and
        $launcherSmokeAnswers.Count -eq 0) 'Interactive menu did not pass the selected model and filters.'

    $cpuRejected = $false
    try { & $parent @settings -Model bonsai-ptq1 -Devices cpu | Out-Null }
    catch [System.Management.Automation.ParameterBindingException] { $cpuRejected = $true }
    Assert-That $cpuRejected 'CPU-only was accepted by the launcher.'
    $run=@{Stage='Run';Engine=$fakeEngine;ReferencePrompts=$reference;Suites='reference';Devices='arc'}
    $first = Read-Stub (& $parent @settings @run -Model bonsai-ptq1 -BatchSize 2)
    $resume = Read-Stub (& $parent @settings @run -Model bonsai-ptq1 -BatchSize 10)
    $other = Read-Stub (& $parent @settings @run -Model bonsai-q2 -BatchSize 10)
    $changed = Read-Stub (& $parent @settings @run -Model bonsai-ptq1 -Contexts 8192)
    $explicitPath = Join-Path $checkpointRoot 'other existing layout.jsonl'
    $explicit = Read-Stub (& $parent @settings @run -Model bonsai-ptq1 -Output $explicitPath)
    Assert-That ($first.'--stage' -ceq 'run' -and $first.'--engine' -ceq $fakeEngine -and
        $first.'--reference-prompts' -ceq $reference) 'Run options or paths containing spaces were not forwarded.'
    Assert-That ($first.'--output' -and $first.'--output' -ceq $resume.'--output') 'Batch size changed checkpoint identity.'
    Assert-That ($first.'--output' -cne $other.'--output' -and $first.'--output' -cne $changed.'--output') 'Models or matrix variants share a checkpoint.'
    Assert-That ($explicit.'--output' -ceq $explicitPath) 'Explicit checkpoint path changed.'
    Assert-That ($first.'--pause-file' -ceq [IO.Path]::ChangeExtension($first.'--output','.pause')) 'Missing checkpoint-local pause marker.'
    $rejected = $false
    try { & $parent @settings @run -Model bonsai-ptq1 -Output (Join-Path $checkout 'bad.jsonl') | Out-Null }
    catch { $rejected = $_.Exception.Message -like 'Choose a private local*' }
    Assert-That $rejected 'A result path inside the source checkout was not blocked.'
    Assert-That (!(Test-Path -LiteralPath $checkpointRoot)) 'A test unexpectedly created a results directory.'
    foreach ($answer in '8','plan','10','mixed,arc','reference','off,mtp') { $launcherSmokeAnswers.Enqueue($answer) }
    & $parent @settings
    Assert-That ($LASTEXITCODE -eq 0 -and $launcherSmokeAnswers.Count -eq 0) 'All models is missing from the actual menu.'
    $plans = @(& $parent @settings -Model all -Stage Plan -BatchSize 10 -PrintMatrix | ForEach-Object {$_ | ConvertFrom-Json})
    Assert-That ($plans.Count -eq 10 -and @($plans.model_id | Sort-Object -Unique).Count -eq 7) 'One ten-run preview did not share capacity across all seven models.'
    Assert-That (@($plans | Where-Object phase -ne 'mixed-npu').Count -eq 0) 'The preview mixed later hardware stages into a full first batch.'
    Assert-That (!(Test-Path -LiteralPath $checkpointRoot)) 'Preview wrote a checkpoint.'
    $allRun=@{Model='all';Stage='Run';Engine=$fakeEngine;ReferencePrompts=$reference;Suites='reference'}
    function Get-StoredTrials {
        Get-ChildItem -LiteralPath $checkpointRoot -Filter '*.jsonl' | ForEach-Object {
            Get-Content -LiteralPath $_.FullName | ForEach-Object {$_ | ConvertFrom-Json}
        }
    }
    & $parent @settings @allRun -BatchSize 10
    $actual=@(Get-StoredTrials)
    Assert-That ($actual.Count -eq 10 -and @($actual.model_id | Sort-Object -Unique).Count -eq 7) 'First run exceeded the shared limit or failed to spread across the models.'
    $individual = Read-Stub (& $parent @settings -Model bonsai-ptq1 -Stage Run -Engine $fakeEngine -ReferencePrompts $reference -Suites reference)
    Assert-That (Test-Path -LiteralPath $individual.'--output') 'Single and all-model modes do not share the checkpoint.'
    $marker=Join-Path $checkpointRoot 'all-models.pause'
    Set-Content -LiteralPath $marker -Value 'paused'
    & $parent @settings @allRun -BatchSize 10
    Assert-That (@(Get-StoredTrials).Count -eq 10) 'Whole-batch pause marker was ignored.'
    Remove-Item -LiteralPath $marker
    & $parent @settings @allRun -BatchSize 10
    $actual=@(Get-StoredTrials)
    Assert-That ($actual.Count -eq 20 -and @($actual.run_id | Sort-Object -Unique).Count -eq 20) 'Resume repeated trials or exceeded the second batch limit.'
    Assert-That (@($actual | Where-Object phase -eq 'mixed-npu').Count -eq 14 -and
        @($actual | Where-Object phase -eq 'arc-npu').Count -eq 6) 'The runner did not finish the first hardware stage before advancing, within the same global budget.'
    Write-Host 'Benchmark launcher checks passed: single/all models, global 10-trial budget, shared checkpoints, GPU stage order and pause. No inference was run.'
}
finally {
    # Delete only this test's exact private temporary directory.
    $checked = [IO.Path]::GetFullPath($scratch)
    if ($checked.StartsWith("$temp\",[StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $checked) -match '^sh-bench-launcher-smoke-[0-9a-f]{32}$' -and (Test-Path -LiteralPath $checked)) {
        Remove-Item -LiteralPath $checked -Recurse -Force
    }
}
