# Read-only discovery plus an optional, interactive Visual Studio 2026 setup.
# This file is dot-sourced by the main installer; loading it does not change the machine.

function Test-NativeMicrosoftSignature {
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    try {
        $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
        if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate) { return $false }
        $publisher = $signature.SignerCertificate.GetNameInfo(
            [System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
        return ($publisher -eq 'Microsoft Corporation')
    }
    catch { return $false }
}

function Get-NativeVsInventory {
    # Microsoft's bundled vswhere is read-only. Never use a PATH copy for detection.
    $programFilesX86 = [Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFilesX86)
    if (-not $programFilesX86) {
        return [pscustomobject]@{ Found = $false; Verified = $false; InstallerPath = $null; Instances = @() }
    }
    $installerPath = Join-Path $programFilesX86 'Microsoft Visual Studio\Installer'
    $vswhere = Join-Path $installerPath 'vswhere.exe'
    $found = Test-Path -LiteralPath $vswhere -PathType Leaf
    $verified = $false
    $instances = @()
    if ($found -and (Test-NativeMicrosoftSignature -Path $vswhere)) {
        try {
            $raw = & $vswhere -products '*' -version '[18.0,19.0)' -all -prerelease -format json 2>$null
            if ($LASTEXITCODE -eq 0 -and $raw) {
                $instances = @($raw | Out-String | ConvertFrom-Json -ErrorAction Stop)
                $verified = $true
            }
        }
        catch { $verified = $false }
    }
    [pscustomobject]@{
        Found = $found
        Verified = $verified
        InstallerPath = $installerPath
        Instances = @($instances | Where-Object { $_ -and $_.installationPath })
    }
}

function Get-NativeWindowsSdkRoots {
    $keyPath = 'SOFTWARE\Microsoft\Windows Kits\Installed Roots'
    $roots = @(foreach ($view in 'Registry64', 'Registry32') {
        $hive = $null
        $key = $null
        try {
            $hive = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', $view)
            $key = $hive.OpenSubKey($keyPath)
            if ($key) {
                $root = $key.GetValue('KitsRoot10')
                if ($root -and (Test-Path -LiteralPath $root -PathType Container)) { $root }
            }
        }
        catch { Write-Verbose "Could not read the Windows Kits registration in $view." }
        finally {
            if ($key) { $key.Dispose() }
            if ($hive) { $hive.Dispose() }
        }
    })
    $roots | Select-Object -Unique
}

function Get-NativeCompleteWindowsSdk {
    param([string]$RequestedVersion)

    # A registered Kits root or directory name alone is not a complete x64 SDK.
    # 26100 is the documented VS Installer fallback. Prefer 28000 or newer if complete.
    $minimum = [version]'10.0.26100.0'
    foreach ($root in @(Get-NativeWindowsSdkRoots)) {
        foreach ($folder in @(Get-ChildItem -LiteralPath (Join-Path $root 'Include') -Directory -ErrorAction SilentlyContinue)) {
            $version = $null
            if (-not [version]::TryParse($folder.Name, [ref]$version) -or $version.Major -ne 10 -or
                $version -lt $minimum -or ($RequestedVersion -and $RequestedVersion -ne $folder.Name)) { continue }
            $name = $folder.Name
            $required = @(
                "Include\$name\um\Windows.h"
                "Include\$name\shared\sdkddkver.h"
                "Include\$name\ucrt\stdio.h"
                "Lib\$name\um\x64\kernel32.lib"
                "Lib\$name\ucrt\x64\ucrt.lib"
                "bin\$name\x64\rc.exe"
                "bin\$name\x64\mt.exe"
            )
            $missingFiles = @($required | Where-Object {
                -not (Test-Path -LiteralPath (Join-Path $root $_) -PathType Leaf)
            })
            if ($missingFiles.Count -eq 0) {
                [pscustomobject]@{
                    Root = $root
                    Version = $version
                    RcPath = Join-Path $root "bin\$name\x64\rc.exe"
                }
            }
        }
    }
}

function Get-NativeVsToolset {
    param([Parameter(Mandatory)][string]$VisualStudioPath)

    $vars = Join-Path $VisualStudioPath 'VC\Auxiliary\Build\vcvarsall.bat'
    $defaultVersionFile = Join-Path $VisualStudioPath 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.default.txt'
    if (-not (Test-Path -LiteralPath $vars -PathType Leaf) -or
        -not (Test-Path -LiteralPath $defaultVersionFile -PathType Leaf)) { return }
    try {
        $defaultVersion = (Get-Content -LiteralPath $defaultVersionFile -Raw -ErrorAction Stop).Trim()
    }
    catch { return }
    if ($defaultVersion -notmatch '^\d+\.\d+\.\d+(?:\.\d+)?$') { return }
    $toolsetRoot = Join-Path $VisualStudioPath "VC\Tools\MSVC\$defaultVersion"
    $required = @(
        'bin\Hostx64\x64\cl.exe'
        'bin\Hostx64\x64\link.exe'
        'bin\Hostx64\x64\lib.exe'
        'include\vector'
        'lib\x64\msvcrt.lib'
    )
    foreach ($relative in $required) {
        if (-not (Test-Path -LiteralPath (Join-Path $toolsetRoot $relative) -PathType Leaf)) { return }
    }
    [pscustomobject]@{
        VcVarsAllPath = $vars
        MsvcVersion = $defaultVersion
        ClPath = Join-Path $toolsetRoot 'bin\Hostx64\x64\cl.exe'
    }
}

function Get-MicrosoftBuildToolsStatus {
    [CmdletBinding()]
    param([string]$VisualStudioPath, [string]$WindowsSdkVersion)

    if ($WindowsSdkVersion -and ($WindowsSdkVersion -notmatch '^10\.0\.\d{5,9}\.0$' -or
        [version]$WindowsSdkVersion -lt [version]'10.0.26100.0')) {
        throw 'Provide a supported full Windows SDK version, 10.0.26100.0 or later.'
    }
    if ($VisualStudioPath -and $VisualStudioPath -notmatch '^(?:[A-Za-z]:[\\/]|\\\\)') {
        throw 'Provide an absolute Visual Studio installation folder, not a relative path.'
    }

    $inventory = Get-NativeVsInventory
    $instances = @(foreach ($instance in @($inventory.Instances)) {
        $version = $null
        if (-not $instance -or -not [version]::TryParse([string]$instance.installationVersion, [ref]$version) -or
            $version.Major -ne 18) { continue }
        try { $instancePath = [IO.Path]::GetFullPath($instance.installationPath).TrimEnd('\', '/') }
        catch { continue }
        $product = [string]$instance.productId
        # A private layout or undocumented channel is not a target for our scripted
        # Modify. Let the user select it in the installed Microsoft UI instead.
        $channelId = if ($instance.PSObject.Properties['channelId']) { [string]$instance.channelId }
        $channelUri = if ($instance.PSObject.Properties['channelUri']) { [string]$instance.channelUri }
        $knownChannel = $channelId -in 'VisualStudio.18.Release', 'VisualStudio.18.Stable' -and
            $channelUri -match '^https://aka\.ms/vs/(?:18/)?stable(?:\.18\.0)?/channel/?$'
        $workload = switch ($product) {
            'Microsoft.VisualStudio.Product.BuildTools' { 'Microsoft.VisualStudio.Workload.VCTools' }
            { $_ -in @('Microsoft.VisualStudio.Product.Community', 'Microsoft.VisualStudio.Product.Professional', 'Microsoft.VisualStudio.Product.Enterprise') } {
                'Microsoft.VisualStudio.Workload.NativeDesktop'
            }
        }
        [pscustomobject]@{
            InstancePath = $instancePath
            Version = $version
            Name = [string]$instance.displayName
            WorkloadId = $workload
            Complete = [bool]$instance.isComplete
            Stable = -not [bool]$instance.isPrerelease
            RebootRequired = [bool]$instance.isRebootRequired
            ChannelId = $channelId
            KnownChannel = $knownChannel
            Tools = Get-NativeVsToolset -VisualStudioPath $instancePath
        }
    })
    $selected = $null
    $explicit = [bool]$VisualStudioPath
    if ($explicit) {
        $requested = [IO.Path]::GetFullPath($VisualStudioPath).TrimEnd('\', '/')
        $selected = $instances | Where-Object { $_.InstancePath -eq $requested } | Select-Object -First 1
    }
    elseif ($env:VSINSTALLDIR) {
        $activePath = $env:VSINSTALLDIR.TrimEnd('\', '/')
        $selected = $instances | Where-Object { $_.InstancePath -eq $activePath } | Select-Object -First 1
    }
    $stable = @($instances | Where-Object { $_.Stable -and $_.WorkloadId })
    if (-not $selected -and -not $explicit) {
        # Prefer a complete, usable stable installation. An incomplete or preview
        # instance is not implicitly usable even if its version is higher.
        $selected = $stable | Sort-Object -Property @(
            @{ Expression = { $_.Complete -and -not $_.RebootRequired -and [bool]$_.Tools }; Descending = $true }
            @{ Expression = { $_.Version }; Descending = $true }
        ) | Select-Object -First 1
    }
    $sdk = Get-NativeCompleteWindowsSdk -RequestedVersion $WindowsSdkVersion |
        Sort-Object -Property Version -Descending | Select-Object -First 1
    $missing = @(
        if (-not $selected) {
            if ($explicit) { 'The selected Visual Studio installation is not a registered VS 2026 instance.' }
            else { 'A supported Visual Studio 2026 or Build Tools 2026 installation.' }
        }
        elseif (-not $selected.Complete -or -not $selected.Stable -or -not $selected.WorkloadId) {
            'A complete, stable Visual Studio 2026 or Build Tools 2026 installation.'
        }
        elseif (-not $selected.Tools) { 'The default MSVC x64/x86 build tools for the selected Visual Studio 2026 installation.' }
        if (-not $sdk) {
            if ($WindowsSdkVersion) { "Complete Windows SDK $WindowsSdkVersion (x64 headers, libraries and tools)." }
            else { 'A complete Windows 11 SDK 10.0.26100.0 or later (x64 headers, libraries and tools).' }
        }
    )
    $rebootRequired = [bool]($selected -and $selected.RebootRequired)
    $ready = $missing.Count -eq 0 -and -not $rebootRequired
    $guidance = 'In Visual Studio Installer, select Desktop development with C++, then check MSVC Build Tools for x64/x86 (Latest) and Windows 11 SDK (10.0.26100) under Individual components as needed.'
    if ($WindowsSdkVersion -and $WindowsSdkVersion -ne '10.0.26100.0' -and -not $sdk) {
        $guidance = "The requested SDK $WindowsSdkVersion is not complete. Obtain that specific SDK from https://learn.microsoft.com/en-us/windows/apps/windows-sdk/ or omit the pin to use an installed supported SDK."
    }
    $action = 'Manual'
    if ($ready) { $action = 'None' }
    elseif ($rebootRequired) { $action = 'Restart' }
    elseif ($WindowsSdkVersion -and $WindowsSdkVersion -ne '10.0.26100.0' -and -not $sdk) { $action = 'Manual' }
    elseif ($inventory.Verified -and $selected -and $selected.Complete -and $selected.Stable -and
        $selected.WorkloadId -and $selected.KnownChannel -and
        ($explicit -or $instances.Count -eq 1) -and $selected.InstancePath -match '^[A-Za-z]:\\' -and
        $selected.InstancePath -notmatch '["\r\n]') { $action = 'Modify' }
    elseif (-not $explicit -and (($inventory.Verified -and $instances.Count -eq 0) -or
        (-not $inventory.Found -and (-not $inventory.InstallerPath -or
            -not (Test-Path -LiteralPath $inventory.InstallerPath -PathType Container))))) { $action = 'Bootstrapper' }
    elseif ($inventory.InstallerPath) { $action = 'OpenInstaller' }

    $summary = if ($ready) { "Visual Studio 2026 x64 MSVC and Windows SDK $($sdk.Version) detected." }
    elseif ($rebootRequired) { 'Restart Windows to finish the selected Visual Studio setup, then retry.' }
    else { 'Missing Microsoft native build prerequisites: ' + ($missing -join ' ') }

    $tools = if ($selected) { $selected.Tools }
    [pscustomobject]@{
        Ready = $ready
        Summary = $summary
        Missing = $missing
        RebootRequired = $rebootRequired
        VisualStudioPath = if ($selected) { $selected.InstancePath }
        VisualStudioName = if ($selected) { $selected.Name }
        VisualStudioVersion = if ($selected) { $selected.Version.ToString() }
        VisualStudioChannelId = if ($selected) { $selected.ChannelId }
        VcVarsAllPath = if ($tools) { $tools.VcVarsAllPath }
        ClPath = if ($tools) { $tools.ClPath }
        MsvcVersion = if ($tools) { $tools.MsvcVersion }
        WindowsSdkVersion = if ($sdk) { $sdk.Version.ToString() }
        WindowsSdkRoot = if ($sdk) { $sdk.Root }
        WindowsSdkRcPath = if ($sdk) { $sdk.RcPath }
        InstallerPath = $inventory.InstallerPath
        InstallAction = $action
        WorkloadId = if ($selected -and $selected.WorkloadId) { $selected.WorkloadId } else { 'Microsoft.VisualStudio.Workload.VCTools' }
        MsvcComponentId = 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64'
        WindowsSdkComponentId = 'Microsoft.VisualStudio.Component.Windows11SDK.26100'
        Guidance = $guidance
    }
}

function New-NativeMicrosoftInstallResult {
    param([string]$Status, [object]$Detection, [string]$Message, [Nullable[int]]$ExitCode)
    [pscustomobject]@{
        Status = $Status
        Ready = $Status -eq 'Ready' -and $Detection.Ready
        Detection = $Detection
        Message = $Message
        ExitCode = $ExitCode
    }
}

function Install-NativeMicrosoftBuildToolsInteractive {
    param([Parameter(Mandatory)]$Detection, [hashtable]$DetectionParameters)

    # The initial consent is separate from approving the visible vendor install.
    # Use no --quiet, --passive, --force, license acceptance or restart switches.
    $action = $Detection.InstallAction
    $tempFolder = $null
    $bootstrapper = $null
    $arguments = @()
    try {
        switch ($action) {
            'Modify' {
                $installer = Join-Path $Detection.InstallerPath 'setup.exe'
                $arguments += @(
                    'modify', '--installPath', ('"{0}"' -f $Detection.VisualStudioPath),
                    '--channelId', $Detection.VisualStudioChannelId
                )
                if (-not $Detection.ClPath) {
                    $arguments += @('--add', $Detection.WorkloadId, '--add', $Detection.MsvcComponentId)
                }
                if (-not $Detection.WindowsSdkVersion) {
                    $arguments += @('--add', $Detection.WindowsSdkComponentId)
                }
                Write-Host "Target: $($Detection.VisualStudioName) ($($Detection.VisualStudioPath))."
            }
            'OpenInstaller' {
                # Ambiguous instance, unverified query, preview or incomplete setup:
                # do not send Modify to an instance the user did not explicitly pick.
                $installer = Join-Path $Detection.InstallerPath 'vs_installer.exe'
            }
            'Bootstrapper' {
                $installer = $null
                $arguments += @('--wait', '--add', $Detection.WorkloadId, '--add', $Detection.MsvcComponentId)
                if (-not $Detection.WindowsSdkVersion) {
                    $arguments += @('--add', $Detection.WindowsSdkComponentId)
                }
            }
            default {
                return (New-NativeMicrosoftInstallResult -Status NeedsManualAction -Detection $Detection -Message $Detection.Guidance)
            }
        }
        if ($installer -and -not (Test-NativeMicrosoftSignature -Path $installer)) {
            return (New-NativeMicrosoftInstallResult -Status Failed -Detection $Detection -Message "The installed Visual Studio Installer could not be verified as Microsoft-signed. Nothing was launched. $($Detection.Guidance)")
        }
        Write-Host $Detection.Guidance
        $expected = if ($action -eq 'Bootstrapper') { 'DOWNLOAD BUILD TOOLS' } else { 'OPEN INSTALLER' }
        if ($action -eq 'Bootstrapper') {
            Write-Host 'This downloads the Microsoft-signed Visual Studio 2026 Build Tools bootstrapper. Approve or decline setup separately in the Microsoft window.'
        }
        else { Write-Host 'This opens the Microsoft installer. Review and approve or decline its selections in that window.' }
        try { $answer = Read-Host "Type $expected to continue, or press Enter to skip" -ErrorAction Stop }
        catch {
            return (New-NativeMicrosoftInstallResult -Status NonInteractiveBlocked -Detection $Detection -Message 'No interactive approval was available; nothing was downloaded or launched.')
        }
        if ($answer -ne $expected) {
            return (New-NativeMicrosoftInstallResult -Status Declined -Detection $Detection -Message 'Microsoft installer approval was not given. Nothing was downloaded or launched.')
        }

        if ($action -eq 'Bootstrapper') {
            # Microsoft Learn: Create a network installation > Stable bootstrappers.
            $url = 'https://aka.ms/vs/stable/vs_buildtools.exe'
            $tempFolder = Join-Path ([IO.Path]::GetTempPath()) ('native-vs-buildtools-' + [guid]::NewGuid().ToString('N'))
            $null = [IO.Directory]::CreateDirectory($tempFolder)
            $bootstrapper = Join-Path $tempFolder 'vs_buildtools.exe'
            $null = Invoke-WebRequest -Uri $url -OutFile $bootstrapper -UseBasicParsing -MaximumRedirection 5 -TimeoutSec 120 -ErrorAction Stop
            $installer = $bootstrapper
        }
        if (-not (Test-NativeMicrosoftSignature -Path $installer)) {
            return (New-NativeMicrosoftInstallResult -Status Failed -Detection $Detection -Message 'Authenticode verification did not identify a valid Microsoft Corporation signature. Nothing was launched.')
        }
        $launch = @{
            FilePath = $installer
            WorkingDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::System)
            Wait = $true
            PassThru = $true
            ErrorAction = 'Stop'
        }
        if ($arguments.Count) { $launch.ArgumentList = $arguments }
        $process = Start-Process @launch
        $exitCode = $process.ExitCode
        $afterParameters = @{} + $DetectionParameters
        if ($action -eq 'Modify') { $afterParameters.VisualStudioPath = $Detection.VisualStudioPath }
        $after = Get-MicrosoftBuildToolsStatus @afterParameters
        if ($exitCode -in 1641, 3010 -or $after.RebootRequired) {
            return (New-NativeMicrosoftInstallResult -Status RestartRequired -Detection $after -ExitCode $exitCode -Message 'Microsoft setup requires a restart. Finish or restart Windows yourself, then rerun setup.')
        }
        if ($exitCode -in 1602, 5004, 1223) {
            return (New-NativeMicrosoftInstallResult -Status Declined -Detection $after -ExitCode $exitCode -Message 'The Microsoft installation was canceled. No further setup was attempted.')
        }
        if ($exitCode -ne 0) {
            return (New-NativeMicrosoftInstallResult -Status Failed -Detection $after -ExitCode $exitCode -Message "Microsoft setup returned exit code $exitCode. $($after.Guidance)")
        }
        if ($after.Ready) {
            return (New-NativeMicrosoftInstallResult -Status Ready -Detection $after -ExitCode $exitCode -Message $after.Summary)
        }
        return (New-NativeMicrosoftInstallResult -Status NeedsManualAction -Detection $after -ExitCode $exitCode -Message "Microsoft setup closed, but prerequisites are not verified. $($after.Guidance) Rerun setup after the installer finishes.")
    }
    catch {
        # Native UAC cancellation is returned as a Win32 exception when consent is refused.
        $failure = $_.Exception
        while ($failure -and -not ($failure -is [System.ComponentModel.Win32Exception])) { $failure = $failure.InnerException }
        if ($failure -and $failure.NativeErrorCode -eq 1223) {
            return (New-NativeMicrosoftInstallResult -Status Declined -Detection $Detection -Message 'The Microsoft installer was canceled.')
        }
        return (New-NativeMicrosoftInstallResult -Status Failed -Detection $Detection -Message ("Could not complete Microsoft setup: " + $_.Exception.Message))
    }
    finally {
        if ($bootstrapper -and (Test-Path -LiteralPath $bootstrapper -PathType Leaf)) {
            Remove-Item -LiteralPath $bootstrapper -ErrorAction SilentlyContinue
        }
        if ($tempFolder -and (Test-Path -LiteralPath $tempFolder -PathType Container)) {
            # Nonrecursive and only our unique, empty download folder.
            try { [IO.Directory]::Delete($tempFolder, $false) } catch { Write-Verbose 'The download folder was not empty or could not be removed.' }
        }
    }
}

function Install-MicrosoftBuildTools {
    [CmdletBinding()]
    param(
        [string]$VisualStudioPath,
        [string]$WindowsSdkVersion,
        [switch]$Plan,
        [switch]$Offline,
        [switch]$NonInteractive
    )

    $parameters = @{ VisualStudioPath = $VisualStudioPath; WindowsSdkVersion = $WindowsSdkVersion }
    $detection = Get-MicrosoftBuildToolsStatus @parameters
    if ($detection.Ready) {
        return (New-NativeMicrosoftInstallResult -Status Ready -Detection $detection -Message $detection.Summary)
    }
    if ($detection.RebootRequired) {
        return (New-NativeMicrosoftInstallResult -Status RestartRequired -Detection $detection -Message $detection.Summary)
    }
    if ($Plan) {
        return (New-NativeMicrosoftInstallResult -Status Planned -Detection $detection -Message "No download or installer launch in plan mode. $($detection.Guidance)")
    }
    if ($Offline) {
        return (New-NativeMicrosoftInstallResult -Status OfflineBlocked -Detection $detection -Message "No download or installer launch in offline mode. $($detection.Guidance)")
    }
    if ($NonInteractive -or -not [Environment]::UserInteractive -or [Console]::IsInputRedirected -or $Host.Name -eq 'ServerRemoteHost') {
        return (New-NativeMicrosoftInstallResult -Status NonInteractiveBlocked -Detection $detection -Message "An interactive online run and separate approval are required. $($detection.Guidance)")
    }
    Install-NativeMicrosoftBuildToolsInteractive -Detection $detection -DetectionParameters $parameters
}
