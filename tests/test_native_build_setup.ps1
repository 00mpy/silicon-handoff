#requires -Version 7.2
[CmdletBinding()]
param([string]$PythonExe)

# Runs only against disposable local roots. Executable fixtures have no entry point.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$scripts = Join-Path $repo 'scripts'
. (Join-Path $scripts 'Install-Dependencies.ps1')
. (Join-Path $scripts 'Install-Plan.ps1')
. (Join-Path $scripts 'Install-NativeTools.ps1')
. (Join-Path $scripts 'Install-MicrosoftBuildTools.ps1')
. (Join-Path $scripts 'Install-HostPrerequisites.ps1')
. (Join-Path $scripts 'Install-Components.ps1')

function Require($Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}

function WriteFixture([string]$Root, [string]$Relative, [string]$Value) {
    $path = Join-Path $Root $Relative
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $path))
    [IO.File]::WriteAllText($path, $Value)
}

function Snapshot([string]$Root) {
    if (!(Test-Path -LiteralPath $Root)) { return '<missing>' }
    @(Get-ChildItem -LiteralPath $Root -Force -Recurse | Sort-Object FullName | ForEach-Object {
        $relative = [IO.Path]::GetRelativePath($Root, $_.FullName)
        if ($_.PSIsContainer) { "$relative directory" }
        else { "$relative $((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)" }
    }) -join [Environment]::NewLine
}

function InvokePlan([string]$Root, [hashtable]$Options = @{}) {
    $argsForInstall = @{RuntimeRoot=$Root; PlanOnly=$true; Offline=$true; NonInteractive=$true}
    if (!$Options.ContainsKey('Components')) {
        $argsForInstall += @{SkipNpu=$true; SkipCSharpGraph=$true; NoShortcut=$true}
    }
    if ($PythonExe) { $argsForInstall.PythonExe=$PythonExe }
    foreach ($key in $Options.Keys) { $argsForInstall[$key] = $Options[$key] }
    (& (Join-Path $scripts 'Install.ps1') @argsForInstall *>&1 | ForEach-Object { [string]$_ }) -join [Environment]::NewLine
}

function RequireSkippedNativeTools([string]$Plan, [string]$Case) {
    $nativeRows = @($Plan -split '\r?\n' | Where-Object {
        $_ -match '^\s+.*(?:CMake|Ninja|Microsoft.*Build Tools|Windows SDK).*\['
    })
    Require (!($nativeRows | Where-Object { $_ -notmatch '\[skip\]' })) "Native kit is not skipped for $Case."
}

function New-ZipFixture([string]$File, [string]$Executable, [int]$ExtraEntries = 0) {
    $zip = [IO.Compression.ZipFile]::Open($File, [IO.Compression.ZipArchiveMode]::Create)
    try {
        # A static AMD64 PE header is sufficient for architecture inventory,
        # but this fixture contains no code and must never be run.
        $bytes = [byte[]]::new(128)
        $bytes[0] = 0x4d; $bytes[1] = 0x5a; $bytes[0x3c] = 0x40
        $bytes[0x40] = 0x50; $bytes[0x41] = 0x45
        $bytes[0x44] = 0x64; $bytes[0x45] = 0x86
        $stream = $zip.CreateEntry($Executable).Open()
        try { $stream.Write($bytes) } finally { $stream.Dispose() }
        for ($i = 0; $i -lt $ExtraEntries; $i++) {
            [void]$zip.CreateEntry("docs/example-$i.txt")
        }
    } finally { $zip.Dispose() }
}

