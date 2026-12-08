#requires -Version 7.2
[CmdletBinding()]
param(
    [string[]]$Components, [string]$RuntimeRoot, [string]$CtagsDirectory,
    [string]$ArtifactDirectory, [string]$WheelDirectory, [string]$EngineBinDirectory,
    [string]$OneApiVars, [string]$PythonExe, [string]$VisualStudioPath, [string]$WindowsSdkVersion,
    [switch]$PlanOnly, [switch]$InstallerPlanOnly, [switch]$Apply, [switch]$NonInteractive,
    [switch]$InstallMicrosoftBuildTools, [switch]$OfflineArtifacts
)

# These are filled from the tested, immutable installer tree before this launcher
# is published. A development copy cannot fetch or run an unpinned tree.
$SourceCommit = '61150124aa733372db2303d66eb97674257816a6'
$SourceSha256 = 'df655f633ec9bd98d5315c359f0aa855d2b493f207fa72fb44ae924f46e964ab'

function Get-SHBootstrapComponents {
    param([string]$Chosen)
    $ids = @('core','npu','knowledge','roslyn','ctags','shortcut')
    $picked = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    [void]$picked.Add('core')
    if ([string]::IsNullOrWhiteSpace($Chosen)) { $Chosen = 'core,npu,knowledge,shortcut' }
    foreach ($raw in $Chosen.Split(',')) {
        $id = $raw.Trim().ToLowerInvariant()
        if ($id -notin $ids) { throw 'Unknown component. Use core,npu,knowledge,roslyn,ctags,shortcut.' }
        [void]$picked.Add($id)
    }
    $ids | Where-Object { $picked.Contains($_) }
}

function Test-SHBootstrapMicrosoftOffer {
    param([switch]$Preview,[switch]$Offline,[switch]$NonInteractive,[switch]$InputAvailable)
    $InputAvailable -and !$Preview -and !$Offline -and !$NonInteractive
}

function Assert-SHBootstrapLocalPath {
    param([Parameter(Mandatory)][string]$Path)
    $full = [IO.Path]::GetFullPath($Path)
    $drive = [IO.Path]::GetPathRoot($full)
    if ($drive -notmatch '^[A-Za-z]:\\$' -or [IO.DriveInfo]::new($drive).DriveType -ne [IO.DriveType]::Fixed) {
        throw 'Bootstrap files and a selected Ctags kit must be on a fixed local Windows drive.'
    }
    $segments = @($full.Substring($drive.Length) -split '[\\/]' | Where-Object { $_ })
    $candidate = $drive
    for ($i=0; $i -le $segments.Count; $i++) {
        if ($i) { $candidate = Join-Path $candidate $segments[$i-1] }
        try { $item = Get-Item -LiteralPath $candidate -Force -ErrorAction Stop }
        catch [Management.Automation.ItemNotFoundException] { break }
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            (!$item.PSIsContainer -and ($i -lt $segments.Count -or $item.LinkType -eq 'HardLink'))) {
            throw 'A bootstrap path is linked or redirected. Use a regular local directory or file.'
        }
    }
    $full
}

function Receive-SHBootstrapArchive {
    param([Parameter(Mandatory)][string]$Commit, [Parameter(Mandatory)][string]$Destination)
    if ($Commit -cnotmatch '^[0-9a-f]{40}$') { throw 'The launcher has no verified source commit pin.' }
    $uri = [uri]"https://codeload.github.com/00mpy/silicon-handoff/zip/$Commit"
    $maximum = 64MB
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $cancel = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes(3))
    try {
        $response = $client.GetAsync($uri,[Net.Http.HttpCompletionOption]::ResponseHeadersRead,$cancel.Token).GetAwaiter().GetResult()
        try {
            if ($response.StatusCode -ne [Net.HttpStatusCode]::OK -or
                ($response.Content.Headers.ContentLength -and $response.Content.Headers.ContentLength -gt $maximum)) {
                throw 'GitHub did not return an acceptable pinned source archive.'
            }
            $inputStream = $response.Content.ReadAsStreamAsync($cancel.Token).GetAwaiter().GetResult()
            try {
                $outputStream = [IO.File]::Open($Destination, 'CreateNew','Write','None')
                try {
                    $buffer = [byte[]]::new(65536)
                    [long]$total = 0
                    while (($read=$inputStream.ReadAsync($buffer,0,$buffer.Length,$cancel.Token).GetAwaiter().GetResult()) -gt 0) {
                        $total += $read
                        if ($total -gt $maximum) { throw 'The source archive exceeded the download limit.' }
                        $outputStream.Write($buffer,0,$read)
                    }
                    if (!$total -or ($response.Content.Headers.ContentLength -and
                        $total -ne $response.Content.Headers.ContentLength)) {
                        throw 'GitHub returned an incomplete source archive.'
                    }
                } finally { $outputStream.Dispose() }
            } finally { $inputStream.Dispose() }
        } finally { $response.Dispose() }
    } finally {
        $cancel.Dispose()
        $client.Dispose()
    }
}

