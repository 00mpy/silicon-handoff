#requires -Version 5.1
[CmdletBinding()]
param([switch]$Live,[switch]$LiveSources)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
. (Join-Path $repo 'scripts\Hardware-Profile.Models.ps1')
function Assert-Advice([bool]$Pass,[string]$Message) { if (!$Pass) { throw $Message } }

$arc = [pscustomobject]@{ Name='Intel Arc B390'; Family='Arc'; Vendor='Intel'; Kind='integrated'
    DxgiLocalBudgetBytes=15GB; SharedSystemLimitBytes=16GB; WindowsProblemCode=0; DriverVersion='32.0.101.8000' }
$rtx = [pscustomobject]@{ Name='NVIDIA RTX 2080 Ti'; Vendor='NVIDIA'; Kind='dedicated'; DedicatedVideoBytes=11GB
    DxgiLocalBudgetBytes=10GB; SharedSystemLimitBytes=24GB; EstimatedFreeDedicatedBytes=9GB; WindowsProblemCode=0; DriverVersion='32.0.15.9000' }
$amd = [pscustomobject]@{ Name='AMD Radeon RX 7900 XTX'; Vendor='AMD'; Kind='dedicated'; DedicatedVideoBytes=24GB
    DxgiLocalBudgetBytes=23GB; SharedSystemLimitBytes=24GB; EstimatedFreeDedicatedBytes=21GB; WindowsProblemCode=0; DriverVersion='32.0.2.1200' }
$intelNpu = [pscustomobject]@{ Name='Intel NPU'; Vendor='Intel'; Present=$true; State='windows-ready'; DriverVersion='32.0.100.5000' }
$amdNpu = [pscustomobject]@{ Name='AMD Ryzen AI NPU'; Vendor='AMD'; Present=$true; State='windows-ready' }
$profileFixture = [pscustomobject]@{
    Cpu=@([pscustomobject]@{Name='CPU Test'}); Memory=[pscustomobject]@{WindowsVisibleBytes=48GB; WindowsAvailableBytes=20GB}
    Graphics=@($arc,$rtx,$amd); Accelerators=@($intelNpu,$amdNpu)
}
$mix = Get-SHModelRecommendations $profileFixture
Assert-Advice ($mix.Devices.Count -eq 6 -and $mix.Devices[0].CurrentStackRole -match 'No model needed') 'Missing component or CPU deterministic role.'
Assert-Advice ($mix.Devices[1].Recommendations[0].ModelId -eq 'bonsai' -and $mix.Devices[1].Recommendations[0].StackSupport -eq 'current-reference-route' -and
    $mix.Devices[1].Recommendations[1].ModelId -eq 'small' -and $mix.Devices[1].Recommendations[1].UseCase -match 'secondary') 'Arc did not keep the existing route and a small hybrid option.'
Assert-Advice ($mix.Devices[2].Recommendations[0].ModelId -eq 'medium' -and $mix.Devices[2].Recommendations[0].Runtime -match 'CUDA' -and
    $mix.Devices[2].Recommendations[0].StackSupport -eq 'future-bridge-route') '11 GiB dedicated card should not count its shared RAM or claim native support.'
Assert-Advice ($mix.Devices[3].Recommendations[0].ModelId -eq 'moe' -and $mix.Devices[3].Recommendations[0].Sizing -eq 'hold-low-memory-now') '24 GiB card failed to account for current free memory.'
Assert-Advice ($mix.Devices[4].Recommendations[0].ModelId -eq 'bge' -and $mix.Devices[4].Recommendations[0].Revision -match '^9a76' -and
    $mix.Devices[5].Recommendations[0].Sizing -eq 'no-verified-artifact') 'NPU result invented a model export or selected a generator.'
Assert-Advice ($mix.Workflows.LocalPairs.Count -gt 1 -and
    !@($mix.Workflows.LocalPairs | Where-Object { $_.EditorSlot -eq $_.ReviewerSlot -or $_.EditorModel -eq $_.ReviewerModel }).Count) 'A suggested local workflow reused the same GPU or model.'
