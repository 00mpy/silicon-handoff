# Standalone profiler only. The bridge and setup do not import this file.
function New-SHModelEntry {
    param([string]$Id,[string]$Name,[string]$Repo,[string]$Revision,[string[]]$Files,
        [uint64]$WeightBytes,[uint64]$PlanningBytes)
    [pscustomobject][ordered]@{
        Id=$Id; Name=$Name; Repo=$Repo; Revision=$Revision; Files=$Files
        WeightBytes=$WeightBytes; PlanningBytes=$PlanningBytes
        SourceUrl="https://huggingface.co/$Repo"
    }
}

function Get-SHModelCatalog {
    # Exact published artifacts and byte counts checked 2026-12-10. Planning
    # memory is our conservative starting point at 4K context, not vendor minima.
    New-SHModelEntry tiny 'Qwen2.5-Coder 1.5B Instruct Q4_K_M' 'Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF' main @('qwen2.5-coder-1.5b-instruct-q4_k_m.gguf') 1117320768 3GB
    New-SHModelEntry small 'Qwen2.5-Coder 3B Instruct Q4_K_M' 'Qwen/Qwen2.5-Coder-3B-Instruct-GGUF' main @('qwen2.5-coder-3b-instruct-q4_k_m.gguf') 2104932800 (4.5GB)
    New-SHModelEntry medium 'Qwen2.5-Coder 7B Instruct Q4_K_M' 'Qwen/Qwen2.5-Coder-7B-Instruct-GGUF' main @('qwen2.5-coder-7b-instruct-q4_k_m.gguf') 4683073536 7GB
    New-SHModelEntry large 'Qwen2.5-Coder 14B Instruct Q4_K_M' 'Qwen/Qwen2.5-Coder-14B-Instruct-GGUF' main @('qwen2.5-coder-14b-instruct-q4_k_m.gguf') 8988110272 13GB
    New-SHModelEntry moe 'Qwen3-Coder 30B-A3B Instruct Q4_K_M (Unsloth GGUF)' 'unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF' main @('Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf') 18556689568 22GB
    New-SHModelEntry bonsai 'Ternary Bonsai 2.5 27B PTQ1_0 (non-MTP)' 'prism-ml/Ternary-Bonsai-2.5-27B-GGUF' f71afa90d5f8f07f0518b6105eaf9b50e2c6d210 @('Ternary-Bonsai-2.5-27B-PTQ1_0.gguf') 5993834848 9GB
    New-SHModelEntry bge 'BGE Base EN v1.5 INT8 (OpenVINO export)' 'OpenVINO/bge-base-en-v1.5-int8-ov' 9a76c2f2cf23bb2fd4a20469a5170cb7ebe0d5d2 @('openvino_model.bin','openvino_model.xml','tokenizer.json') 110906651 0
}

function Get-SHModelSourceStatus {
    param([object[]]$Catalog,[switch]$Online)
    $lookup = @{}
    foreach ($entry in $Catalog) {
        $record = [pscustomobject]@{ State='catalog-only'; Bytes=$null }
        if ($Online) {
            # Same static calls on every machine. No inventory values, prompts,
            # tokens, weights or project contents go into a request.
            try {
                $uri = 'https://huggingface.co/api/models/{0}/tree/{1}' -f $entry.Repo,$entry.Revision
                $response = Invoke-RestMethod -Uri $uri -Method Get -UseBasicParsing -TimeoutSec 5 -MaximumRedirection 0 -ErrorAction Stop
                $sum = [uint64]0
                foreach ($file in $entry.Files) {
                    $matched = @($response | Where-Object { $_.type -ceq 'file' -and $_.path -ceq $file })
                    if ($matched.Count -ne 1 -or [string]$matched[0].size -notmatch '^[1-9][0-9]{0,11}$') {
                        throw 'Expected a single file with a byte count.'
                    }
                    $sum += [uint64]$matched[0].size
                }
                $record.Bytes = $sum
                $record.State = if ($sum -eq $entry.WeightBytes) {'listed-size-matches'} else {'listed-size-changed'}
            } catch { $record.State = 'not-confirmed-online' }
        }
        $lookup[$entry.Id] = $record
    }
    $lookup
}

