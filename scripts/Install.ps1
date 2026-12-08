#requires -Version 7.2
[CmdletBinding()]
param(
    [string]$RuntimeRoot = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SiliconHandoff\runtime'),
    [string]$OneApiVars, [string]$PythonExe, [string]$ArtifactDirectory, [string]$EngineBinDirectory,
    [switch]$EnableNpu, [string]$WheelDirectory, [switch]$BuildCSharpGraph, [string]$CtagsDirectory,
    [switch]$Offline, [switch]$NoShortcut, [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Install-Dependencies.ps1')
Assert-SHWindows
$repo = Split-Path $PSScriptRoot -Parent
$package = Join-Path $repo 'package'
$manifest = Get-Content -LiteralPath (Join-Path $repo 'dependencies.json') -Raw | ConvertFrom-Json
$RuntimeRoot = [IO.Path]::GetFullPath($RuntimeRoot).TrimEnd('\')
if (!$RuntimeRoot -or $RuntimeRoot -eq [IO.Path]::GetPathRoot($RuntimeRoot).TrimEnd('\') -or
    $RuntimeRoot.StartsWith('\\') -or $RuntimeRoot -match '\\OneDrive(?: - [^\\]+)?(?:\\|$)' -or
    ($RuntimeRoot + '\').StartsWith(($repo.TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase) -or
    ($repo.TrimEnd('\') + '\').StartsWith(($RuntimeRoot + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use a separate local runtime folder outside the checkout and OneDrive. Do not use a drive root or network share.'
}
Assert-SHCmdPath $RuntimeRoot
$git = Get-SHExecutable 'git.exe' -Known @((Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))
$cmake = Find-SHCMake
$oneapi = Find-SHOneApi $OneApiVars
$python = Find-SHPython $PythonExe
$dotnet = Get-SHExecutable 'dotnet.exe' -Known @((Join-Path $env:ProgramFiles 'dotnet\dotnet.exe'))
if ($oneapi) { Assert-SHCmdPath $oneapi }
$provenance = Join-Path $RuntimeRoot 'engine-provenance.txt'
$haveEngine = (Test-Path -LiteralPath $provenance -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $RuntimeRoot 'Arc-Engine-Bonsai\build-sycl2026\bin\llama-server.exe') -PathType Leaf)
Write-Host "Silicon Handoff runtime: $RuntimeRoot"
Write-Host "Git:       $git"
Write-Host "CMake:     $cmake"
Write-Host "oneAPI:    $oneapi"
Write-Host "Python:    $python"
Write-Host "dotnet:    $dotnet (optional)"
Show-SHHardware
$missing = [Collections.Generic.List[string]]::new()
if (!$git) { $missing.Add('Git for Windows: https://gitforwindows.org/') }
if (!$python) { $missing.Add('64-bit Python 3.12+ with pip, venv and Tk; recommended 3.12: https://www.python.org/downloads/windows/') }
if (!$oneapi) { $missing.Add('Intel oneAPI 2026.2 DPC++/C++ and libraries, or -OneApiVars: https://www.intel.com/content/www/us/en/developer/tools/oneapi/oneapi-toolkit-download.html') }
if (!$EngineBinDirectory -and !$haveEngine -and !$cmake) {
    $missing.Add('Visual Studio Desktop development with C++, Windows SDK and C++ CMake tools or standalone CMake: https://visualstudio.microsoft.com/downloads/')
}
if ($BuildCSharpGraph -and (!$dotnet -or !((& $dotnet --list-sdks) -match '^11\.0\.'))) {
    $missing.Add('.NET 11 SDK for optional Roslyn graph: https://dotnet.microsoft.com/download/dotnet/11.0')
}
if ($missing.Count) { throw ('Install these prerequisites and rerun:' + [Environment]::NewLine + ($missing -join [Environment]::NewLine)) }
if ($Offline -and $EnableNpu -and !$WheelDirectory) { throw 'Offline NPU setup requires -WheelDirectory with all wheel files, including transitive dependencies.' }
foreach ($directory in @($ArtifactDirectory, $EngineBinDirectory, $CtagsDirectory, $WheelDirectory)) {
    if ($directory -and !(Test-Path -LiteralPath $directory -PathType Container)) { throw "Folder not found: $directory" }
}
if ($CheckOnly) {
    Write-Host 'Prerequisite paths confirmed. No downloads, compilation, or service changes were made.'
    if (!$haveEngine -and !$EngineBinDirectory) { Write-Host 'The build checks cl, icx and Ninja after loading oneAPI in the same shell.' }
    return
}
if (Test-Path -LiteralPath $RuntimeRoot) {
    if ((Get-Item -LiteralPath $RuntimeRoot).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'The runtime folder is a link. Use a real local folder.'
    }
} else { [void](New-Item -ItemType Directory -Path $RuntimeRoot -Force) }
$marker = Join-Path $RuntimeRoot '.silicon-handoff-runtime'
if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {
    if (Get-ChildItem -LiteralPath $RuntimeRoot -Force | Select-Object -First 1) {
        throw 'The runtime folder is not empty and does not belong to Silicon Handoff. Choose an empty folder.'
    }
    'silicon-handoff runtime v1' | Set-Content -LiteralPath $marker -Encoding ASCII -NoNewline
} elseif ((Get-Content -LiteralPath $marker -Raw).Trim() -cne 'silicon-handoff runtime v1') {
    throw 'Incompatible runtime marker. Choose a new folder.'
}
foreach ($port in 18380..18384) {
    $client = [Net.Sockets.TcpClient]::new()
    try {
        $client.Connect('127.0.0.1', $port)
        throw "Port $port is in use. Close Silicon Handoff services normally, then retry. No process was stopped."
    } catch [Net.Sockets.SocketException] {
        if ($_.Exception.SocketErrorCode -ne [Net.Sockets.SocketError]::ConnectionRefused) { throw }
    } finally { $client.Dispose() }
}
$lock = [IO.File]::Open((Join-Path $RuntimeRoot '.install.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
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
    if (!(Test-Path -LiteralPath $runPython -PathType Leaf)) { Invoke-SHNative $python @('-I', '-B', '-m', 'venv', $venv) 'Private Python environment' }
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
    Install-SHEngine @engineInputs
    $artifactInputs = @{ArtifactDirectory=$ArtifactDirectory; Offline=$Offline}
    $null = Receive-SHArtifact -Item $manifest.bonsai -Directory (Join-Path $RuntimeRoot 'models') @artifactInputs
    $archive = Receive-SHArtifact -Item $manifest.opencode -Directory (Join-Path $RuntimeRoot 'downloads') @artifactInputs
    $openDir = Join-Path $RuntimeRoot ("OpenCode\v{0}" -f $manifest.opencode.version)
    Install-SHOpenCode -Archive $archive -Directory $openDir

    if ($EnableNpu) {
        $modelDir = Join-Path $RuntimeRoot $manifest.npu.modelDirectory
        foreach ($item in $manifest.npu.artifacts) { $null = Receive-SHArtifact -Item $item -Directory $modelDir @artifactInputs }
        $pipArgs = @('-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check',
            'install', '--no-input', '--only-binary=:all:')
        if ($WheelDirectory) { $pipArgs += @('--no-index', '--find-links', (Get-Item -LiteralPath $WheelDirectory).FullName) }
        else { $pipArgs += @('--index-url', 'https://pypi.org/simple') }
        Invoke-SHNative $runPython ($pipArgs + $manifest.npu.pythonPackages) 'Optional NPU Python dependencies'
        Invoke-SHNative $runPython @('-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'check') 'Verify NPU dependencies'
    }
    # Only refresh runnable bridge files after the existing engine, artifacts, and requested dependencies validate.
    foreach ($relative in $runtimeFiles) {
        $source = Get-Item -LiteralPath (Join-Path $package $relative) -ErrorAction Stop
        if ($source.PSIsContainer -or $source.LinkType -in @('SymbolicLink','Junction')) { throw "Invalid package file: $relative" }
        $dest = Join-Path $RuntimeRoot $relative
        [void](New-Item -Path (Split-Path $dest -Parent) -ItemType Directory -Force)
        Copy-Item -LiteralPath $source.FullName -Destination $dest -Force
    }
    @('@echo off', ('call "' + $oneapi + '" intel64 >nul'), 'if errorlevel 1 exit /b 1', 'set') |
        Set-Content -LiteralPath (Join-Path $service 'OneApiEnv.cmd') -Encoding ASCII
    if ($BuildCSharpGraph) {
        Invoke-SHNative $dotnet @('build', (Join-Path $jobs 'SourceGraph.csproj'), '-c', 'Release',
            '--configfile', (Join-Path $jobs 'NuGet.Config')) 'Optional Roslyn graph build'
    }
    if ($CtagsDirectory) {
        if (!(Test-Path -LiteralPath (Join-Path $CtagsDirectory 'ctags.exe') -PathType Leaf)) { throw '-CtagsDirectory must contain ctags.exe.' }
        $destination = Join-Path $RuntimeRoot 'ReviewBridge\tools\ctags'
        [void](New-Item -Path $destination -ItemType Directory -Force)
        Get-ChildItem -LiteralPath $CtagsDirectory -File | Where-Object { $_.Name -eq 'ctags.exe' -or $_.Extension -eq '.dll' } |
            ForEach-Object {
                if ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing a linked ctags binary.' }
                Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $destination $_.Name) -Force
            }
    }
    if (!$NoShortcut) {
        $programs = [Environment]::GetFolderPath('Programs')
        if (!$programs -or !(Test-Path -LiteralPath $programs -PathType Container)) {
            Write-Warning 'Start menu not found. You can still launch control.py directly.'
        } else {
            $pythonw = Join-Path $venv 'Scripts\pythonw.exe'
            $shell = New-Object -ComObject WScript.Shell
            $link = $shell.CreateShortcut((Join-Path $programs 'Silicon Handoff Control.lnk'))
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
        }
    }
    Write-Host 'Installation files ready. No services or models were started.'
    Write-Host "Run: .\scripts\Test-Install.ps1 -RuntimeRoot '$RuntimeRoot'"
    if ($EnableNpu) { Write-Host 'Validate the optional NPU separately with Test-Install.ps1 -Npu before relying on that device.' }
} finally { $lock.Dispose() }
