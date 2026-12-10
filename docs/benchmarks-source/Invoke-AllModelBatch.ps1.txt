# This coordinator changes dispatch only. The regular runner owns measurements and checkpoint validation.
function Get-TerminalTrials($Plan) {
    $done = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    if (!(Test-Path -LiteralPath $Plan.Output -PathType Leaf)) { return ,$done }
    $info = Get-Item -LiteralPath $Plan.Output
    if (($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $info.Length -gt 32MB) {
        throw "Unsafe or oversized checkpoint for $($Plan.Model)."
    }
    $known = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($trial in $Plan.Trials) { [void]$known.Add([string]$trial.run_id) }
    $data = [IO.File]::ReadAllText($Plan.Output, [Text.Encoding]::UTF8)
    if ($data.Length -and !$data.EndsWith([string][char]10)) {
        throw "Incomplete checkpoint for $($Plan.Model); finish any active batch before retrying."
    }
    $signature = $null
    foreach ($line in ($data -split '?
' | Where-Object { $_ -ne '' })) {
        $row = $line | ConvertFrom-Json -ErrorAction Stop
        if (($row.session_signature -cnotmatch '^[0-9a-f]{64}$') -or
            ($signature -and $row.session_signature -cne $signature) -or
            $row.model_id -cne $Plan.Model -or !$known.Contains([string]$row.run_id) -or
            $row.state -cnotin @('measured','failed','unsupported') -or !$done.Add([string]$row.run_id)) {
            throw "Invalid or mismatched checkpoint for $($Plan.Model). No rows have been changed by the planner."
        }
        $signature = $row.session_signature
    }
    return ,$done
}

function Get-HardwareStage($Trial) {
    if ($Trial.config.device -eq 'mixed') { return 'mixed-npu' }
    if ($Trial.config.npu -eq $true) { return 'arc-npu' }
    return 'arc-only'
}

function Invoke-AllModelBatch {
    param([string[]]$Ids, [hashtable]$Options, [string]$CommonScript)
    if ($Options.ContainsKey('Output')) {
        throw 'All models reuses a separate checkpoint per model. Use -CheckpointRoot, not -Output.'
    }
    $limit = if ($Options.ContainsKey('BatchSize')) { $Options.BatchSize } else { 10 }
    $stage = if ($Options.ContainsKey('Stage')) { $Options.Stage } else { 'Plan' }
    $planOptions = $Options.Clone()
    $planOptions['Stage'] = 'Plan'
    $planOptions.Remove('PrintMatrix')
    $stages = [ordered]@{'mixed-npu'='CPU + Arc + NPU'; 'arc-npu'='Arc + NPU'; 'arc-only'='Arc only'}
    $plans = [Collections.Generic.List[object]]::new()
    foreach ($id in $Ids) {
        if ($Options.ContainsKey('Specs') -and 'off' -notin $Options.Specs -and $id -notlike '*-mtp') {
            Write-Host "$id : skipped (this model has no MTP mode)."
            continue
        }
        $p = & $CommonScript -Model $id -DescribePlan @planOptions
        if ($LASTEXITCODE -ne 0 -or !$p) { throw "Could not plan $id." }
        if ($p.Availability -notin @('ready','unknown')) {
            Write-Warning "$id : skipped ($($p.Availability)). Its checkpoint was not modified."
            continue
        }
        $done = Get-TerminalTrials $p
        $slots = @{}
        foreach ($key in $stages.Keys) {
            $members = @($p.Trials | Where-Object { (Get-HardwareStage $_) -eq $key })
            $pending = @($members | Where-Object { !$done.Contains([string]$_.run_id) })
            $slots[$key] = [pscustomobject]@{Completed=$members.Count-$pending.Count; Pending=$pending; Selected=0}
        }
        $p | Add-Member -NotePropertyMembers @{ Slots=$slots; Expected=$done.Count; Order=$plans.Count }
        $plans.Add($p)
    }
    if (!$plans.Count) { Write-Host 'No eligible models for these settings. No benchmark started.'; return }

    $parent = Split-Path -Parent $plans[0].Output
    if (@($plans | Where-Object { (Split-Path -Parent $_.Output) -ine $parent }).Count) {
        throw 'All model checkpoints must share the same local folder.'
    }
    $sharedPause = Join-Path $parent 'all-models.pause'
    $remaining = $limit
    $jobs = [Collections.Generic.List[object]]::new()
    foreach ($key in $stages.Keys) {
        # Give the next slot to the least-complete model at this stage. Keep
        # that allocation in one contiguous segment per model to avoid extra reloads.
        while ($remaining -gt 0) {
            $candidates = @($plans | Where-Object { $_.Slots[$key].Selected -lt $_.Slots[$key].Pending.Count } |
                Sort-Object @{Expression={$_.Slots[$key].Completed+$_.Slots[$key].Selected}},Order)
            if (!$candidates.Count) { break }
            $candidates[0].Slots[$key].Selected++
            $remaining--
        }
        foreach ($p in ($plans | Sort-Object @{Expression={$_.Slots[$key].Completed}},Order)) {
            $slot = $p.Slots[$key]
            if ($slot.Selected) {
                $jobs.Add([pscustomobject]@{Plan=$p; Stage=$key; Count=$slot.Selected; First=$slot.Pending[0]})
            }
        }
        if (!$remaining) { break }
    }
    $planned = $limit - $remaining
    Write-Host "All models: $planned of up to $limit unfinished trials, across $(@($jobs | ForEach-Object {$_.Plan.Model} | Sort-Object -Unique).Count) models."
    Write-Host "Whole-batch pause marker: $sharedPause"
    foreach ($job in $jobs) {
        $t = $job.First
        Write-Host ("  {0}: {1} x {2}; next {3}/{4}, repeat {5} (saved: {6})" -f
            $stages[$job.Stage],$job.Count,$job.Plan.Model,$t.suite,$t.case_id,$t.repetition,$job.Plan.Expected)
    }
    if ($stage -ieq 'Plan') {
        if ($Options['PrintMatrix']) {
            foreach ($j in $jobs) {
                foreach ($trial in ($j.Plan.Slots[$j.Stage].Pending | Select-Object -First $j.Count)) {
                    $trial | ConvertTo-Json -Compress -Depth 8
                }
            }
        }
        Write-Host 'Plan only: no model loaded or checkpoint written.'
        return
    }
    if (!$planned) { Write-Host 'All eligible model checkpoints are complete.'; return }
    $segment = $Options.Clone()
    $segment['Stage'] = 'Run'
    $segment.Remove('PrintMatrix')
    $saved = 0
    foreach ($job in $jobs) {
        $p = $job.Plan
        if ((Test-Path -LiteralPath $sharedPause) -or (Test-Path -LiteralPath $p.Pause)) {
            Write-Host "Paused after $saved new records. Remove the pause marker to resume."
            return
        }
        $segment['BatchSize'] = $job.Count
        & $CommonScript -Model $p.Model -HardwareStage $job.Stage -ExpectedCompleted $p.Expected -SharedPause $sharedPause @segment
        if ($LASTEXITCODE -ne 0) { throw "Benchmark failed for $($p.Model), exit code $LASTEXITCODE. Existing records are intact." }
        $after = (Get-TerminalTrials $p).Count
        $added = $after - $p.Expected
        if ($added -lt 0 -or $added -gt $job.Count) { throw "Checkpoint changed unexpectedly for $($p.Model)." }
        $p.Expected = $after
        $saved += $added
        if ($added -lt $job.Count) {
            Write-Host "Stopped after $saved new records. Resume using the same settings."
            return
        }
    }
    Write-Host "All-model batch complete: $saved new records. Use the same settings to resume."
    return
}