function New-SHModelAdvice {
    param($Model,[hashtable]$Sources,[string]$Support,[string]$Runtime,[string]$UseCase,
        $Budget,$FreeNow,[switch]$NoSizing)
    $sizing = if ($NoSizing) {'validate-on-device'}
        elseif ($null -eq $Budget) {'memory-unknown'}
        elseif ($Budget -lt $Model.PlanningBytes) {'below-planning-budget'}
        elseif ($null -ne $FreeNow -and $FreeNow -lt $Model.PlanningBytes) {'hold-low-memory-now'}
        elseif ($null -eq $FreeNow) {'planning-fit-free-memory-unknown'}
        else {'planning-fit'}
    $source = $Sources[$Model.Id]
    if ($source.State -eq 'listed-size-changed') { $sizing = 'hold-catalog-size-changed' }
    [pscustomobject][ordered]@{
        Model=$Model.Name; ModelId=$Model.Id; StackSupport=$Support; Runtime=$Runtime; UseCase=$UseCase
        Sizing=$sizing; PlanningBytes=$(if (!$NoSizing) {$Model.PlanningBytes} else {$null})
        PublishedArtifactBytes=$Model.WeightBytes; UpstreamBytes=$source.Bytes; UpstreamStatus=$source.State
        Revision=$Model.Revision; Files=$Model.Files; SourceUrl=$Model.SourceUrl
    }
}

function Select-SHModelTier {
    param([object[]]$Ordered,[AllowNull()]$Budget)
    if ($null -ne $Budget) {
        foreach ($entry in $Ordered) { if ($entry.PlanningBytes -le $Budget) { return $entry } }
    }
    # A missing or small budget produces a conditional/undersized result only,
    # not an inferred fit or a promotion to the largest model.
    $Ordered | Select-Object -Last 1
}

function Get-SHWorkflowIdeas {
    param([object[]]$Devices)
    $gpuPlans = [Collections.Generic.List[object]]::new()
    $slot = 0
    foreach ($device in $Devices) {
        if ($device.Kind -notlike '* GPU') { continue }
        $slot++
        $options = @($device.Recommendations | Where-Object {
            $_.Sizing -in @('planning-fit','planning-fit-free-memory-unknown','hold-low-memory-now')
        } | Sort-Object @{Expression={ if ($_.Sizing -eq 'hold-low-memory-now') { 1 } else { 0 } }}, @{Expression='PlanningBytes';Descending=$true})
        if ($options.Count) {
            $gpuPlans.Add([pscustomobject]@{ Slot=$slot; Device=$device.Device; Options=$options })
        }
    }
    # One useful independent pairing per candidate editor, no duplicating a
    # model to imply independent model judgement. Ordinals distinguish two
    # identical cards inside this report, not across boots.
    $ranked = @($gpuPlans | Sort-Object @{Expression={ $_.Options[0].Sizing -eq 'hold-low-memory-now' }},
        @{Expression={ $_.Options[0].PlanningBytes };Descending=$true})
    $pairs = [Collections.Generic.List[object]]::new()
    foreach ($editor in ($ranked | Select-Object -First 4)) {
        $picked = $null
        foreach ($editModel in $editor.Options) {
            foreach ($reviewer in $ranked) {
                if ($reviewer.Slot -eq $editor.Slot) { continue }
                $reviewModel = $reviewer.Options | Where-Object ModelId -NE $editModel.ModelId | Select-Object -First 1
                if (!$reviewModel) { continue }
                $wait = $editModel.Sizing -eq 'hold-low-memory-now' -or $reviewModel.Sizing -eq 'hold-low-memory-now'
                $picked = [pscustomobject][ordered]@{
                    EditorSlot=$editor.Slot; EditorDevice=$editor.Device; EditorModel=$editModel.Model
                    ReviewerSlot=$reviewer.Slot; ReviewerDevice=$reviewer.Device; ReviewerModel=$reviewModel.Model
                    State=$(if ($wait) {'advisory-wait-for-memory'} else {'advisory-validate-routing'})
                    ReviewRole=$(if ($reviewModel.ModelId -in @('tiny','small')) {'Quick sanity check only; use a stronger reviewer before accepting significant changes.'}
                        else {'Independent review against the frozen source and resulting diff, using a separate model session.'})
                }
                break
            }
            if ($picked) { break }
        }
        if ($picked) { $pairs.Add($picked) }
    }
    [pscustomobject][ordered]@{
        GraphAndEvidence='Build and verify the graph on CPU. Reuse one source snapshot and its selected evidence; pass the exact post-edit diff to the reviewer. Do not treat graph matches or model findings as proof.'
        LocalPairs=@($pairs.ToArray())
        LocalPairStatus=$(if ($pairs.Count) {'candidate-pairings-require-bridge-expansion'} else {'no-distinct-capacity-matched-gpu-and-model-pair'})
        SequentialFallback='One GPU can run editing and review sequentially in separate sessions, with different supported models where practical. Keep the independent review and source checks.'
        PaidReview=[pscustomobject][ordered]@{
            State='explicit-opt-in-only; no automatic cloud fallback'
            Role='Edit and test locally, then ask a named paid model for an independent second opinion when explicitly directed.'
            Handoff='Keep the project graph local. Send only the approved diff and necessary source excerpts; never send the whole checkout, raw graph, secrets, or credentials.'
            Scope='This profiler does not authorize a provider, start an inference request, or enable a bridge integration.'
        }
    }
}