function Set-FixtureZipPin($Component, [string]$File) {
    $Component.sha256 = (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash.ToLowerInvariant()
}

$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$scratch = Join-Path $temp ('silicon-native-test-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($scratch)
$originalPath = $env:PATH
try {
    $realManifest = Get-Content -LiteralPath (Join-Path $repo 'dependencies.json') -Raw | ConvertFrom-Json
    $kitManifest = [pscustomobject]@{nativeTools=[pscustomobject]@{
        cmake=[pscustomobject]@{version='9.9.1';file='cmake-fixture.zip';
            executable='cmake-fixture/bin/cmake.exe';sha256='';url='https://github.com/Kitware/CMake/releases/download/v9.9.1/cmake-fixture.zip'}
        ninja=[pscustomobject]@{version='9.9.2';file='ninja-fixture.zip';
            executable='ninja.exe';sha256='';url='https://github.com/ninja-build/ninja/releases/download/v9.9.2/ninja-fixture.zip'}
    }}
    $artifact = Join-Path $scratch 'archives'
    [void][IO.Directory]::CreateDirectory($artifact)
    foreach ($id in ('cmake','ninja')) {
        $kit = $kitManifest.nativeTools.$id
        $zip = Join-Path $artifact $kit.file
        New-ZipFixture $zip $kit.executable
        Set-FixtureZipPin $kit $zip
    }

    $fresh = Join-Path $scratch 'source-preview'
    $pathFake = Join-Path $scratch 'untrusted-path'
    WriteFixture $pathFake 'cmake.exe' 'unusable fake on PATH'
    WriteFixture $pathFake 'ninja.exe' 'unusable fake on PATH'
    $env:PATH = "$pathFake;$originalPath"
    $plan = InvokePlan $fresh
    Require ($plan -match '(?im)^\s+.*CMake[^\r\n]*\[' -and
             $plan -match '(?im)^\s+.*Ninja[^\r\n]*\[' -and
             $plan -match '(?im)^\s+.*(?:Microsoft.*Build Tools|Windows SDK)[^\r\n]*\[') 'Native prerequisites were not inventoried for a source build.'
    Require (!$plan.Contains($pathFake)) 'Source preflight selected a fake CMake or Ninja from PATH.'
    Require ((Snapshot $fresh) -eq '<missing>') 'Source preflight created a runtime or tool directory.'

    $corePreview = Join-Path $scratch 'core-preview'
    $core = InvokePlan $corePreview @{Components='Core'}
    Require ($core.Contains('Selected components: core') -and $core.Contains('Intel NPU embedding model [skip]') -and
        $core.Contains('Roslyn code graph [skip]') -and $core.Contains('Start menu shortcut [skip]') -and
        $core.Contains('Knowledge-assisted review default [new]')) 'Core-only did not skip unselected components.'
    Require ($core -match 'Knowledge-assisted review default[^\r\n]*on -> off') 'Core-only did not visibly opt out of knowledge reviews.'
    Require ((Snapshot $corePreview) -eq '<missing>') 'Selecting Core created files during preview.'
    $chosenPreview = Join-Path $scratch 'explicit-preview'
    $chosen = InvokePlan $chosenPreview @{Components='nPu, knowledge'}
    Require ($chosen.Contains('Selected components: core, npu, knowledge') -and
        $chosen.Contains('Intel NPU embedding model [new]') -and
        $chosen.Contains('Roslyn code graph [skip]')) 'Explicit NPU/knowledge selection enabled unrelated components.'
    Require ((Snapshot $chosenPreview) -eq '<missing>') 'Explicit component preview created files.'

    $defaults = @(Resolve-SHComponentSelection -Components 'full')
    $capableDefaults = @(Resolve-SHComponentSelection -Components 'Full' -DotNetAvailable -CtagsAvailable)
    Require (($defaults -join ',') -ceq 'core,npu,knowledge,shortcut') 'Full defaults unexpectedly require .NET/Ctags.'
    Require (($capableDefaults -join ',') -ceq 'core,npu,knowledge,roslyn,ctags,shortcut') 'Full defaults omitted a supported optional component.'
    Require ((@(Resolve-SHComponentSelection -Components ' npu, NPU ') -join ',') -ceq 'core,npu') 'Selection did not add mandatory Core or remove duplicates.'
    foreach ($invalid in ('core,unknown','full,npu','core,ctags','')) {
        $denied = $false
        try { $null = Resolve-SHComponentSelection -Components $invalid }
        catch { $denied = $_.Exception.Message -match 'Choose full|requires -CtagsDirectory' }
        Require $denied 'An invalid component list escaped selection validation.'
    }
    $badPreview = Join-Path $scratch 'invalid-preview'
    $denied = $false
    try { $null = InvokePlan $badPreview @{Components='full,npu'} }
    catch { $denied = $_.Exception.Message -match 'Choose full' }
    Require ($denied -and (Snapshot $badPreview) -eq '<missing>') 'Invalid CLI component selection reached runtime writes.'

    $prebuilt = Join-Path $scratch 'pretend-prebuilt-kit'
    foreach ($name in ('llama-server.exe', 'ggml-sycl.dll', 'llama-server-impl.dll')) {
        WriteFixture $prebuilt $name 'inert synthetic engine fixture'
    }
    $prebuiltState = Snapshot $prebuilt
    $target = Join-Path $scratch 'prebuilt-preview'
    $plan = InvokePlan $target @{EngineBinDirectory=$prebuilt}
    RequireSkippedNativeTools $plan 'trusted prebuilt'
    Require ((Snapshot $target) -eq '<missing>' -and (Snapshot $prebuilt) -ceq $prebuiltState) 'Prebuilt planning made file changes.'

    $existing = Join-Path $scratch 'recorded-engine'
    WriteFixture $existing '.silicon-handoff-runtime' 'silicon-handoff runtime v1'
    WriteFixture $existing 'engine-provenance.txt' ("Built from upstream commit " + $realManifest.engine.commit)
    foreach ($name in ('llama-server.exe', 'ggml-sycl.dll', 'llama-server-impl.dll')) {
        WriteFixture $existing "Arc-Engine-Bonsai/build-sycl2026/bin/$name" 'inert recorded engine fixture'
    }
    $before = Snapshot $existing
    $plan = InvokePlan $existing
    Require ($plan.Contains('Native SYCL engine [reuse]')) 'A matching engine was not reused.'
    RequireSkippedNativeTools $plan 'recorded engine'
    Require ((Snapshot $existing) -ceq $before) 'Existing runtime was changed by preflight.'

    # A bare host is simulated by a fixture inventory. A mocked publisher/trust
    # entry point asserts that plan, offline and unattended modes cannot launch it.
    $script:fixtureInventory = [pscustomobject]@{Found=$false; Verified=$false; Instances=@(); InstallerPath=$null}
    $script:fixtureSdk = @()
    function Get-NativeVsInventory { $script:fixtureInventory }
    function Get-NativeWindowsSdkRoots { $script:fixtureSdk }
    $script:publisherCalls = 0

    # Exercise the real signature gate using an inert, unsigned file.
    $launcher = Join-Path $scratch 'unsigned-publisher'
    WriteFixture $launcher 'vs_installer.exe' 'an inert unsigned fixture, not a real installer'
    function Start-Process { $script:publisherCalls++; throw 'Unexpected Microsoft installer launch.' }
    function Read-Host { throw 'An unsigned installer must not ask for consent.' }
    $unsigned = Install-NativeMicrosoftBuildToolsInteractive -Detection ([pscustomobject]@{
        InstallAction='OpenInstaller'; InstallerPath=$launcher; Guidance='Synthetic unsigned installer test'
    }) -DetectionParameters @{}
    Require ($unsigned.Status -eq 'Failed' -and $unsigned.Message -match 'Microsoft-signed' -and
             $script:publisherCalls -eq 0) 'An unsigned Microsoft setup candidate reached execution.'

    # A partial newer SDK does not outrank a complete older one, and selecting a
    # particular Visual Studio must not silently select another instance.
    $goodVs = Join-Path $scratch 'complete-vs'
    $x86Vs = Join-Path $scratch 'x86-only-vs'
    foreach ($vs in ($goodVs,$x86Vs)) {
        WriteFixture $vs 'VC/Auxiliary/Build/vcvarsall.bat' '@exit /b 93'
        WriteFixture $vs 'VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt' '14.52.0'
    }
    foreach ($file in ('bin/Hostx64/x64/cl.exe','bin/Hostx64/x64/link.exe','bin/Hostx64/x64/lib.exe',
        'include/vector','lib/x64/msvcrt.lib')) {
        WriteFixture $goodVs "VC/Tools/MSVC/14.52.0/$file" 'inert x64 tools fixture'
    }
    WriteFixture $x86Vs 'VC/Tools/MSVC/14.52.0/bin/Hostx86/x86/cl.exe' 'inert x86-only tools fixture'
    $sdk = Join-Path $scratch 'sdk-fixture'
    $version = '10.0.26100.0'
    foreach ($file in ("Include/$version/um/Windows.h", "Include/$version/shared/sdkddkver.h", "Include/$version/ucrt/stdio.h",
        "Lib/$version/um/x64/kernel32.lib", "Lib/$version/ucrt/x64/ucrt.lib", "bin/$version/x64/rc.exe", "bin/$version/x64/mt.exe")) {
        WriteFixture $sdk $file 'inert SDK fixture'
    }
    WriteFixture $sdk 'Include/10.0.28000.0/um/Windows.h' 'incomplete higher SDK'
    $script:fixtureSdk = @($sdk)
    $script:fixtureInventory = [pscustomobject]@{Found=$true; Verified=$true; InstallerPath=$null; Instances=@(
        [pscustomobject]@{installationPath=$goodVs; installationVersion='18.1.0'; displayName='Synthetic Build Tools';
            productId='Microsoft.VisualStudio.Product.BuildTools';isComplete=$true;isPrerelease=$false;isRebootRequired=$false},
        [pscustomobject]@{installationPath=$x86Vs; installationVersion='18.9.0'; displayName='Synthetic x86-only';
            productId='Microsoft.VisualStudio.Product.Community';isComplete=$true;isPrerelease=$false;isRebootRequired=$false}
    )}
    $detected = Get-MicrosoftBuildToolsStatus
    Require ($detected.Ready -and $detected.VisualStudioPath -eq $goodVs -and
        [string]$detected.WindowsSdkVersion -eq $version) 'Default selection did not choose complete x64 tools and SDK.'
    $detected = Get-MicrosoftBuildToolsStatus -VisualStudioPath $x86Vs
    Require (!$detected.Ready -and $detected.VisualStudioPath -eq $x86Vs) 'An explicit x86-only instance silently became usable.'
    $detected = Get-MicrosoftBuildToolsStatus -WindowsSdkVersion '10.0.28000.0'
    Require (!$detected.Ready -and ($detected.Missing -join ' ') -match '10\.0\.28000\.0') 'An incomplete explicit SDK silently fell back.'

    $script:fixtureInventory = [pscustomobject]@{Found=$false; Verified=$false; Instances=@(); InstallerPath=$null}
    $script:fixtureSdk = @()
    function Install-NativeMicrosoftBuildToolsInteractive { $script:publisherCalls++; throw 'Unexpected Microsoft installer call.' }
    $guarded = @{Plan='Planned'; Offline='OfflineBlocked'; NonInteractive='NonInteractiveBlocked'}
    foreach ($mode in $guarded.Keys) {
        $options = @{}; $options[$mode] = $true
        $status = Install-MicrosoftBuildTools @options
        Require (!$status.Ready -and $status.Status -eq $guarded[$mode] -and
                 $script:publisherCalls -eq 0) "Missing host tools were not safely declined in $mode."
    }


    # Inspect a synthetic matching-version oneAPI wrapper without executing it.
    # An ambiguous common/latest wrapper must not qualify a different version.
    $fakeIntel = Join-Path $scratch 'intel-fixture'
    WriteFixture $fakeIntel 'common/2026.2/oneapi-vars.bat' '@exit /b 92'
    WriteFixture $fakeIntel 'common/latest/oneapi-vars.bat' '@exit /b 92'
    foreach ($relative in @('bin/icx.exe','include/sycl/sycl.hpp','lib/cmake/mkl/MKLConfig.cmake',
        'lib/mkl_sycl_blas_dll.lib','lib/dnnl.lib','include/oneapi/dnnl/dnnl_config.h',
        'bin/sycl9.dll','bin/dnnl.dll','bin/mkl_sycl_blas.6.dll','bin/tbb12.dll','bin/libiomp5md.dll')) {
        WriteFixture $fakeIntel "2026.2/$relative" 'inert oneAPI fixture'
    }
    $vars = Join-Path $fakeIntel 'common/2026.2/oneapi-vars.bat'
    $dnnlConfig = '2026.2/lib/cmake/dnnl/dnnl-config.cmake'
    WriteFixture $fakeIntel $dnnlConfig (@('set(DNNL_GPU_RUNTIME NONE)','set(DNNL_GPU_VENDOR NONE)') -join [Environment]::NewLine)
    $readOnly = Snapshot $fakeIntel
    $intel = Get-SHOneApiComponents -OneApi $vars
    Require ($intel.Compiler -and $intel.Mkl -and $intel.CoreRuntime -and !$intel.Dnnl -and
        !$intel.DnnlRuntime -and !$intel.Runtime -and !$intel.CompleteForBuild) 'CPU-only oneDNN was accepted as Intel GPU/SYCL oneDNN.'
    Require ((Snapshot $fakeIntel) -ceq $readOnly) 'OneAPI prerequisite discovery modified the source.'
    WriteFixture $fakeIntel $dnnlConfig (@('set(DNNL_GPU_RUNTIME "SYCL")','set(DNNL_GPU_VENDOR "INTEL")') -join [Environment]::NewLine)
    $readOnly = Snapshot $fakeIntel
    $intel = Get-SHOneApiComponents -OneApi $vars
    Require ($intel.Dnnl -and $intel.CompleteForBuild -and
        $intel.Root -eq (Join-Path $fakeIntel '2026.2')) 'Complete pinned Intel oneAPI evidence was not accepted.'
    $ambiguous = Get-SHOneApiComponents -OneApi (Join-Path $fakeIntel 'common/latest/oneapi-vars.bat')
    Require (!$ambiguous.CompleteForBuild -and !$ambiguous.Runtime) 'An ambiguous latest wrapper certified a different version.'
    Require ((Snapshot $fakeIntel) -ceq $readOnly) 'OneAPI detection changed the complete toolset.'
    $cpp = Get-SHVisualCppRuntime
    Require (($cpp.Present -eq ($cpp.Missing.Count -eq 0)) -and
        (!$cpp.Present -or $cpp.Version -is [version])) 'Read-only VC runtime detection did not return consistent evidence.'

    # Do not give rejection tests any real remote destination: the wrong-host
    # URI targets a loopback discard port; the wrong scheme is a local file URI.
    $out = Join-Path $scratch 'unexpected-intel-installer.exe'
    foreach ($uri in ('https://127.0.0.1:1/invalid.exe','file:///invalid.exe')) {
        $rejected = $false
        try { Save-SHIntelInstaller -Uri $uri -Destination $out -MaxBytes 1KB }
        catch { $rejected = $_.Exception.Message -match 'not an approved Intel download location' }
        Require ($rejected -and !(Test-Path -LiteralPath $out)) 'Unapproved Intel URL reached request/write handling.'
    }

    # These functions throw if restricted modes even enter package discovery,
    # ask for consent, try a streamed download, or try to launch a publisher.
    $script:hostActions = 0
    function Get-SHHostPackage { $script:hostActions++; throw 'Unexpected host catalog lookup.' }
    function Start-SHIntelPrerequisite { $script:hostActions++; throw 'Unexpected Intel publisher launcher.' }
    function Find-SHVerifiedWinGet { $script:hostActions++; throw 'Unexpected package manager lookup.' }
    function Save-SHIntelInstaller { $script:hostActions++; throw 'Unexpected streamed download.' }
    foreach ($mode in ('PlanOnly','CheckOnly','Offline','NonInteractive')) {
        $flags = @{Components=@('git','vcredist','oneapi','onednn','dotnet')}
        $flags[$mode] = $true
        Invoke-SHHostPrerequisites @flags
        Require ($script:hostActions -eq 0 -and $script:publisherCalls -eq 0 -and
            !(Test-Path -LiteralPath $out)) "Host prerequisite installer escaped the $mode guard."
    }

    $toolRoot = Join-Path $scratch 'kit-runtime'
    function Invoke-WebRequest { throw 'The offline archive fixture must not download anything.' }
    function Invoke-SHNative { throw 'Archive verification must not execute a tool binary.' }
    $toolPlan = @(Get-SHNativeToolPlan -RuntimeRoot $toolRoot -Manifest $kitManifest -ArtifactDirectory $artifact -Offline)
    Require ($toolPlan.Count -eq 2 -and !($toolPlan | Where-Object State -EQ 'blocked')) 'Verified local archives did not produce a source-build plan.'
    Require ((Snapshot $toolRoot) -eq '<missing>') 'Native tool planning wrote to the runtime.'
    $paths = Install-SHNativeTools -RuntimeRoot $toolRoot -Manifest $kitManifest -ArtifactDirectory $artifact -Offline
    $expected = Get-SHNativeToolPaths -RuntimeRoot $toolRoot -Manifest $kitManifest
    Require ($paths.CMake -ceq $expected.CMake -and $paths.Ninja -ceq $expected.Ninja) 'The returned tools did not select the private paths.'
    foreach ($path in ($paths.CMake,$paths.Ninja)) {
        $prefix = $toolRoot.TrimEnd('\') + '\'
        Require ($path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
                 (Test-Path -LiteralPath $path -PathType Leaf)) 'Resolved tool was missing or outside the disposable runtime.'
    }
    $after = Snapshot $toolRoot
    $toolPlan = @(Get-SHNativeToolPlan -RuntimeRoot $toolRoot -Manifest $kitManifest -Offline)
    Require (!($toolPlan | Where-Object State -NE 'reuse')) 'Verified private tools were not reused.'
    $null = Install-SHNativeTools -RuntimeRoot $toolRoot -Manifest $kitManifest -Offline
    Require ((Snapshot $toolRoot) -ceq $after) 'Reusing private tools changed their contents.'

    $another = Join-Path $scratch 'wrong-checksum-runtime'
    $originalSha = $kitManifest.nativeTools.cmake.sha256
    $kitManifest.nativeTools.cmake.sha256 = '0' * 64
    try {
        $denied = $false
        try { $null = Install-SHNativeTools -RuntimeRoot $another -Manifest $kitManifest -ArtifactDirectory $artifact -Offline }
        catch { $denied = $_.Exception.Message -match 'hash|checksum|SHA-256' }
        Require $denied 'A native archive with the wrong checksum was not rejected.'
        Require (!(Test-Path -LiteralPath (Join-Path $another 'tools'))) 'A bad archive promoted a native tool directory.'
    } finally { $kitManifest.nativeTools.cmake.sha256 = $originalSha }
    # Bound the number of otherwise innocuous archive members. This is a small
    # on-disk fixture (empty documents), not an oversized extraction workload.
    $archiveDir = Join-Path $scratch 'over-entry-limit'
    [void][IO.Directory]::CreateDirectory($archiveDir)
    $kit = $kitManifest.nativeTools.cmake
    $archiveZip = Join-Path $archiveDir $kit.file
    New-ZipFixture $archiveZip $kit.executable -ExtraEntries 16000
    Set-FixtureZipPin $kit $archiveZip
    $boundedRuntime = Join-Path $scratch 'entry-limit-runtime'
    $spec = Get-SHNativeToolSpec -RuntimeRoot $boundedRuntime -Manifest $kitManifest -Id cmake
    $denied = $false
    try { Use-SHNativeArchive -Path $archiveZip -Spec $spec -Action { throw 'An oversized archive must not reach extraction.' } }
    catch { $denied = $_.Exception.Message -match 'entry limit' }
    Require ($denied -and (Snapshot $boundedRuntime) -eq '<missing>') 'Archive entry bound was not applied before extraction.'
    Set-FixtureZipPin $kit (Join-Path $artifact $kit.file)

    WriteFixture (Split-Path -Parent $paths.CMake) 'cmake.exe' 'changed after install'
    $tampered = Snapshot $toolRoot
    $blocked = @(Get-SHNativeToolPlan -RuntimeRoot $toolRoot -Manifest $kitManifest -Offline)
    Require (($blocked | Where-Object Id -EQ 'cmake').State -eq 'blocked') 'A modified private kit was not blocked.'
    Require ((Snapshot $toolRoot) -ceq $tampered) 'A modified kit was changed during preflight.'
    Write-Host 'PASS: native prereq planning, prebuilt/reuse, host mode guards, component choices, and private pinned archives.'
} finally {
    $env:PATH = $originalPath
    $target = [IO.Path]::GetFullPath($scratch)
    $prefix = [IO.Path]::Combine($temp, 'silicon-native-test-')
    if ($target.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
        [IO.Path]::GetFileName($target) -cmatch '^silicon-native-test-[0-9a-f]{32}$' -and
        (Test-Path -LiteralPath $target -PathType Container)) {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
}