Assert-Advice ($mix.Devices[3].Recommendations[1].ModelId -eq 'large' -and
    $mix.Devices[3].Recommendations[1].Sizing -eq 'planning-fit') 'A busy large GPU should show a smaller usable candidate.'
Assert-Advice ($mix.Workflows.PaidReview.State -match 'explicit-opt-in' -and
    $mix.Workflows.PaidReview.Handoff -match 'approved diff') 'Paid route did not require scope and explicit direction.'
$rtx.DxgiLocalBudgetBytes = $null
$rtx.EstimatedFreeDedicatedBytes = $null
$arc.DxgiLocalBudgetBytes = $null
$amd.WindowsProblemCode = 28
$intelNpu.State = 'device-problem'
$profileFixture.Memory.WindowsAvailableBytes = 1GB
$limits = Get-SHModelRecommendations $profileFixture
Assert-Advice ($limits.Devices[0].Recommendations[0].Sizing -eq 'hold-low-memory-now' -and
    $limits.Devices[1].Recommendations[0].Sizing -eq 'memory-unknown' -and
    $limits.Devices[2].Recommendations[0].Sizing -eq 'planning-fit-free-memory-unknown') 'Missing or low memory did not produce conservative guidance.'
Assert-Advice ($limits.Devices[3].Recommendations.Count -eq 0 -and $limits.Devices[4].Recommendations[0].StackSupport -match 'fix') 'Windows device errors were ignored.'

$fake = [pscustomobject]@{ Id='a'; Repo='example/known-model'; Revision='main'; Files=@('known.gguf'); WeightBytes=100 }
& {
    $script:sourceCalls = 0
    function Invoke-RestMethod {
        param($Uri,$Method,[switch]$UseBasicParsing,$TimeoutSec,$MaximumRedirection,$ErrorAction)
        $script:sourceCalls++
        if ($Uri -cne 'https://huggingface.co/api/models/example/known-model/tree/main' -or $MaximumRedirection -ne 0 -or $Method -ne 'Get') {
            throw 'Unexpected destination, redirect or method.'
        }
        [pscustomobject]@{type='file';path='known.gguf';size=100}
    }
    $offline = Get-SHModelSourceStatus @($fake)
    Assert-Advice ($offline.a.State -eq 'catalog-only' -and $script:sourceCalls -eq 0) 'Offline mode touched the network.'
    $online = Get-SHModelSourceStatus @($fake) -Online
    Assert-Advice ($online.a.State -eq 'listed-size-matches' -and $script:sourceCalls -eq 1) 'Metadata check did not match the exact artifact.'
    $fake.WeightBytes = 110
    $online = Get-SHModelSourceStatus @($fake) -Online
    Assert-Advice ($online.a.State -eq 'listed-size-changed') 'Changed artifact size should not be silently trusted.'
    $fake.Files = @('not-listed.gguf')
    $online = Get-SHModelSourceStatus @($fake) -Online
    Assert-Advice ($online.a.State -eq 'not-confirmed-online') 'Missing artifact should fall back without inventing data.'
}
if ($Live -or $LiveSources) {
    $entry=Join-Path $repo 'scripts\Get-HardwareProfile.ps1'
    $profileOutput = & $entry -Json -CheckModelSources:$LiveSources | ConvertFrom-Json
    Assert-Advice ($profileOutput.ModelRecommendations.Devices.Count -gt 0 -and $profileOutput.ModelRecommendations.StartingContextTokens -eq 4096) 'Live entry point did not return recommendations.'
    if ($LiveSources) {
        "Verified online sizes: $($profileOutput.ModelRecommendations.SourcesConfirmed)/$($profileOutput.ModelRecommendations.SourceCount)"
        Assert-Advice ($profileOutput.ModelRecommendations.SourcesConfirmed -eq $profileOutput.ModelRecommendations.SourceCount) 'Expected known artifact sizes did not all match upstream.'
    }
}
'Hardware profiler model recommendation tests passed.'