function Add-SHBootstrapDirectory {
    param($Directories, $Files, [string]$Path)
    if ($Files.ContainsKey($Path) -or
        ($Directories.ContainsKey($Path) -and $Directories[$Path] -cne $Path)) {
        throw 'A source archive path collides on Windows.'
    }
    $Directories[$Path] = $Path
}

function Get-SHBootstrapArchiveFiles {
    param([Parameter(Mandatory)]$Zip, [Parameter(Mandatory)][string]$Commit)
    $expectedRoot = "silicon-handoff-$Commit"
    $files = [Collections.Generic.Dictionary[string,IO.Compression.ZipArchiveEntry]]::new([StringComparer]::OrdinalIgnoreCase)
    $directories = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::OrdinalIgnoreCase)
    $explicit = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    [long]$total = 0
    if (!$Zip.Entries.Count -or $Zip.Entries.Count -gt 6000) { throw 'The source archive exceeded its entry limit.' }
    foreach ($entry in $Zip.Entries) {
        $name = $entry.FullName
        $isDirectory = $name.EndsWith('/',[StringComparison]::Ordinal)
        if ($isDirectory) { $name = $name.Substring(0,$name.Length-1) }
        if ($name.Length -gt 240 -or $name -match '[\x00-\x1f<>:"|?*\\\uFFFD]') {
            throw 'The source archive contains an unsafe Windows path.'
        }
        $parts = $name.Split('/')
        if (!$parts.Count -or $parts[0] -cne $expectedRoot) { throw 'GitHub returned an unexpected source archive root.' }
        foreach ($part in $parts) {
            if (!$part -or $part -in @('.','..','.git') -or $part.TrimEnd(' ','.') -cne $part -or
                $part -match '^(CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|COM[0-9\u00b9\u00b2\u00b3]|LPT[0-9\u00b9\u00b2\u00b3])(?:\.|$)') {
                throw 'The source archive contains an unsafe Windows path.'
            }
        }
        $mode = ($entry.ExternalAttributes -shr 16) -band 0xf000
        $dos = $entry.ExternalAttributes -band 0xffff
        if (($dos -band [int][IO.FileAttributes]::ReparsePoint) -or (!$isDirectory -and ($dos -band 0x10)) -or
            ($isDirectory -and $mode -notin @(0,0x4000)) -or (!$isDirectory -and $mode -notin @(0,0x8000))) {
            throw 'The source archive contains a link or non-regular entry.'
        }
        if ($parts.Count -eq 1) {
            if (!$isDirectory -or $entry.Length -ne 0 -or !$explicit.Add($name)) {
                throw 'The source archive has an invalid root entry.'
            }
            continue
        }
        $relative = $name.Substring($expectedRoot.Length+1)
        $prefix = ''
        for ($i=1; $i -lt ($parts.Count-1); $i++) {
            $prefix = if ($prefix) { "$prefix/$($parts[$i])" } else { $parts[$i] }
            Add-SHBootstrapDirectory $directories $files $prefix
        }
        if ($isDirectory) {
            if ($entry.Length -ne 0 -or !$explicit.Add($name)) { throw 'The source archive has an invalid directory entry.' }
            Add-SHBootstrapDirectory $directories $files $relative
        } else {
            if ($files.ContainsKey($relative) -or $directories.ContainsKey($relative)) {
                throw 'A source archive path collides on Windows.'
            }
            $total += $entry.Length
            if ($entry.Length -gt 32MB -or $total -gt 160MB) { throw 'The source archive exceeded its unpacked size limit.' }
            $files.Add($relative,$entry)
        }
    }
    foreach ($required in @('scripts/Install.ps1','dependencies.json')) {
        if (!$files.ContainsKey($required) -or !$files[$required].Length -or
            $files[$required].FullName -cne "$expectedRoot/$required") {
            throw 'The verified source archive is missing a required installer file.'
        }
    }
    # The wrapper avoids PowerShell unrolling the dictionary on the pipeline.
    [pscustomobject]@{Files=$files}
}

