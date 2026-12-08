# Read-only component inventory and explicit per-component replacement decisions.
# Dot-source from Install.ps1 after loading Install-Dependencies.ps1.

function New-SHInstallRow {
    param([string]$Id, [string]$Name, [string]$State, [string]$Installed,
          [string]$Target, [string]$Detail, [string]$Reason = '')
    [pscustomobject]@{
        Id = $Id; Name = $Name; State = $State; Installed = $Installed
        Target = $Target; Detail = $Detail; Reason = $Reason
    }
}

function Get-SHPlanItem {
    param([string]$Path, [switch]$Directory)
    if (!$Path) { return $null }
    $name = [IO.Path]::GetFullPath($Path)
    $root = [IO.Path]::GetPathRoot($name)
    $parts = @($name.Substring($root.Length) -split '[\\/]' | Where-Object { $_ })
    $candidate = $root
    for ($i = 0; $i -le $parts.Count; $i++) {
        if ($i) { $candidate = Join-Path $candidate $parts[$i-1] }
        try { $entry = Get-Item -LiteralPath $candidate -Force -ErrorAction Stop }
        catch [Management.Automation.ItemNotFoundException] { return $null }
        if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            (!$entry.PSIsContainer -and $entry.LinkType -eq 'HardLink')) {
            throw 'A component inspection path contains a link. Use a separate regular local runtime.'
        }
        if ($entry.PSIsContainer -ne ($i -lt $parts.Count -or $Directory.IsPresent)) {
            throw 'A component inspection path is not the expected file or directory. No changes were made.'
        }
    }
    return $entry
}

function Get-SHPlanShortText {
    param($Item, [int]$Limit = 16384)
    if (!$Item -or $Item.Length -gt $Limit) { return $null }
    ([string](Get-Content -LiteralPath $Item.FullName -Raw -ErrorAction Stop)).Trim()
}

function Get-SHPlanHash {
    param($Item)
    if ($Item) { (Get-FileHash -LiteralPath $Item.FullName -Algorithm SHA256 -ErrorAction Stop).Hash }
}

function Get-SHPlanArtifactState {
    param([string]$Directory, $Artifact)
    if ($Artifact.file -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,160}$' -or
        $Artifact.sha256 -notmatch '^[0-9a-f]{64}$') { throw 'The release artifact pin is invalid.' }
    $entry = Get-SHPlanItem (Join-Path $Directory $Artifact.file)
    if (!$entry) { return 'missing' }
    if ((Get-SHPlanHash $entry) -ieq $Artifact.sha256) { return 'verified' }
    'mismatch'
}

function Get-SHPlanHashComparison {
    param([string]$Candidate, [string]$Expected)
    $source = Get-SHPlanItem $Expected
    if (!$source) { throw 'A required release package file is unavailable.' }
    $actual = Get-SHPlanItem $Candidate
    if (!$actual) { return 'missing' }
    if ((Get-SHPlanHash $actual) -ceq (Get-SHPlanHash $source)) { return 'verified' }
    'mismatch'
}

function Test-SHPlanAmd64Executable {
    param($Item)
    if (!$Item -or $Item.Length -lt 70) { return $false }
    # Validate the launcher architecture without executing an installed binary.
    $stream = [IO.File]::Open($Item.FullName, 'Open', 'Read', 'Read')
    $reader = [IO.BinaryReader]::new($stream)
    try {
        if ($reader.ReadUInt16() -ne 0x5a4d) { return $false }
        $stream.Position = 0x3c
        $offset = $reader.ReadUInt32()
        if ($offset -lt 64 -or $offset -gt 16777216 -or ($offset + 6) -gt $stream.Length) { return $false }
        $stream.Position = $offset
        return $reader.ReadUInt32() -eq 0x00004550 -and $reader.ReadUInt16() -eq 0x8664
    } catch [IO.EndOfStreamException] {
        return $false
    } finally { $reader.Dispose() }
}