function Get-SHModelRecommendations {
    param([Parameter(Mandatory)]$Profile,[switch]$CheckModelSources)
    $all = @(Get-SHModelCatalog)
    $models = @{}
    foreach ($entry in $all) { $models[$entry.Id] = $entry }
    $sources = Get-SHModelSourceStatus -Catalog $all -Online:$CheckModelSources
    $devices = [Collections.Generic.List[object]]::new()
    $windowsReserve = 4GB
    $ramBudget = if ($Profile.Memory.WindowsVisibleBytes) {
        [Math]::Max(0L, [long]$Profile.Memory.WindowsVisibleBytes - $windowsReserve)
    } else { $null }
    $ramFree = $Profile.Memory.WindowsAvailableBytes
    $workingDedicated = @($Profile.Graphics | Where-Object {
        $_.Kind -eq 'dedicated' -and $_.Vendor -in @('NVIDIA','AMD','Intel') -and !$_.WindowsProblemCode -and
        $_.DriverVersion -and $_.Name -notmatch 'Microsoft Basic Display' -and
        $_.DedicatedVideoBytes -ge $models.medium.PlanningBytes -and
        ($null -eq $_.DxgiLocalBudgetBytes -or $_.DxgiLocalBudgetBytes -ge $models.medium.PlanningBytes)
    })

    $cpuNames = @($Profile.Cpu | Where-Object Name | ForEach-Object Name)
    if (!$cpuNames.Count) { $cpuNames = @('CPU (inventory unavailable)') }
    foreach ($cpuName in $cpuNames) {
        $cpuAdvice = New-SHModelAdvice $models.tiny $sources 'future-bridge-route' 'llama.cpp CPU; verify the Windows build and CPU instruction support' 'Optional short patch or test summaries when GPUs are occupied. Do not use this small model to sign off a review.' $ramBudget $ramFree
        $devices.Add([pscustomobject][ordered]@{
            Device=$cpuName; Kind='CPU'; PlanningBudgetBytes=$ramBudget; FreeNowBytes=$ramFree
            CurrentStackRole='No model needed for Git scoping, code maps, graph matching/validation and lexical fallback.'
            Recommendations=@($cpuAdvice)
        })
    }

    foreach ($gpu in $Profile.Graphics) {
        $budget = $null
        $freeNow = $null
        $role = 'No verified generation route for this adapter in the current bridge.'
        $advice = @()
        if ($gpu.Kind -eq 'dedicated') {
            $freeNow = $gpu.EstimatedFreeDedicatedBytes
            if ($gpu.DedicatedVideoBytes -gt 0) {
                $budget = [long]$gpu.DedicatedVideoBytes
                if ($null -ne $gpu.DxgiLocalBudgetBytes) { $budget = [Math]::Min([long]$budget,[long]$gpu.DxgiLocalBudgetBytes) }
            }
        } elseif ($gpu.Kind -eq 'integrated') {
            $freeNow = $ramFree
            if ($null -ne $gpu.DxgiLocalBudgetBytes -and $gpu.SharedSystemLimitBytes -gt 0 -and $null -ne $ramBudget) {
                $budget = [Math]::Min([Math]::Min([long]$gpu.DxgiLocalBudgetBytes,[long]$gpu.SharedSystemLimitBytes),[long]$ramBudget)
            }
        }

        $intelArc = $gpu.Vendor -eq 'Intel' -and $gpu.Family -eq 'Arc'
        $basicDriver = $gpu.Name -match 'Microsoft Basic Display'
        if ($gpu.WindowsProblemCode -or $basicDriver) {
            $role = 'Fix the Windows device or OEM driver first; no model is recommended for use now.'
        } else {
            if ($intelArc) {
                $support = if ($gpu.Name -match '\bB390\b') {'current-reference-route'} else {'current-route-verify-device'}
                if (!$gpu.DriverVersion) { $support = 'current-route-verify-driver' }
                $role = 'The supported Intel SYCL route generates code reviews and patches. Verify device offload after setup.'
                $advice += New-SHModelAdvice $models.bonsai $sources $support 'Pinned Silicon Handoff Arc/SYCL engine' 'Primary code review and proposed edits on verified source. The bundled variant is non-MTP.' $budget $freeNow
            }
            $runtime = switch ($gpu.Vendor) {
                'Intel' { 'llama.cpp SYCL or Vulkan; verify the build and exact adapter' }
                'NVIDIA' { 'llama.cpp CUDA; verify driver, runtime build and device offload' }
                'AMD' { 'llama.cpp Vulkan or supported HIP build; verify exact GPU and driver' }
                'Qualcomm' { 'Vendor-supported Windows runtime and model export required' }
                default { 'No verified Windows inference backend selected' }
            }
            if ($gpu.Vendor -in @('Intel','NVIDIA','AMD')) {
                $helper = $gpu.Kind -eq 'integrated' -and $workingDedicated.Count -gt 0
                if ($helper) {
                    $choices = @($models.small,$models.tiny)
                    $tier = Select-SHModelTier $choices $budget
                    $use = 'Future secondary model: summarize short context, tests or diffs while the dedicated GPU reviews. Check combined RAM and compare wall time before using both.'
                } elseif ($gpu.Kind -eq 'dedicated') {
                    $choices = @($models.moe,$models.large,$models.medium,$models.small,$models.tiny)
                    $tier = Select-SHModelTier $choices $budget
                    $use = if ($tier.Id -in @('tiny','small')) {'Short context and small edits only; keep complex review on a stronger device.'}
                        else {'Primary coding or second-pass review candidate using graph-selected, source-verified context and human review.'}
                } else {
                    $choices = @($models.medium,$models.small,$models.tiny)
                    $tier = Select-SHModelTier $choices $budget
                    $use = 'Start with short code or test tasks on this adapter. Measure context fit, review quality, and latency before relying on it.'
                }
                $support = if ($gpu.DriverVersion) {'future-bridge-route'} else {'future-route-verify-driver'}
                $advice += New-SHModelAdvice $tier $sources $support $runtime $use $budget $freeNow
                if ($null -ne $budget -and $null -ne $freeNow -and $freeNow -lt $tier.PlanningBytes) {
                    $spare = [Math]::Min([long]$budget,[long]$freeNow)
                    $smaller = $choices | Where-Object { $_.PlanningBytes -le $spare } | Select-Object -First 1
                    if ($smaller -and $smaller.Id -ne $tier.Id) {
                        $advice += New-SHModelAdvice $smaller $sources $support $runtime 'Smaller option while memory is busy; use short diffs, test summaries or a preliminary check.' $budget $freeNow
                    }
                }
            } elseif ($gpu.Vendor -eq 'Qualcomm') {
                $role = "$runtime. No validated GPU/model pair is in this catalog."
            }
        }
        $devices.Add([pscustomobject][ordered]@{
            Device=$gpu.Name; Kind=$gpu.Kind + ' GPU'; PlanningBudgetBytes=$budget; FreeNowBytes=$freeNow
            CurrentStackRole=$role; Recommendations=@($advice)
        })
    }

    foreach ($npu in $Profile.Accelerators) {
        $advice = @()
        $role = 'The bridge cannot assume NPU inference works from Device Manager status alone.'
        if ($npu.Vendor -eq 'Intel') {
            $support = if ($npu.Present -eq $true -and $npu.State -eq 'windows-ready' -and $npu.DriverVersion) {
                'current-route-verify-device'
            } else { 'current-route-fix-or-verify-device' }
            $role = 'OpenVINO handles semantic embedding and ranking. Tracked-source parsing and graph decisions stay on CPU.'
            $advice += New-SHModelAdvice $models.bge $sources $support 'Pinned OpenVINO NPU runtime; verify with the NPU inference smoke test' 'Rank relevant code and graph-linked context before the GPU review; cache eligible embeddings, not generated answers. Not a Bonsai generation device.' $null $null -NoSizing
        } else {
            $runtime = switch ($npu.Vendor) {
                'AMD' {'AMD Ryzen AI / ONNX Runtime execution provider; a supported vendor export and NPU-only proof are required'}
                'Qualcomm' {'Qualcomm QNN / ONNX Runtime HTP; a supported vendor export and NPU-only proof are required'}
                default {'A vendor-specific NPU runtime and a supported export are required'}
            }
            $role = 'No supported Silicon Handoff backend for this NPU; use CPU lexical ranking until validated.'
            $advice += [pscustomobject][ordered]@{
                Model='BGE Base EN v1.5 (test target, not the OpenVINO artifact)'; ModelId='bge-family'
                StackSupport='future-bridge-route'; Runtime=$runtime
                UseCase='Test a small embedding or ranking workload first. Compare against CPU and verify actual NPU execution before exposing it to the bridge.'
                Sizing='no-verified-artifact'; PlanningBytes=$null; PublishedArtifactBytes=$null
                UpstreamBytes=$null; UpstreamStatus='model-family-only'; Revision=$null; Files=@()
                SourceUrl='https://huggingface.co/BAAI/bge-base-en-v1.5'
            }
        }
        $devices.Add([pscustomobject][ordered]@{
            Device=$npu.Name; Kind='NPU'; PlanningBudgetBytes=$null; FreeNowBytes=$null
            CurrentStackRole=$role; Recommendations=@($advice)
        })
    }

    [pscustomobject][ordered]@{
        CatalogDate='2026-12-10'; StartingContextTokens=4096
        SourceLookup=$(if ($CheckModelSources) {'online-exact-file-metadata'} else {'offline-catalog'})
        SourcesConfirmed=@($sources.Values | Where-Object State -EQ 'listed-size-matches').Count
        SourceCount=$all.Count; Devices=@($devices.ToArray())
        Workflows=(Get-SHWorkflowIdeas -Devices $devices.ToArray())
        Notes=@(
            'Capacity is a planning estimate for one workload at 4K context, not an inference test. Free memory is a snapshot; reservations, KV cache and prompt sizes matter.',
            'An integrated GPU and CPU share RAM. Do not add their budgets or assume running models in parallel is faster.',
            'Keep Git and knowledge-graph evidence deterministic on CPU. Use NPU for verified embeddings/ranking and GPU for review/generation.',
            'Additional GPU runtimes need per-device model selection and proof of offload. Additional NPUs need a verified embedding adapter. The profiler does not implement or enable those routes.'
        )
    }
}

