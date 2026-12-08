#requires -Version 7.2
[CmdletBinding()]
param(
    [string]$RuntimeRoot = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SiliconHandoff\runtime'),
    [string]$OneApiVars, [string]$PythonExe, [string]$ArtifactDirectory, [string]$EngineBinDirectory,
    [switch]$EnableNpu, [string]$WheelDirectory, [switch]$BuildCSharpGraph, [string]$CtagsDirectory,
    [switch]$Offline, [switch]$NoShortcut, [switch]$CheckOnly, [switch]$PlanOnly,
    [switch]$SkipNpu, [switch]$SkipCSharpGraph, [switch]$NonInteractive
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Install-Dependencies.ps1')
. (Join-Path $PSScriptRoot 'Install-Plan.ps1')
Assert-SHWindows
if ($EnableNpu -and $SkipNpu) { throw 'Choose -EnableNpu or -SkipNpu, not both.' }
if ($BuildCSharpGraph -and $SkipCSharpGraph) { throw 'Choose -BuildCSharpGraph or -SkipCSharpGraph, not both.' }
$repo = Split-Path $PSScriptRoot -Parent
$package = Join-Path $repo 'package'
$manifestPath = Join-Path $repo 'dependencies.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$RuntimeRoot = [IO.Path]::GetFullPath($RuntimeRoot).TrimEnd('\')
if (!$RuntimeRoot -or $RuntimeRoot -eq [IO.Path]::GetPathRoot($RuntimeRoot).TrimEnd('\') -or
    $RuntimeRoot.StartsWith('\\') -or $RuntimeRoot -match '\\OneDrive(?: - [^\\]+)?(?:\\|$)' -or
    ($RuntimeRoot + '\').StartsWith(($repo.TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase) -or
    ($repo.TrimEnd('\') + '\').StartsWith(($RuntimeRoot + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use a separate local runtime folder outside the checkout and OneDrive. Do not use a drive root or network share.'
}
Assert-SHCmdPath $RuntimeRoot
$runtimeDrive = [IO.Path]::GetPathRoot($RuntimeRoot)
if ($runtimeDrive -notmatch '^[A-Za-z]:\\$' -or
    [IO.DriveInfo]::new($runtimeDrive).DriveType -ne [IO.DriveType]::Fixed) {
    throw 'Choose a fixed local Windows drive for the runtime; no network or removable storage is inspected.'
}
# Validate from the drive root first, before probing any paths below the runtime.
[void](Get-SHPlanItem $RuntimeRoot -Directory)

function Invoke-SHOfflineProbe {
    param([scriptblock]$Operation)
    if (!$Offline) { & $Operation; return }
    $quiet = @{DOTNET_CLI_TELEMETRY_OPTOUT='1'; DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1';
        DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true'; GIT_NO_LAZY_FETCH='1'}
    $previous = @{}
    foreach ($name in $quiet.Keys) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
    try {
        foreach ($name in $quiet.Keys) { [Environment]::SetEnvironmentVariable($name, $quiet[$name], 'Process') }
        & $Operation
    } finally {
        foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
    }
}
$git = Get-SHExecutable 'git.exe' -Known @((Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))
$cmake = Find-SHCMake
$oneapi = Find-SHOneApi $OneApiVars
function Test-SHCompatiblePython {
    param([string]$Executable)
    if (!$Executable) { return $false }
    try {
        & $Executable -I -B -c 'import sys, sysconfig; sys.exit(int(not (sys.implementation.name == "cpython" and (3, 12) <= sys.version_info[:2] < (3, 15) and sysconfig.get_platform() == "win-amd64")))' 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}
$oldPythonAuto = [Environment]::GetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL', 'Process')
$oldLauncherAuto = [Environment]::GetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL', 'Process')
try {
    # Python Install Manager aliases must not download a runtime as a side
    # effect of discovery, including when planning in an otherwise clean system.
    [Environment]::SetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL', 'false', 'Process')
    [Environment]::SetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL', $null, 'Process')
    $python = $null
    try { $python = Find-SHPython $PythonExe }
    catch {
        if ($PythonExe) { throw }
        # A disabled Windows Store launcher can throw instead of returning an exit
        # code. Ignore that alias and try the real interpreters already on PATH.
        Write-Host 'The default Python launcher is unavailable; checking installed interpreters.'
    }
    if (!(Test-SHCompatiblePython $python)) { $python = $null }
    if (!$python -and $PythonExe) {
        throw '-PythonExe must select 64-bit CPython 3.12, 3.13 or 3.14 with venv and Tk. No version was downloaded or changed.'
    }
    if (!$python -and !$PythonExe) {
        $interpreters = @(Get-Command 'python.exe' -All -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notlike '*\WindowsApps\python.exe' } | Select-Object -ExpandProperty Source -Unique)
        foreach ($exe in $interpreters) {
            try { $python = Find-SHPython $exe } catch { continue }
            if (Test-SHCompatiblePython $python) { break }
            $python = $null
        }
    }
} finally {
    [Environment]::SetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL', $oldPythonAuto, 'Process')
    [Environment]::SetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL', $oldLauncherAuto, 'Process')
}
$dotnet = Get-SHExecutable 'dotnet.exe' -Known @((Join-Path $env:ProgramFiles 'dotnet\dotnet.exe'))
if ($oneapi) { Assert-SHCmdPath $oneapi }
$runtimeFiles = @(
    'OpenCode\NpuSearch.py', 'ReviewBridge\review_bridge.py',
    'ReviewBridge\jobs-v2\backends.py', 'ReviewBridge\jobs-v2\graph.py',
    'ReviewBridge\jobs-v2\job.py', 'ReviewBridge\jobs-v2\routing.py', 'ReviewBridge\jobs-v2\snapshot.py',
    'ReviewBridge\jobs-v2\knowledge.py', 'ReviewBridge\jobs-v2\semantic_cache.py',
    'ReviewBridge\jobs-v2\SourceGraph.cs', 'ReviewBridge\jobs-v2\SourceGraph.csproj', 'ReviewBridge\jobs-v2\NuGet.Config',
    'ReviewBridge\jobs-v2\Job.cmd', 'ReviewBridge\jobs-v2\test_jobs.py',
    'ReviewBridge\jobs-v2\service-manager\common.py', 'ReviewBridge\jobs-v2\service-manager\control.py',
    'ReviewBridge\jobs-v2\service-manager\service.py', 'ReviewBridge\jobs-v2\service-manager\test_service.py',
    'ReviewBridge\jobs-v2\service-manager\panel_theme.py', 'ReviewBridge\jobs-v2\service-manager\test_panel_theme.py',
    'ReviewBridge\jobs-v2\service-manager\enabled-for-jobs'
)
$jobs = Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2'
$service = Join-Path $jobs 'service-manager'
$venv = Join-Path $RuntimeRoot 'NPU-Bench\2026-12-08-portable\venv'
$runPython = Join-Path $venv 'Scripts\python.exe'
$provenance = Join-Path $RuntimeRoot 'engine-provenance.txt'
$haveEngine = [bool](Get-SHPlanItem $provenance) -and
    [bool](Get-SHPlanItem (Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\build-sycl2026\bin\llama-server.exe'))
Write-Host "Silicon Handoff runtime: $RuntimeRoot"
Write-Host "Git:       $git"
Write-Host "CMake:     $cmake"
Write-Host "oneAPI:    $oneapi"
Write-Host "Python:    $python"
Write-Host "dotnet:    $dotnet (optional)"
Show-SHHardware
$npuDetected = $false
$npuEvidence = ''
if (!$SkipNpu -and !$PSBoundParameters.ContainsKey('EnableNpu')) {
    try {
        $npuDetected = [bool](Get-CimInstance Win32_PnPEntity -ErrorAction Stop | Where-Object {
            $_.Name -match 'Intel.*(NPU|AI Boost|Neural)' -and $_.Present -ne $false -and
            $_.ConfigManagerErrorCode -eq 0
        } | Select-Object -First 1)
        if ($npuDetected) { $npuEvidence = 'Windows reported a working device' }
    } catch {
        try {
            $npuDetected = [bool](Get-CimInstance Win32_PnPSignedDriver -ErrorAction Stop | Where-Object {
                $_.IsSigned -eq $true -and $_.DeviceName -match 'Intel.*(NPU|AI Boost|Neural)' -and $_.DriverVersion
            } | Select-Object -First 1)
            if ($npuDetected) { $npuEvidence = 'signed Intel NPU driver listed; active hardware not verified' }
        } catch { }
        if (!$npuDetected) {
            Write-Warning 'NPU detection could not be completed. Use -EnableNpu if you have confirmed a supported Intel NPU.'
        }
    }
}
$installNpu = !$SkipNpu -and ($EnableNpu -or $npuDetected)
$hasNet11 = $false
if ($dotnet -and !$SkipCSharpGraph) {
    try {
        $installedSdks = @(Invoke-SHOfflineProbe {
            $sdks = @(& $dotnet --list-sdks 2>$null)
            if ($LASTEXITCODE -eq 0) { $sdks }
        })
        $hasNet11 = [bool]($installedSdks -match '^11\.0\.')
    } catch { Write-Warning 'Could not read installed .NET SDKs. The lightweight graph is still available.' }
}
$installGraph = !$SkipCSharpGraph -and
    ($BuildCSharpGraph -or (!$PSBoundParameters.ContainsKey('BuildCSharpGraph') -and $hasNet11))
$need = if ($installNpu) {
    if ($EnableNpu) { 'enabled by request' } else { "enabled for setup ($npuEvidence)" }
} elseif ($SkipNpu -or $PSBoundParameters.ContainsKey('EnableNpu')) {
    'skipped by request'
} else { 'skipped: no working Intel NPU detected' }
Write-Host "Intel NPU path: $need"
$need = if ($installGraph) { 'enabled' } elseif ($SkipCSharpGraph -or $PSBoundParameters.ContainsKey('BuildCSharpGraph')) {
    'skipped by request'
} else { 'skipped: .NET 11 SDK not found; lightweight graph still works' }
Write-Host "Roslyn graph:  $need"
$missing = [Collections.Generic.List[string]]::new()
if (!$git) { $missing.Add('Git for Windows: https://gitforwindows.org/') }
if (!$python -and !(Test-Path -LiteralPath $runPython -PathType Leaf)) { $missing.Add('64-bit CPython 3.12, 3.13 or 3.14 with pip, venv and Tk; recommended 3.12: https://www.python.org/downloads/windows/') }
if (!$oneapi) { $missing.Add('Intel oneAPI 2026.2 DPC++/C++ and libraries, or -OneApiVars: https://www.intel.com/content/www/us/en/developer/tools/oneapi/oneapi-toolkit-download.html') }
if (!$EngineBinDirectory -and !$haveEngine -and !$cmake) {
    $missing.Add('Visual Studio Desktop development with C++, Windows SDK and C++ CMake tools or standalone CMake: https://visualstudio.microsoft.com/downloads/')
}
if ($BuildCSharpGraph -and !$hasNet11) {
    $missing.Add('.NET 11 SDK for optional Roslyn graph: https://dotnet.microsoft.com/download/dotnet/11.0')
}
foreach ($directory in @($ArtifactDirectory, $EngineBinDirectory, $CtagsDirectory, $WheelDirectory)) {
    if ($directory -and !(Test-Path -LiteralPath $directory -PathType Container)) { throw "Folder not found: $directory" }
}
$preview = $CheckOnly -or $PlanOnly
$noticeScript = Join-Path $PSScriptRoot 'Install-Release-Notice.ps1'
if (!$preview -and !$Offline -and (Test-Path -LiteralPath $noticeScript -PathType Leaf)) {
    try {
        . $noticeScript
        $notice = Get-SHReleaseNotice -CheckoutPath $repo -GitExecutable $git
        if ($notice.Message) { Write-Host $notice.Message }
        if ($notice.Status -eq 'newer' -and $notice.ReleaseUrl) {
            Write-Host "Review the release before updating your checkout: $($notice.ReleaseUrl)"
        }
    } catch { Write-Warning 'Could not check for a newer Silicon Handoff release. Using the reviewed pins in this checkout.' }
}

$marker = Join-Path $RuntimeRoot '.silicon-handoff-runtime'
$recognizedRuntime = [bool](Get-SHPlanItem $marker)
$haveRuntime = Test-Path -LiteralPath $RuntimeRoot
if ($haveRuntime) {
    $runtimeItem = Get-Item -LiteralPath $RuntimeRoot -Force
    if (!$runtimeItem.PSIsContainer -or ($runtimeItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The runtime folder is not a real local folder. Choose a new runtime root.'
    }
    if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {
        if (Get-ChildItem -LiteralPath $RuntimeRoot -Force | Select-Object -First 1) {
            throw 'The runtime folder is not empty and does not belong to Silicon Handoff. Choose an empty folder.'
        }
    } elseif ((Get-Item -LiteralPath $marker -Force).Attributes -band [IO.FileAttributes]::ReparsePoint -or
              (Get-Content -LiteralPath $marker -Raw).Trim() -cne 'silicon-handoff runtime v1') {
        throw 'Incompatible runtime marker. Choose a new folder.'
    }
}

$shortcutPath = $null
$shell = $null
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
if (!$NoShortcut) {
    $programs = [Environment]::GetFolderPath('Programs')
    if ($programs -and (Test-Path -LiteralPath $programs -PathType Container)) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            $shortcutPath = Join-Path $programs 'Silicon Handoff Control.lnk'
            if (Test-Path -LiteralPath $shortcutPath) {
                $existingShortcut = Get-Item -LiteralPath $shortcutPath -Force
                if ($existingShortcut.Attributes -band [IO.FileAttributes]::ReparsePoint -or
                    $existingShortcut.PSIsContainer -or $shell.CreateShortcut($shortcutPath).TargetPath -ine $pythonw) {
                    $tail = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData(
                        [Text.Encoding]::UTF8.GetBytes($RuntimeRoot.ToLowerInvariant()))).Substring(0,8).ToLowerInvariant()
                    $shortcutPath = Join-Path $programs ("Silicon Handoff Control ($tail).lnk")
                }
            }
        } catch { $shortcutPath = $null }
    }
    if (!$shortcutPath) { Write-Warning 'Start menu unavailable. You can still launch control.py directly.' }
}
$planInputs = @{ RuntimeRoot=$RuntimeRoot; Package=$package; Manifest=$manifest; RuntimeFiles=$runtimeFiles;
    OneApi=$oneapi; EnableNpu=$installNpu; BuildCSharpGraph=$installGraph; CtagsDirectory=$CtagsDirectory;
    NoShortcut=(!$shortcutPath); ShortcutPath=$shortcutPath; EngineBinDirectory=$EngineBinDirectory }
$plan = @(Get-SHInstallPlan @planInputs)
$rows = @{}
Write-Host 'Component plan (compared with the reviewed pins in this checkout):'
foreach ($row in $plan) {
    $rows[$row.Id] = $row
    $versions = if ($row.Installed -and $row.Target) { " ($($row.Installed) -> $($row.Target))" }
        elseif ($row.Target) { " ($($row.Target))" } else { '' }
    Write-Host "  $($row.Name) [$($row.State)]$versions $($row.Detail)"
}
if ($Offline -and $installNpu -and $rows['npu-python'].State -notin @('reuse','skip') -and !$WheelDirectory) {
    $missing.Add('Offline NPU setup requires -WheelDirectory with all pinned and transitive wheels. Use -SkipNpu to keep the NPU components as-is.')
}
if ($Offline) {
    if (!$EngineBinDirectory -and !$haveEngine -and !(Test-Path -LiteralPath (Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\.git'))) {
        $missing.Add('Offline engine setup requires -EngineBinDirectory or an existing staged upstream Git checkout in the chosen runtime root.')
    }
    $offlineArtifacts = @(
        @{ Item=$manifest.bonsai; Directory=(Join-Path $RuntimeRoot 'models') },
        @{ Item=$manifest.opencode; Directory=(Join-Path $RuntimeRoot 'downloads') }
    )
    if ($installNpu) {
        foreach ($artifact in $manifest.npu.artifacts) {
            $offlineArtifacts += @{ Item=$artifact; Directory=(Join-Path $RuntimeRoot $manifest.npu.modelDirectory) }
        }
    }
    foreach ($artifact in $offlineArtifacts) {
        $name = $artifact.Item.file
        if (!(Test-Path -LiteralPath (Join-Path $artifact.Directory $name) -PathType Leaf) -and
            (!$ArtifactDirectory -or !(Test-Path -LiteralPath (Join-Path $ArtifactDirectory $name) -PathType Leaf))) {
            $missing.Add("Offline file missing: $name. Supply the pinned file in -ArtifactDirectory.")
        }
    }
}
# Engine / immutable artifacts / private Python cannot be safely replaced in
# place. Keep the entire existing runtime and offer a fresh reviewed profile.
$immutable = @('bonsai','opencode','python','npu-model')
$blocked = @($plan | Where-Object { $_.State -eq 'blocked' -or
    ($_.State -eq 'replace' -and ($_.Id -in $immutable -or ($_.Id -eq 'engine' -and $_.Reason -ne 'repair'))) })
$nextRoot = Join-Path (Split-Path -Parent $RuntimeRoot) ((Split-Path -Leaf $RuntimeRoot) + '-next')
if ($blocked.Count) {
    Write-Warning 'This existing profile cannot safely be updated in place. Its files have not been changed.'
    Write-Host "Use a fresh local folder to install side by side, for example: .\scripts\Install.ps1 -RuntimeRoot '$nextRoot' -PlanOnly"
}
if ($missing.Count) { Write-Warning ('Missing prerequisites:' + [Environment]::NewLine + ($missing -join [Environment]::NewLine)) }
if ($preview) {
    Write-Host 'Plan only; no downloads, prompts, compilation, copies or service changes were made.'
    if (!$haveEngine -and !$EngineBinDirectory) { Write-Host 'The build checks cl, icx and Ninja after loading oneAPI in the same shell.' }
    if ($CheckOnly -and ($missing.Count -or $blocked.Count)) { throw 'Preflight did not pass. See the component plan above.' }
    return
}
if ($missing.Count) { throw 'Install the missing prerequisites and rerun.' }
if ($blocked.Count) { throw 'Choose a fresh runtime root (then rerun the plan before installing).' }

function Get-SHApprovalFileSignature {
    # Small files the installer can replace. Immutable artifacts and installed
    # versions are rechecked by the full component plan under the locks.
    $targets = @($manifestPath)
    foreach ($relative in $runtimeFiles) {
        $targets += (Join-Path $package $relative), (Join-Path $RuntimeRoot $relative)
    }
    $targets += (Join-Path $service 'OneApiEnv.cmd')
    if ($planInputs.ShortcutPath) { $targets += $planInputs.ShortcutPath }
    if ($planInputs.CtagsDirectory) {
        foreach ($kit in Get-ChildItem -LiteralPath $planInputs.CtagsDirectory -File |
            Where-Object { $_.Name -eq 'ctags.exe' -or $_.Extension -eq '.dll' } | Sort-Object Name) {
            $targets += $kit.FullName, (Join-Path $RuntimeRoot ('ReviewBridge\tools\ctags\' + $kit.Name))
        }
    }
    foreach ($path in $targets) {
        $item = Get-SHPlanItem $path
        $identity = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData(
            [Text.Encoding]::UTF8.GetBytes([IO.Path]::GetFullPath($path))))
        $digest = if ($item) { Get-SHPlanHash $item } else { '-' }
        "$($identity):$digest"
    }
}
$approvedFiles = @(Get-SHApprovalFileSignature) -join ','
$approvedPlan = $plan | ConvertTo-Json -Depth 4 -Compress
$declined = @{}
foreach ($row in $plan | Where-Object State -EQ 'replace') {
    if (!(Confirm-SHInstallComponent -Component $row -NonInteractive:$NonInteractive)) {
        $declined[$row.Id] = $true
        Write-Host "  Retaining $($row.Name): replacement not approved."
    }
}
$required = @('engine','bonsai','opencode','python','bridge','oneapi')
if ($required | Where-Object { $declined.ContainsKey($_) }) {
    throw 'A required component replacement was declined. Nothing was changed; use a separate runtime root to keep both profiles.'
}
if ($declined.ContainsKey('npu-model') -or $declined.ContainsKey('npu-python')) { $installNpu = $false }
if ($declined.ContainsKey('roslyn')) { $installGraph = $false }
if ($declined.ContainsKey('ctags')) { $CtagsDirectory = $null }
if ($declined.ContainsKey('shortcut')) { $shortcutPath = $null }

function Assert-SHPortsQuiet {
    foreach ($port in 18380..18384) {
        $client = [Net.Sockets.TcpClient]::new()
        try {
            $client.Connect('127.0.0.1', $port)
            throw "Port $port is in use. Close Silicon Handoff services normally, then retry. No process was stopped."
        } catch [Net.Sockets.SocketException] {
            if ($_.Exception.SocketErrorCode -ne [Net.Sockets.SocketError]::ConnectionRefused) { throw }
        } finally { $client.Dispose() }
    }
}
function Assert-SHMutationAnchors {
    foreach ($folder in @(
        '.empty-git-template', 'ReviewBridge\jobs-v2\fixture', 'ReviewBridge\jobs-v2\fixture\.git',
        'Arc-Engine-Bonsai', 'Arc-Engine-Bonsai\.git', 'Arc-Engine-Bonsai\build-sycl2026',
        'Arc-Engine-Bonsai\build-sycl2026\bin', 'OpenCode', 'downloads', 'models'
    )) {
        [void](Get-SHPlanItem (Join-Path $RuntimeRoot $folder) -Directory)
    }
    foreach ($file in @('.install.lock', '.silicon-handoff-runtime', 'ReviewBridge\jobs-v2\active.lock',
        'ReviewBridge\jobs-v2\fixture\calculator.py', 'ReviewBridge\jobs-v2\service-manager\silicon-handoff.ico')) {
        [void](Get-SHPlanItem (Join-Path $RuntimeRoot $file))
    }
}
Assert-SHPortsQuiet
Assert-SHMutationAnchors
if (!$haveRuntime) { [void](New-Item -ItemType Directory -Path $RuntimeRoot -Force) }
$lock = $null
$jobLock = $null
try {
    try {
        $lock = [IO.File]::Open((Join-Path $RuntimeRoot '.install.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch [IO.IOException] {
        throw 'Could not lock the runtime for installation. Close any other installer and retry. No update was applied.'
    }
    [void](New-Item -ItemType Directory -Path $jobs -Force)
    $jobLockPath = Join-Path $jobs 'active.lock'
    [void](Get-SHPlanItem $jobLockPath)
    try {
        $jobLock = [IO.File]::Open($jobLockPath, 'OpenOrCreate', 'ReadWrite', 'ReadWrite')
        # The bridge takes this same first-byte region for CPU-only and NPU
        # jobs as well as inference. Closing the stream releases the region.
        $jobLock.Lock(0,1)
    } catch [IO.IOException] {
        throw 'Could not lock the local job queue. Let any running bridge job finish, then retry. No update was applied.'
    }
    Assert-SHPortsQuiet
    Assert-SHMutationAnchors
    $drift = (@(Get-SHApprovalFileSignature) -join ',') -cne $approvedFiles
    if ($recognizedRuntime) {
        $currentPlan = @(Get-SHInstallPlan @planInputs) | ConvertTo-Json -Depth 4 -Compress
        $drift = $drift -or $currentPlan -cne $approvedPlan
    } else {
        # The new root now contains our lock files. Anything else appearing
        # since plan time means we no longer have approval for this target.
        $drift = $drift -or [bool](Get-ChildItem -LiteralPath $RuntimeRoot -Force |
            Where-Object Name -NotIn @('.install.lock','ReviewBridge') | Select-Object -First 1)
        $drift = $drift -or [bool](Get-ChildItem -LiteralPath (Split-Path -Parent $jobs) -Force |
            Where-Object Name -NE 'jobs-v2' | Select-Object -First 1)
        $drift = $drift -or [bool](Get-ChildItem -LiteralPath $jobs -Force |
            Where-Object Name -NE 'active.lock' | Select-Object -First 1)
    }
    if ($drift) { throw 'Runtime or checkout changed after preflight. Rerun the installer to review and approve the current plan. No update was applied.' }
    if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {
        'silicon-handoff runtime v1' | Set-Content -LiteralPath $marker -Encoding ASCII -NoNewline
    }
    if (!(Test-Path -LiteralPath $runPython -PathType Leaf)) { Invoke-SHNative $python @('-I', '-B', '-m', 'venv', $venv) 'Private Python environment' }
    if (!(Test-SHCompatiblePython $runPython)) {
        throw 'The private runtime interpreter is not supported (x64 CPython 3.12–3.14 required). No packaged components were copied.'
    }
    Invoke-SHNative $runPython @('-I', '-B', '-c', 'import tkinter; print("Python runtime and Tk ready")') 'Python Tk check'

    $fixture = Join-Path $jobs 'fixture'
    $fixtureFile = Join-Path $fixture 'calculator.py'
    $publicFixture = Join-Path $package 'ReviewBridge\jobs-v2\fixture\calculator.py'
    [void](New-Item -Path $fixture -ItemType Directory -Force)
    if (!(Test-Path -LiteralPath (Join-Path $fixture '.git'))) {
        if (Get-ChildItem -LiteralPath $fixture -Force | Select-Object -First 1) { throw 'The local demo fixture is not empty. Use a fresh runtime root.' }
        $fixtureSource = Get-Item -LiteralPath $publicFixture -ErrorAction Stop
        if ($fixtureSource.PSIsContainer -or $fixtureSource.LinkType -in @('SymbolicLink','Junction')) {
            throw 'Invalid synthetic fixture source.'
        }
        $template = Join-Path $RuntimeRoot '.empty-git-template'
        [void](New-Item -Path $template -ItemType Directory -Force)
        if (Get-ChildItem -LiteralPath $template -Force | Select-Object -First 1) { throw 'The private Git template directory is not empty.' }
        Invoke-SHGit $git @('-C', $fixture, 'init', "--template=$template") 'Synthetic demo repository'
    }
    $head = & $git -C $fixture rev-parse --verify --quiet HEAD 2>$null
    if ($LASTEXITCODE -ne 0) {
        @('def divide(a, b):', '    return a / b') | Set-Content -LiteralPath $fixtureFile -Encoding ascii
        Invoke-SHGit $git @('-C', $fixture, 'add', '--', 'calculator.py') 'Stage synthetic calculator'
        Invoke-SHGit $git @('-C', $fixture, '-c', 'user.name=Silicon Handoff Fixture',
            '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false',
            'commit', '--quiet', '-m', 'Synthetic unguarded division baseline') 'Commit synthetic baseline'
        Copy-Item -LiteralPath $publicFixture -Destination $fixtureFile -Force
    }

    $engineInputs = @{Manifest=$manifest; RuntimeRoot=$RuntimeRoot; Git=$git; CMake=$cmake; OneApi=$oneapi; EngineBinDirectory=$EngineBinDirectory; Offline=$Offline}
    Invoke-SHOfflineProbe { Install-SHEngine @engineInputs }
    $artifactInputs = @{ArtifactDirectory=$ArtifactDirectory; Offline=$Offline}
    $null = Receive-SHArtifact -Item $manifest.bonsai -Directory (Join-Path $RuntimeRoot 'models') @artifactInputs
    $archive = Receive-SHArtifact -Item $manifest.opencode -Directory (Join-Path $RuntimeRoot 'downloads') @artifactInputs
    $openDir = Join-Path $RuntimeRoot ("OpenCode\v{0}" -f $manifest.opencode.version)
    Install-SHOpenCode -Archive $archive -Directory $openDir

    if ($installNpu) {
        $modelDir = Join-Path $RuntimeRoot $manifest.npu.modelDirectory
        foreach ($item in $manifest.npu.artifacts) { $null = Receive-SHArtifact -Item $item -Directory $modelDir @artifactInputs }
        $pipArgs = @('-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check',
            'install', '--no-input', '--only-binary=:all:')
        if ($WheelDirectory) { $pipArgs += @('--no-index', '--find-links', (Get-Item -LiteralPath $WheelDirectory).FullName) }
        else { $pipArgs += @('--index-url', 'https://pypi.org/simple') }
        if ($rows['npu-python'].State -ne 'reuse') {
            Invoke-SHNative $runPython ($pipArgs + $manifest.npu.pythonPackages) 'Pinned NPU Python dependencies'
            Invoke-SHNative $runPython @('-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'check') 'Verify NPU dependencies'
        }
    }
    # Only refresh runnable bridge files after the existing engine, artifacts, and requested dependencies validate.
    foreach ($relative in $runtimeFiles) {
        $source = Get-Item -LiteralPath (Join-Path $package $relative) -ErrorAction Stop
        if ($source.PSIsContainer -or $source.LinkType -in @('SymbolicLink','Junction')) { throw "Invalid package file: $relative" }
        $dest = Join-Path $RuntimeRoot $relative
        if ((Test-Path -LiteralPath $dest -PathType Leaf) -and
            (Get-FileHash -LiteralPath $source.FullName).Hash -ceq (Get-FileHash -LiteralPath $dest).Hash) { continue }
        [void](New-Item -Path (Split-Path $dest -Parent) -ItemType Directory -Force)
        Copy-Item -LiteralPath $source.FullName -Destination $dest -Force
    }
    if ($rows['oneapi'].State -ne 'reuse') {
        @('@echo off', ('call "' + $oneapi + '" intel64 >nul'), 'if errorlevel 1 exit /b 1', 'set') |
            Set-Content -LiteralPath (Join-Path $service 'OneApiEnv.cmd') -Encoding ASCII
    }
    if ($installGraph -and $rows["roslyn"].State -ne "reuse") {
        Invoke-SHOfflineProbe {
            Invoke-SHNative $dotnet @('build', (Join-Path $jobs 'SourceGraph.csproj'), '-c', 'Release',
                '--configfile', (Join-Path $jobs 'NuGet.Config'), '-p:NuGetAudit=false') 'Optional Roslyn graph build'
        }
    }
    if ($CtagsDirectory -and $rows["ctags"].State -ne "reuse") {
        if (!(Test-Path -LiteralPath (Join-Path $CtagsDirectory 'ctags.exe') -PathType Leaf)) { throw '-CtagsDirectory must contain ctags.exe.' }
        $destination = Join-Path $RuntimeRoot 'ReviewBridge\tools\ctags'
        [void](New-Item -Path $destination -ItemType Directory -Force)
        Get-ChildItem -LiteralPath $CtagsDirectory -File | Where-Object { $_.Name -eq 'ctags.exe' -or $_.Extension -eq '.dll' } |
            ForEach-Object {
                if ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing a linked ctags binary.' }
                Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $destination $_.Name) -Force
            }
    }
    if ($shortcutPath -and $rows['shortcut'].State -ne 'reuse') {
        $link = $shell.CreateShortcut($shortcutPath)
        $link.TargetPath = $pythonw
        $link.Arguments = '-I -B "' + (Join-Path $service 'control.py') + '" ui'
        $link.WorkingDirectory = $RuntimeRoot
        $link.Description = 'Start, stop and inspect private local AI services'
        $shortcutIcon = Join-Path $service 'silicon-handoff.ico'
        $iconBuilder = Join-Path $PSScriptRoot 'Build-ShortcutIcon.ps1'
        $null = Invoke-SHNative (Join-Path $PSHOME 'pwsh.exe') @(
            '-NoLogo', '-NoProfile', '-STA', '-File', $iconBuilder, '-OutputPath', $shortcutIcon
        ) 'Generate the local shortcut icon'
        $link.IconLocation = "$shortcutIcon,0"
        $link.Save()
        Write-Host "Start Menu shortcut: $(Split-Path -Leaf $shortcutPath)"
    }
    Write-Host 'Installation files ready. No services or models were started.'
    Write-Host "Run: .\scripts\Test-Install.ps1 -RuntimeRoot '$RuntimeRoot'"
    if ($installNpu) { Write-Host 'Validate the optional NPU separately with Test-Install.ps1 -Npu before relying on that device.' }
} finally {
    try { if ($jobLock) { $jobLock.Dispose() } }
    finally { if ($lock) { $lock.Dispose() } }
}