function Get-SHPlanNpuPackages {
    param([string]$SitePackages, [string[]]$Pins)
    $installed = @{}
    $unreadable = $false
    if (Get-SHPlanItem $SitePackages -Directory) {
        $definitions = @(Get-ChildItem -LiteralPath $SitePackages -Force -Directory -Filter '*.dist-info' |
            Select-Object -First 513)
        if ($definitions.Count -gt 512) { throw 'Too many installed Python packages to inventory safely.' }
        foreach ($dir in $definitions) {
            $meta = Get-SHPlanItem (Join-Path $dir.FullName 'METADATA')
            if (!$meta -or $meta.Length -gt 1048576) { $unreadable = $true; continue }
            $data = Get-Content -LiteralPath $meta.FullName -Raw -ErrorAction Stop
            $header = ($data -split '\r?\n\r?\n', 2)[0]
            $name = [regex]::Match($header, '(?m)^Name: ([a-zA-Z0-9._-]+)\r?$').Groups[1].Value
            $version = [regex]::Match($header, '(?m)^Version: ([A-Za-z0-9!+._-]+)\r?$').Groups[1].Value
            if (!$name -or !$version) { $unreadable = $true; continue }
            $name = $name.ToLowerInvariant() -replace '[-_.]+', '-'
            if ($installed.ContainsKey($name)) { $unreadable = $true; continue }
            # Inventory names of unconditional dependencies only. pip check performs
            # actual PEP 508 markers and version checks after an approved install.
            $requires = @([regex]::Matches($header, '(?m)^Requires-Dist: ([a-zA-Z0-9._-]+)[^;\r\n]*\r?$') |
                ForEach-Object { $_.Groups[1].Value.ToLowerInvariant() -replace '[-_.]+', '-' })
            $installed[$name] = @{Version=$version; Requires=$requires}
        }
    }
    $found = [Collections.Generic.List[string]]::new()
    $outdated = $false
    $missing = $false
    $needed = [Collections.Generic.Queue[string]]::new()
    foreach ($pin in $Pins) {
        if ($pin -cnotmatch '^([a-z0-9._-]+)==([a-zA-Z0-9!+._-]+)$') { throw 'The NPU package pin is invalid.' }
        $name = $Matches[1] -replace '[-_.]+', '-'
        $want = $Matches[2]
        if (!$installed.ContainsKey($name)) { $missing = $true; continue }
        $found.Add("$name==$($installed[$name].Version)")
        if ($installed[$name].Version -cne $want) { $outdated = $true }
        $needed.Enqueue($name)
    }
    $seen = [Collections.Generic.HashSet[string]]::new()
    while ($needed.Count) {
        $name = $needed.Dequeue()
        if (!$seen.Add($name)) { continue }
        if (!$installed.ContainsKey($name)) { $missing = $true; continue }
        foreach ($dependency in $installed[$name].Requires) { $needed.Enqueue($dependency) }
    }
    [pscustomobject]@{Found=$found.ToArray(); Missing=$missing; Outdated=$outdated; Unreadable=$unreadable}
}