function Show-SHModelRecommendations {
    param([Parameter(Mandatory)]$Report)
    Write-Host ''
    Write-Host "Model and workload recommendations ($($Report.SourceLookup), catalog $($Report.CatalogDate))"
    if ($Report.SourceLookup -ne 'offline-catalog') {
        Write-Host "  Confirmed file sizes: $($Report.SourcesConfirmed)/$($Report.SourceCount). Publisher metadata only; no models downloaded."
    }
    foreach ($device in $Report.Devices) {
        Write-Host "  $($device.Device) [$($device.Kind)]"
        Write-Host "    $($device.CurrentStackRole)"
        foreach ($choice in $device.Recommendations) {
            $memory = if ($choice.PublishedArtifactBytes) { ' | {0:F2} GiB artifact' -f ($choice.PublishedArtifactBytes / 1GB) } else { '' }
            if ($choice.PlanningBytes) { $memory += ' | {0:F1} GiB planning budget' -f ($choice.PlanningBytes / 1GB) }
            Write-Host "    $($choice.Model)$memory"
            Write-Host "      $($choice.StackSupport); $($choice.Sizing). $($choice.Runtime)"
            Write-Host "      $($choice.UseCase)"
            Write-Host "      Source: $($choice.SourceUrl) [$($choice.UpstreamStatus)]"
        }
    }
    Write-Host 'Handoff options (advisory only):'
    if ($Report.Workflows.LocalPairs.Count) {
        foreach ($pair in $Report.Workflows.LocalPairs) {
            Write-Host "  Local edit on GPU $($pair.EditorSlot) ($($pair.EditorDevice)): $($pair.EditorModel)"
            Write-Host "  Separate review on GPU $($pair.ReviewerSlot) ($($pair.ReviewerDevice)): $($pair.ReviewerModel)"
            Write-Host "    $($pair.State). $($pair.ReviewRole)"
        }
    } else { Write-Host "  $($Report.Workflows.SequentialFallback)" }
    Write-Host "  $($Report.Workflows.GraphAndEvidence)"
    Write-Host "  Optional paid review: $($Report.Workflows.PaidReview.Role)"
    Write-Host "    $($Report.Workflows.PaidReview.Handoff) $($Report.Workflows.PaidReview.Scope)"
    foreach ($note in $Report.Notes) { Write-Host "  $note" }
}