function Expand-SHBootstrapArchive {
    param([Parameter(Mandatory)][string]$Archive, [Parameter(Mandatory)][string]$Destination,
          [Parameter(Mandatory)][string]$Commit, [Parameter(Mandatory)][string]$Digest)
    if ($Digest -cnotmatch '^[0-9a-f]{64}$') { throw 'The launcher has no verified archive checksum.' }
    $stream = [IO.File]::Open($Archive,'Open','Read','Read')
    try {
        if ($stream.Length -gt 64MB -or [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($stream)) -ine $Digest) {
            throw 'The source archive SHA-256 did not match this launcher. Download a current launcher; no source was run.'
        }
        $stream.Position=0
        $zip = [IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Read,$true)
        try {
            $index = Get-SHBootstrapArchiveFiles -Zip $zip -Commit $Commit
            $fresh = Assert-SHBootstrapLocalPath $Destination
            if (Test-Path -LiteralPath $fresh) { throw 'The extraction destination unexpectedly exists.' }
            [void](New-Item -ItemType Directory -Path $fresh -ErrorAction Stop)
            foreach ($pair in $index.Files.GetEnumerator()) {
                $file = Join-Path $fresh $pair.Key
                [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file))
                $source = $pair.Value.Open()
                try {
                    $target = [IO.File]::Open($file,'CreateNew','Write','None')
                    try { $source.CopyTo($target) } finally { $target.Dispose() }
                } finally { $source.Dispose() }
            }
            $entry = $index.Files['scripts/Install.ps1'].Open()
            try { $expected = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($entry)) }
            finally { $entry.Dispose() }
            $installer = Assert-SHBootstrapLocalPath (Join-Path $fresh 'scripts\Install.ps1')
            if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -cne $expected) {
                throw 'The extracted installer did not match the verified archive.'
            }
            $installer
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }
}

function Remove-SHBootstrapScratch {
    param([Parameter(Mandatory)][string]$Scratch,[Parameter(Mandatory)][string]$Parent)
    if (!(Test-Path -LiteralPath $Scratch)) { return }
    $verified = Assert-SHBootstrapLocalPath $Scratch
    $resolved = (Resolve-Path -LiteralPath $Scratch -ErrorAction Stop).ProviderPath
    if ($verified -cne $resolved -or [IO.Path]::GetDirectoryName($resolved) -ine $Parent -or
        [IO.Path]::GetFileName($resolved) -cnotmatch '^launch-[0-9a-f]{32}$') {
        throw 'Refusing to clean a folder outside the isolated bootstrap location.'
    }
    $unexpected = Get-ChildItem -LiteralPath $resolved -Force -Recurse -ErrorAction Stop |
        Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint } | Select-Object -First 1
    if ($unexpected) { throw 'Refusing to clean a bootstrap folder containing a link.' }
    Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Stop
}