function Get-SHInstallPlan {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$RuntimeRoot, [Parameter(Mandatory)][string]$Package,
          [Parameter(Mandatory)]$Manifest, [Parameter(Mandatory)][string[]]$RuntimeFiles,
          [string]$OneApi, [string]$EngineBinDirectory, [string]$CtagsDirectory, [string]$ShortcutPath,
          [switch]$EnableNpu, [switch]$BuildCSharpGraph, [switch]$NoShortcut)

    $runtimeDrive = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($RuntimeRoot))
    if ($IsWindows -and ($runtimeDrive -notmatch '^[A-Za-z]:\\$' -or
        [IO.DriveInfo]::new($runtimeDrive).DriveType -ne [IO.DriveType]::Fixed)) {
        throw 'Choose a fixed local Windows drive for the runtime; no network or removable storage is inspected.'
    }
    $runtime = Get-SHPlanItem $RuntimeRoot -Directory
    $marker = Get-SHPlanItem (Join-Path $RuntimeRoot '.silicon-handoff-runtime')
    $profile = 'Silicon Handoff runtime v1'
    if ($marker -and (Get-SHPlanShortText $marker) -cne 'silicon-handoff runtime v1') {
        New-SHInstallRow runtime 'Runtime folder' blocked 'Different or invalid runtime marker' $profile 'Choose a new local folder; nothing in this runtime will be replaced.'
        return
    }
    if (!$marker -and $runtime -and (Get-ChildItem -LiteralPath $RuntimeRoot -Force | Select-Object -First 1)) {
        New-SHInstallRow runtime 'Runtime folder' blocked 'Unrecognized non-empty folder' $profile 'Choose a new local folder; nothing in this runtime will be replaced.'
        return
    }
    if ($marker) { New-SHInstallRow runtime 'Runtime folder' reuse 'Recognized v1 runtime' $profile 'Existing data stays in place.' }
    else { New-SHInstallRow runtime 'Runtime folder' new 'None' $profile 'A separate local runtime will be initialized.' }

    $commit = [string]$Manifest.engine.commit
    if ($commit -cnotmatch '^[0-9a-f]{40}$') { throw 'The engine commit pin is invalid.' }
    $provenance = Get-SHPlanItem (Join-Path $RuntimeRoot 'engine-provenance.txt')
    $pending = Get-SHPlanItem (Join-Path $RuntimeRoot '.engine-install-pending.json')
    $bin = Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\build-sycl2026\bin'
    $binaries = @('llama-server.exe', 'ggml-sycl.dll', 'llama-server-impl.dll')
    $present = @($binaries | Where-Object { (Get-SHPlanItem (Join-Path $bin $_)).Length -gt 0 })
    if ($provenance) {
        $fields = [regex]::Match(([string](Get-SHPlanShortText $provenance)), '^(Built from upstream commit |User-supplied trusted native SYCL build; expected source commit: )([0-9a-f]{40})$')
        $old = if ($fields.Success) { $fields.Groups[2].Value } else { 'Unrecognized engine provenance' }
        if (!$fields.Success -or $old -cne $commit -or $present.Count -ne $binaries.Count) {
            New-SHInstallRow engine 'Native SYCL engine' blocked $old $commit 'Incompatible provenance or incomplete binaries. Install in a new runtime folder; the existing core is not replaced.'
        } else {
            $detail = if ($fields.Groups[1].Value.StartsWith('User-supplied')) {
                'Trusted prebuilt kit with matching recorded commit; not a publisher attestation.'
            } else { 'Matching recorded build commit and expected files; no publisher binary signature is available.' }
            New-SHInstallRow engine 'Native SYCL engine' reuse $old $commit $detail
        }
    } elseif ($pending) {
        $intent = $null
        try { $intent = Get-SHPlanShortText $pending | ConvertFrom-Json -ErrorAction Stop } catch {}
        $mode = if ($EngineBinDirectory) { 'trusted-prebuilt' } else { 'pinned-source' }
        $inputHash = if ($EngineBinDirectory) {
            Get-SHPlanHash (Get-SHPlanItem (Join-Path $EngineBinDirectory 'llama-server.exe'))
        } else { $null }
        if (!$intent -or $intent.commit -cne $commit -or $intent.mode -cne $mode -or
            $intent.hash -cne $inputHash -or ($EngineBinDirectory -and !$inputHash)) {
            New-SHInstallRow engine 'Native SYCL engine' blocked 'Different or unverified interrupted build' $commit 'Re-run with the original inputs or choose a new runtime folder.'
        } else {
            New-SHInstallRow engine 'Native SYCL engine' replace 'Interrupted build with matching inputs' $commit 'Resume only the existing pinned build or trusted prebuilt copy.' repair
        }
    } elseif ($present.Count -or (Get-SHPlanItem $bin -Directory)) {
        New-SHInstallRow engine 'Native SYCL engine' blocked 'Unrecorded binary directory' $commit 'Unrecorded engine files cannot be trusted or overwritten. Choose a new runtime folder.'
    } else {
        New-SHInstallRow engine 'Native SYCL engine' new 'None' $commit 'Build the pinned source or use the explicitly supplied trusted prebuilt kit.'
    }

    $modelRoot = Join-Path $RuntimeRoot 'models'
    $model = Get-SHPlanArtifactState $modelRoot $Manifest.bonsai
    $otherModel = if ($model -eq 'missing' -and (Get-SHPlanItem $modelRoot -Directory)) {
        Get-ChildItem -LiteralPath $modelRoot -File -Filter 'Ternary-Bonsai-*.gguf' | Select-Object -First 1
    }
    switch ($model) {
        verified { New-SHInstallRow bonsai 'Bonsai model' reuse 'SHA-256 matches the pin' $Manifest.bonsai.file 'No download or replacement.' }
        mismatch { New-SHInstallRow bonsai 'Bonsai model' blocked 'Same name, different SHA-256' $Manifest.bonsai.file 'Use a separate runtime folder; the existing model is not moved or overwritten.' }
        missing {
            if ($otherModel) { New-SHInstallRow bonsai 'Bonsai model' replace 'Other Bonsai model already present' $Manifest.bonsai.file 'Add the pinned model alongside existing models; do not remove them.' update }
            else { New-SHInstallRow bonsai 'Bonsai model' new 'None' $Manifest.bonsai.file 'Install only the pinned model.' }
        }
    }

    $openVersion = [string]$Manifest.opencode.version
    if ($openVersion -cnotmatch '^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?$') { throw 'The OpenCode version pin is invalid.' }
    $openRoot = Join-Path $RuntimeRoot 'OpenCode'
    $openTarget = Join-Path $openRoot "v$openVersion"
    $openDir = Get-SHPlanItem $openTarget -Directory
    $archiveRoot = Join-Path $RuntimeRoot 'downloads'
    $archive = Get-SHPlanArtifactState $archiveRoot $Manifest.opencode
    $priorOpen = if (Get-SHPlanItem $openRoot -Directory) {
        @(Get-ChildItem -LiteralPath $openRoot -Directory -Filter 'v*' |
           Where-Object { $_.Name -cmatch '^v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?$' -and $_.Name -cne "v$openVersion" } |
           Sort-Object Name | Select-Object -First 3 -ExpandProperty Name) -join ', '
    }
    if ($archive -eq 'mismatch') {
        New-SHInstallRow opencode 'OpenCode harness' blocked 'Existing archive has a different SHA-256' "v$openVersion" 'Use a separate runtime folder; the incompatible archive is not moved or overwritten.'
    } elseif ($openDir) {
        $binary = Get-SHPlanItem (Join-Path $openTarget 'opencode.exe')
        if (!$binary -or !$binary.Length) {
            New-SHInstallRow opencode 'OpenCode harness' blocked "v$openVersion is incomplete" "v$openVersion" 'Use a separate runtime folder; incomplete existing binaries are not replaced.'
        } elseif ($archive -eq 'verified') {
            try {
                Assert-SHOpenCodeExecutable -Archive (Join-Path $archiveRoot $Manifest.opencode.file) -Directory $openTarget
                New-SHInstallRow opencode 'OpenCode harness' reuse "v$openVersion verified" "v$openVersion" 'Executable matches the pinned archive.'
            } catch {
                New-SHInstallRow opencode 'OpenCode harness' blocked "v$openVersion binary does not match" "v$openVersion" 'Use a separate runtime folder; the installed executable is not overwritten.'
            }
        } else {
            New-SHInstallRow opencode 'OpenCode harness' new "v$openVersion executable present; pinned archive missing" "v$openVersion" 'Restore the pinned archive and verify the existing executable without replacing it.'
        }
    } elseif ($priorOpen) {
        New-SHInstallRow opencode 'OpenCode harness' replace $priorOpen "v$openVersion" 'Install the pinned version in its own directory and keep other versions.' update
    } else {
        New-SHInstallRow opencode 'OpenCode harness' new 'No installed version' "v$openVersion" 'Install only the pinned version.'
    }

    $venv = Join-Path $RuntimeRoot 'NPU-Bench\2026-12-08-portable\venv'
    $venvDir = Get-SHPlanItem $venv -Directory
    $exe = Get-SHPlanItem (Join-Path $venv 'Scripts\python.exe')
    $cfgFile = Get-SHPlanItem (Join-Path $venv 'pyvenv.cfg')
    $cfg = Get-SHPlanShortText $cfgFile
    $version = [regex]::Match(([string]$cfg), '(?m)^version\s*=\s*(3\.[0-9]+\.[0-9]+)\r?$').Groups[1].Value
    $pythonTarget = 'Private x64 Python 3.12-3.14 with Tk'
    $parsedVersion = $null
    $supportedPython = [version]::TryParse($version, [ref]$parsedVersion) -and $parsedVersion.Minor -in (12..14)
    if (!$venvDir) {
        New-SHInstallRow python 'Private Python environment' new 'None' $pythonTarget 'Create a private environment from the selected compatible interpreter.'
    } elseif (!$supportedPython -or !(Test-SHPlanAmd64Executable $exe) -or
              $cfg -notmatch '(?mi)^include-system-site-packages\s*=\s*false\r?$') {
        New-SHInstallRow python 'Private Python environment' blocked 'Incomplete or incompatible private environment' $pythonTarget 'Choose a new runtime folder; the existing environment is not replaced.'
    } else {
        New-SHInstallRow python 'Private Python environment' reuse "Python $version x64" $pythonTarget 'Private environment metadata and launcher architecture match; setup still verifies the interpreter and Tk.'
    }

    $npuModelStatus = @()
    $npuPin = $Manifest.npu.pythonPackages -join ', '
    if ($EnableNpu) {
        if (!$Manifest.npu.pythonPackages.Count -or $Manifest.npu.modelDirectory -notmatch
            '^[A-Za-z0-9][A-Za-z0-9._-]*(?:[/\\][A-Za-z0-9][A-Za-z0-9._-]*)*$') {
            throw 'The release NPU component metadata is incomplete.'
        }
        $npuPath = Join-Path $RuntimeRoot $Manifest.npu.modelDirectory
        $npuModelStatus = @($Manifest.npu.artifacts | ForEach-Object { Get-SHPlanArtifactState $npuPath $_ })
        if (!$npuModelStatus.Count) { throw 'The release lacks NPU model artifact pins.' }
        if ($npuModelStatus -contains 'mismatch') {
            New-SHInstallRow npu-model 'Intel NPU embedding model' blocked 'Model SHA-256 mismatch' 'Pinned BGE assets' 'Use a separate runtime folder; existing model assets are not moved or overwritten.'
        } elseif ($npuModelStatus -contains 'missing' -and $npuModelStatus -contains 'verified') {
            New-SHInstallRow npu-model 'Intel NPU embedding model' replace 'Some pinned model assets are missing' 'Pinned BGE assets' 'Restore missing pinned files and preserve files already verified.' repair
        } elseif ($npuModelStatus -contains 'missing') {
            New-SHInstallRow npu-model 'Intel NPU embedding model' new 'None' 'Pinned BGE assets' 'Install the pinned weights, graph and tokenizer.'
        } else {
            New-SHInstallRow npu-model 'Intel NPU embedding model' reuse 'All SHA-256 pins match' 'Pinned BGE assets' 'No download or replacement.'
        }
        $deps = Get-SHPlanNpuPackages (Join-Path $venv 'Lib\site-packages') $Manifest.npu.pythonPackages
        $have = if ($deps.Found.Count) { $deps.Found -join ', ' } else { 'No pinned NPU packages found' }
        if ($deps.Outdated) {
            New-SHInstallRow npu-python 'Intel NPU Python packages' replace $have $npuPin 'Install only the release-pinned package versions; check dependencies afterward.' update
        } elseif ($deps.Unreadable -or ($deps.Missing -and $deps.Found.Count)) {
            New-SHInstallRow npu-python 'Intel NPU Python packages' replace $have $npuPin 'Installed package metadata or dependency names are incomplete; repair and verify.' repair
        } elseif ($deps.Missing) {
            New-SHInstallRow npu-python 'Intel NPU Python packages' new $have $npuPin 'Install the release-pinned packages.'
        } else {
            New-SHInstallRow npu-python 'Intel NPU Python packages' reuse $have $npuPin 'Pins and unconditional dependency names match; use pip check to validate dependency ranges.'
        }
    } else {
        New-SHInstallRow npu-model 'Intel NPU embedding model' skip 'Not inspected' 'Optional' 'NPU was not selected; existing files are left alone.'
        New-SHInstallRow npu-python 'Intel NPU Python packages' skip 'Not inspected' 'Optional' 'NPU was not selected; existing packages are left alone.'
    }

    $diffs = @{}
    foreach ($relative in $RuntimeFiles) {
        if ($relative -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*(?:[/\\][A-Za-z0-9][A-Za-z0-9._-]*)*$') {
            throw 'A release payload path is not a safe relative path.'
        }
        $diffs[$relative] = Get-SHPlanHashComparison (Join-Path $RuntimeRoot $relative) (Join-Path $Package $relative)
    }
    $counts = @($diffs.Values | Where-Object { $_ -ne 'verified' }).Count
    $verified = $RuntimeFiles.Count - $counts
    $replaced = @($diffs.Values | Where-Object { $_ -eq 'mismatch' }).Count
    $bridgeTarget = "$($RuntimeFiles.Count) release payload files"
    if (!$counts) { New-SHInstallRow bridge 'Bridge and control UI' reuse 'All source hashes match' $bridgeTarget 'Skip replacing the already matching payload.' }
    elseif ($replaced -or $verified) {
        $reason = if ($replaced) { 'update' } else { 'repair' }
        New-SHInstallRow bridge 'Bridge and control UI' replace "$verified matching, $replaced changed" $bridgeTarget 'Apply only after approval; retain existing runtime data and any backed-up files.' $reason
    } else { New-SHInstallRow bridge 'Bridge and control UI' new 'None' $bridgeTarget 'Copy the public release payload only.' }

    $wrapper = Get-SHPlanItem (Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2\service-manager\OneApiEnv.cmd')
    $wrapperText = Get-SHPlanShortText $wrapper
    $targetWrapper = @('@echo off', ('call "' + $OneApi + '" intel64 >nul'), 'if errorlevel 1 exit /b 1', 'set') -join "`n"
    if (!$wrapper) { New-SHInstallRow oneapi 'Intel oneAPI launcher' new 'None' 'Selected local oneAPI environment' 'Generate the launcher without changing oneAPI itself.' }
    elseif (($wrapperText -replace '\r\n', "`n") -ceq $targetWrapper) {
        New-SHInstallRow oneapi 'Intel oneAPI launcher' reuse 'Launcher matches' 'Selected local oneAPI environment' 'No rewrite.'
    } else { New-SHInstallRow oneapi 'Intel oneAPI launcher' replace 'Launcher contains different settings' 'Selected local oneAPI environment' 'Update only the launch wrapper, not the installed toolkit.' update }

    $roslynTarget = 'Optional .NET 11 graph helper'
    if (!$BuildCSharpGraph) { New-SHInstallRow roslyn 'Roslyn code graph' skip 'Not inspected' $roslynTarget 'No build requested.' }
    else {
        $jobs = Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2'
        $dll = Get-SHPlanItem (Join-Path $jobs 'bin\Release\net11.0\SourceGraph.dll')
        $inputs = @('SourceGraph.cs', 'SourceGraph.csproj', 'NuGet.Config')
        $changed = @($inputs | Where-Object { $diffs["ReviewBridge\jobs-v2\$_"] -ne 'verified' })
        if ($dll -and $dll.Length -and !$changed.Count) {
            New-SHInstallRow roslyn 'Roslyn code graph' reuse 'Build output and matching source files present' $roslynTarget 'No rebuild; output provenance is not signed.'
        } elseif ($dll) { New-SHInstallRow roslyn 'Roslyn code graph' replace 'Existing output lacks matching source' $roslynTarget 'Rebuild the optional graph from release source.' update }
        else { New-SHInstallRow roslyn 'Roslyn code graph' new 'No built output' $roslynTarget 'Build from the pinned bridge source.' }
    }

    if (!$CtagsDirectory) { New-SHInstallRow ctags 'Universal Ctags' skip 'Not inspected' 'Optional local kit' 'No replacement source requested.' }
    else {
        $inputKit = Get-SHPlanItem $CtagsDirectory -Directory
        if (!$inputKit -or !(Get-SHPlanItem (Join-Path $CtagsDirectory 'ctags.exe'))) { throw 'The supplied local Ctags kit is incomplete.' }
        $ctagsRoot = Join-Path $RuntimeRoot 'ReviewBridge\tools\ctags'
        $previousCtags = Get-SHPlanItem $ctagsRoot -Directory
        $compared = @(Get-ChildItem -LiteralPath $inputKit.FullName -File |
            Where-Object { $_.Name -eq 'ctags.exe' -or $_.Extension -eq '.dll' } |
            ForEach-Object { Get-SHPlanHashComparison (Join-Path $ctagsRoot $_.Name) $_.FullName })
        if ($compared -notcontains 'missing' -and $compared -notcontains 'mismatch') {
            New-SHInstallRow ctags 'Universal Ctags' reuse 'Executable and supplied DLLs match' 'Supplied local kit' 'No rewrite.'
        } elseif ($previousCtags) {
            New-SHInstallRow ctags 'Universal Ctags' replace 'Existing local kit differs or is incomplete' 'Supplied local kit' 'Replace only files supplied by the user after approval.' update
        } else { New-SHInstallRow ctags 'Universal Ctags' new 'None' 'Supplied local kit' 'Use the explicitly supplied binaries.' }
    }

    if ($NoShortcut -or !$ShortcutPath) {
        New-SHInstallRow shortcut 'Start menu shortcut' skip 'Not inspected' 'Optional shortcut' 'No shortcut write requested.'
    } else {
        $item = Get-SHPlanItem $ShortcutPath
        if (!$item) { New-SHInstallRow shortcut 'Start menu shortcut' new 'None' 'Local launcher' 'Create a shortcut for this runtime.' }
        else {
            $matches = $false
            try {
                $shell = New-Object -ComObject WScript.Shell
                $current = $shell.CreateShortcut($item.FullName)
                $control = Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2\service-manager\control.py'
                $icon = Join-Path (Split-Path $control -Parent) 'silicon-handoff.ico'
                $matches = $current.TargetPath -ieq (Join-Path $venv 'Scripts\pythonw.exe') -and
                    $current.Arguments -ceq ('-I -B "' + $control + '" ui') -and
                    $current.WorkingDirectory -ieq $RuntimeRoot -and $current.IconLocation -ieq "$icon,0" -and
                    (Get-SHPlanItem $icon)
            } catch {}
            if ($matches) { New-SHInstallRow shortcut 'Start menu shortcut' reuse 'Shortcut and icon match' 'Local launcher' 'No rewrite.' }
            else { New-SHInstallRow shortcut 'Start menu shortcut' replace 'Existing shortcut differs' 'Local launcher' 'Refresh only the selected shortcut after approval.' update }
        }
    }
}

function Get-SHNativeBuildPlan {
    param($Engine, $Manifest, [string]$RuntimeRoot, [string]$ArtifactDirectory, [switch]$Offline,
          [string]$EngineBinDirectory, [string]$VisualStudioPath, [string]$WindowsSdkVersion)
    if (!$Engine -or $Engine.State -notin @('new','replace') -or $EngineBinDirectory) {
        $why = if ($EngineBinDirectory) { 'Trusted prebuilt engine selected.' }
            elseif ($Engine.State -eq 'reuse') { 'The exact compatible engine will be reused.' }
            else { 'No source build is planned for this runtime.' }
        $rows = @(
            (New-SHInstallRow cmake 'Standalone CMake' skip '' '' $why),
            (New-SHInstallRow ninja 'Standalone Ninja' skip '' '' $why),
            (New-SHInstallRow microsoft-buildtools 'Microsoft x64 C++ tools and Windows SDK' skip '' '' $why)
        )
        return [pscustomobject]@{SourceBuild=$false; Host=$null; Rows=$rows}
    }
    $kit = @{RuntimeRoot=$RuntimeRoot; Manifest=$Manifest; ArtifactDirectory=$ArtifactDirectory; Offline=$Offline}
    $rows = @(Get-SHNativeToolPlan @kit)
    $paths = Get-SHNativeToolPaths -RuntimeRoot $RuntimeRoot -Manifest $Manifest
    try {
        Assert-SHNativeBuildCache -Build (Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\build-sycl2026') -CMake $paths.CMake -Ninja $paths.Ninja
    } catch {
        $rows += New-SHInstallRow native-cache 'Interrupted native build cache' blocked 'Different build tools or unsafe cache' '' $_.Exception.Message
    }
    $selection = @{VisualStudioPath=$VisualStudioPath; WindowsSdkVersion=$WindowsSdkVersion}
    $hostState = Get-MicrosoftBuildToolsStatus @selection
    if ($hostState.Ready) {
        $rows += New-SHInstallRow microsoft-buildtools 'Microsoft x64 C++ tools and Windows SDK' reuse (
            [string]$hostState.WindowsSdkVersion) ([string]$hostState.WindowsSdkVersion) 'Use the detected tools and verify them again inside x64 oneAPI.'
    } else {
        $rows += New-SHInstallRow microsoft-buildtools 'Microsoft x64 C++ tools and Windows SDK' new 'Missing compatible MSVC or Windows SDK' (
            $(if ($WindowsSdkVersion) { $WindowsSdkVersion } else { 'Windows SDK 10.0.26100.0 or later' })) (
            'Use a compatible existing SDK, or explicitly request Microsoft setup with -InstallMicrosoftBuildTools. ' + $hostState.Summary)
    }
    [pscustomobject]@{SourceBuild=$true; Host=$hostState; Rows=$rows}
}

function Confirm-SHInstallComponent {
    [CmdletBinding()]
    param([Parameter(Mandatory)]$Component, [switch]$NonInteractive)
    if ($Component.State -ne 'replace') { return $Component.State -in @('new','reuse') }
    if ($NonInteractive -or [Console]::IsInputRedirected) { return $false }
    Write-Host ("{0}: {1} -> {2}. {3}" -f $Component.Name, $Component.Installed, $Component.Target, $Component.Detail)
    try { $answer = Read-Host ("Approve this {0} of {1}? [y/N]" -f $Component.Reason, $Component.Name) }
    catch { return $false }
    return $answer -match '^\s*(y|yes)\s*$'
}