# Dot-sourcing defines the helpers for isolated repository tests and does not run setup.
if ($MyInvocation.InvocationName -eq '.') { return }
$ErrorActionPreference='Stop'
if (!$IsWindows -or [Environment]::OSVersion.Version.Build -lt 22000 -or
    [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64' -or
    [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64' -or
    [Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\ProductOptions','ProductType','') -ne 'WinNT') {
    throw 'Open x64 PowerShell 7.2 or later on Windows 11 x64. This launcher does not support Windows 10, Windows Server, WSL or Windows ARM64.'
}
if ($NonInteractive -and !$Components) { throw '-NonInteractive requires an explicit -Components list.' }
$interactiveInput = ![Console]::IsInputRedirected
$offerMicrosoft = Test-SHBootstrapMicrosoftOffer -Preview:($PlanOnly -or $InstallerPlanOnly) `
    -Offline:$OfflineArtifacts -NonInteractive:$NonInteractive -InputAvailable:$interactiveInput
if ($PSBoundParameters.ContainsKey('InstallMicrosoftBuildTools') -and !$InstallMicrosoftBuildTools) {
    $offerMicrosoft = $false
}
if ($InstallMicrosoftBuildTools -and !$offerMicrosoft -and !$PlanOnly) {
    throw 'Microsoft system tool installation requires an online interactive setup, not an installer plan.'
}

if (!$Components -and !$PlanOnly) {
    if ([Console]::IsInputRedirected) { throw 'Enter a component list with -Components, or run in an interactive PowerShell console.' }
    Write-Host 'core       Required Bonsai, OpenCode and bridge'
    Write-Host 'npu        Intel NPU semantic search (full profile checks hardware)'
    Write-Host 'knowledge  Use the knowledge graph in handoffs (default)'
    Write-Host 'roslyn     C# graph helper (full profile uses available .NET 11 SDK)'
    Write-Host 'ctags      Optional trusted local Universal Ctags kit'
    Write-Host 'shortcut   Start menu shortcut (default)'
    $Components = Read-Host 'Press Enter for the compatible full profile, or type comma-separated component names'
}
$entered = ($Components -join ',').Trim()
$fullProfile = !$entered -or $entered -ieq 'full'
$selected = @(Get-SHBootstrapComponents -Chosen $(if (!$fullProfile) { $entered }))
if ('ctags' -in $selected -or ($fullProfile -and $CtagsDirectory)) {
    if (!$CtagsDirectory -and !$NonInteractive -and !$PlanOnly -and ![Console]::IsInputRedirected) {
        $CtagsDirectory = Read-Host 'Path to your trusted local folder containing ctags.exe'
    }
    if (!$CtagsDirectory) { throw 'Selecting ctags requires -CtagsDirectory with a trusted local ctags.exe.' }
    $CtagsDirectory = Assert-SHBootstrapLocalPath $CtagsDirectory
    $ctagsExe = Assert-SHBootstrapLocalPath (Join-Path $CtagsDirectory 'ctags.exe')
    if (!(Test-Path -LiteralPath $ctagsExe -PathType Leaf) -or !(Get-Item -LiteralPath $ctagsExe).Length) {
        throw 'The selected Ctags folder does not contain a regular nonempty ctags.exe.'
    }
} elseif ($CtagsDirectory) {
    throw 'Include ctags in -Components when supplying -CtagsDirectory.'
}
if ($fullProfile) {
    Write-Host 'Selected profile: full (core, knowledge and shortcut; NPU and Roslyn when supported).'
    if ($CtagsDirectory) { Write-Host 'The supplied trusted Ctags kit is included.' }
} else { Write-Host ('Selected components: ' + ($selected -join ', ')) }
if ($PlanOnly) { Write-Host 'Selection only. Nothing was fetched, installed or changed.'; return }
if (!$Apply) {
    if ($NonInteractive -or [Console]::IsInputRedirected) {
        Write-Host 'Not started. Explicit automation requires -Apply with -Components.'
        return
    }
    if ((Read-Host 'Download the verified source and start the installer? [y/N]') -notmatch '^\s*(yes|y)\s*$') {
        Write-Host 'Not started. Nothing was downloaded or changed.'
        return
    }
}
if ($SourceCommit -cnotmatch '^[0-9a-f]{40}$' -or $SourceSha256 -cnotmatch '^[0-9a-f]{64}$') {
    throw 'This development launcher has no published source pin. Use the verified launcher from the official repository.'
}
$appData = [Environment]::GetFolderPath('LocalApplicationData')
if (!$appData) { throw 'Windows Local AppData is unavailable.' }
$parent = Assert-SHBootstrapLocalPath (Join-Path $appData 'SiliconHandoff\installer-source')
if ($RuntimeRoot) {
    $runtime = [IO.Path]::GetFullPath($RuntimeRoot).TrimEnd([char]92)
    if (($runtime + '\').StartsWith(($parent + '\'),[StringComparison]::OrdinalIgnoreCase) -or
        ($parent + '\').StartsWith(($runtime + '\'),[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose a runtime folder separate from the launcher scratch folder.'
    }
}
[void][IO.Directory]::CreateDirectory($parent)
$parent = Assert-SHBootstrapLocalPath $parent
$scratch = Join-Path $parent ('launch-' + [Guid]::NewGuid().ToString('N'))
[void](New-Item -Path $scratch -ItemType Directory -ErrorAction Stop)
$keepScratch = $false
try {
    $scratch = Assert-SHBootstrapLocalPath $scratch
    $archive = Join-Path $scratch 'source.zip'
    Write-Host ("Fetching the pinned Silicon Handoff installer source ({0})..." -f $SourceCommit.Substring(0,12))
    Receive-SHBootstrapArchive -Commit $SourceCommit -Destination $archive
    $install = Expand-SHBootstrapArchive -Archive $archive -Destination (Join-Path $scratch 'source') -Commit $SourceCommit -Digest $SourceSha256
    $settings = @{Components=if ($fullProfile) { 'full' } else { $selected -join ',' }}
    foreach ($name in @('RuntimeRoot','CtagsDirectory','ArtifactDirectory','WheelDirectory','EngineBinDirectory',
                         'OneApiVars','PythonExe','VisualStudioPath','WindowsSdkVersion')) {
        $value = Get-Variable -Name $name -ValueOnly
        if ($value) { $settings[$name] = $value }
    }
    if ($NonInteractive) { $settings.NonInteractive=$true }
    $settings.InstallMicrosoftBuildTools=[bool]$offerMicrosoft
    if ($OfflineArtifacts) { $settings.Offline=$true }
    if ($InstallerPlanOnly) { $settings.PlanOnly=$true }
    $settings.ReturnInstallResult=$true
    $receipt = $null
    & $install @settings | ForEach-Object {
        if ($_ -is [pscustomobject] -and $_.Kind -ceq 'silicon-handoff-install-result-v1' -and $_.Status -ceq 'installed') {
            $receipt = $_
        } else { Write-Output $_ }
    }
    if (!$InstallerPlanOnly -and $receipt) {
        $source = Assert-SHBootstrapLocalPath (Join-Path $scratch 'source')
        $kept = Join-Path $parent ('verified-' + $SourceCommit.Substring(0,12) + '-' + [Guid]::NewGuid().ToString('N'))
        try {
            $kept = Assert-SHBootstrapLocalPath $kept
            [IO.Directory]::Move($source,$kept)
        } catch {
            # Installation has already finished. Retain the verified source even if renaming fails.
            $keepScratch = $true
            $kept = $source
            Write-Warning 'The verified helper copy could not be renamed and remains in the isolated folder for this run.'
        }
        Write-Host "Verified setup helpers kept in: $kept"
        $verifiedRuntime = [string]$receipt.RuntimeRoot
        $testScript = Join-Path $kept 'scripts\Test-Install.ps1'
        Write-Host ("Verify the installation: & '{0}' -RuntimeRoot '{1}'" -f
            $testScript.Replace("'","''"),$verifiedRuntime.Replace("'","''"))
        foreach ($helper in @('Register-Project.ps1','Enable-Codex.ps1','Install-Wizard.ps1')) {
            $path = Join-Path $kept "scripts\$helper"
            if (Test-Path -LiteralPath $path -PathType Leaf) { Write-Host $path }
        }
    }
} finally {
    try {
        if ($keepScratch) {
            # Only this launcher's own ZIP is removed in the fallback case.
            $zipToRemove = Assert-SHBootstrapLocalPath (Join-Path $scratch 'source.zip')
            if (Test-Path -LiteralPath $zipToRemove -PathType Leaf) {
                Remove-Item -LiteralPath $zipToRemove -Force -ErrorAction Stop
            }
        } else { Remove-SHBootstrapScratch -Scratch $scratch -Parent $parent }
    } catch {
        Write-Warning 'The isolated launcher scratch folder could not be safely cleaned; installed files were not removed.'
    }
}
