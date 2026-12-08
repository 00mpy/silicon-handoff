# Official, pinned portable Windows build tools owned by one private runtime.
# Dot-source after Install-Dependencies.ps1 and Install-Plan.ps1.

function Get-SHNativeRelativePath {
    param([Parameter(Mandatory)][string]$Name)
    if ($Name.Length -gt 230 -or $Name -match '[\x00-\x1f<>:"|?*\\\uFFFD]') {
        throw 'A portable build tool archive contains an unsafe path.'
    }
    foreach ($part in $Name.Split('/')) {
        if (!$part -or $part -in @('.','..') -or $part.TrimEnd(' ','.') -cne $part -or
            $part -match '^(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\.|$)') {
            throw 'A portable build tool archive contains an unsafe path.'
        }
    }
    $Name
}

function Get-SHNativeToolSpec {
    param([Parameter(Mandatory)][string]$RuntimeRoot, [Parameter(Mandatory)]$Manifest,
          [ValidateSet('cmake','ninja')][string]$Id)
    $item = $Manifest.nativeTools.$Id
    if (!$item -or $item.version -cnotmatch '^[0-9]+\.[0-9]+\.[0-9]+$' -or
        $item.file -cnotmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,90}\.zip$' -or
        $item.sha256 -notmatch '^[0-9a-f]{64}$') {
        throw "The $Id portable tool pin is invalid."
    }
    $upstream = if ($Id -eq 'cmake') { 'Kitware/CMake' } else { 'ninja-build/ninja' }
    $url = "https://github.com/$upstream/releases/download/v$($item.version)/$($item.file)"
    if ($item.url -cne $url) { throw "The $Id artifact is not from its configured official release." }
    $relative = Get-SHNativeRelativePath $item.executable
    if (($relative.Split('/') | Select-Object -Last 1) -cne "$Id.exe") {
        throw "The $Id archive must declare its expected executable."
    }
    $parent = Join-Path $RuntimeRoot "tools\native\$Id"
    $kit = Join-Path $parent "v$($item.version)"
    $download = Join-Path $RuntimeRoot "downloads\native\$Id\v$($item.version)"
    [pscustomobject]@{
        Id=$Id; Name=if ($Id -eq 'cmake') { 'Portable CMake' } else { 'Portable Ninja' }
        Item=$item; Version=$item.version; Parent=$parent; Kit=$kit; Download=$download
        Relative=$relative; Executable=(Join-Path $kit $relative)
    }
}

function Get-SHNativeToolPaths {
    param([Parameter(Mandatory)][string]$RuntimeRoot, [Parameter(Mandatory)]$Manifest)
    [pscustomobject]@{
        CMake=(Get-SHNativeToolSpec -RuntimeRoot $RuntimeRoot -Manifest $Manifest -Id cmake).Executable
        Ninja=(Get-SHNativeToolSpec -RuntimeRoot $RuntimeRoot -Manifest $Manifest -Id ninja).Executable
    }
}

function Add-SHNativeArchiveDirectory {
    param($Dirs, $Files, [string]$Name)
    if ($Files.ContainsKey($Name) -or ($Dirs.ContainsKey($Name) -and $Dirs[$Name] -cne $Name)) {
        throw 'A portable build tool archive contains a path collision.'
    }
    $Dirs[$Name] = $Name
}

function Get-SHNativeArchiveIndex {
    param([Parameter(Mandatory)]$Zip, [Parameter(Mandatory)][string]$Executable)
    $files = [Collections.Generic.Dictionary[string,IO.Compression.ZipArchiveEntry]]::new([StringComparer]::OrdinalIgnoreCase)
    $dirs = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::OrdinalIgnoreCase)
    $explicitDirs = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    [long]$total = 0
    if (!$Zip.Entries.Count -or $Zip.Entries.Count -gt 16000) { throw 'The portable tool archive exceeds its entry limit.' }
    foreach ($entry in $Zip.Entries) {
        $directory = $entry.FullName.EndsWith('/', [StringComparison]::Ordinal)
        $core = if ($directory) { $entry.FullName.Substring(0,$entry.FullName.Length-1) } else { $entry.FullName }
        $name = Get-SHNativeRelativePath $core
        $unix = (($entry.ExternalAttributes -shr 16) -band 0xf000)
        $dos = $entry.ExternalAttributes -band 0xffff
        if (($dos -band [int][IO.FileAttributes]::ReparsePoint) -or
            (!$directory -and ($dos -band [int][IO.FileAttributes]::Directory)) -or
            ($directory -and $unix -notin @(0,0x4000)) -or (!$directory -and $unix -notin @(0,0x8000))) {
            throw 'A portable build tool archive contains a link or non-regular entry.'
        }
        $segments = $name.Split('/')
        $prefix = ''
        for ($i=0; $i -lt ($segments.Count-1); $i++) {
            $prefix = if ($prefix) { "$prefix/$($segments[$i])" } else { $segments[$i] }
            Add-SHNativeArchiveDirectory $dirs $files $prefix
        }
        if ($directory) {
            if ($entry.Length -ne 0 -or !$explicitDirs.Add($name)) {
                throw 'A portable build tool archive contains an invalid directory entry.'
            }
            Add-SHNativeArchiveDirectory $dirs $files $name
        } else {
            if ($files.ContainsKey($name) -or $dirs.ContainsKey($name)) {
                throw 'A portable build tool archive contains a path collision.'
            }
            $total += $entry.Length
            if ($entry.Length -gt 134217728 -or $total -gt 671088640) {
                throw 'The portable tool archive exceeds its unpacked size limit.'
            }
            $files.Add($name, $entry)
        }
    }
    if (!$files.ContainsKey($Executable) -or $files[$Executable].FullName -cne $Executable -or !$files[$Executable].Length) {
        throw 'The portable tool archive lacks its pinned executable.'
    }
    [pscustomobject]@{Files=$files; Directories=$dirs}
}

function Use-SHNativeArchive {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)]$Spec,
          [Parameter(Mandatory)][scriptblock]$Action)
    $item = Get-SHPlanItem $Path
    if (!$item -or !$item.Length -or $item.Length -gt 268435456) { throw 'The pinned tool archive is absent or oversized.' }
    $stream = [IO.File]::Open($item.FullName, 'Open', 'Read', 'Read')
    try {
        $digest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($stream))
        if ($digest -ine $Spec.Item.sha256) { throw 'The portable tool archive does not match the release SHA-256.' }
        $stream.Position = 0
        $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read, $true)
        try { & $Action (Get-SHNativeArchiveIndex -Zip $zip -Executable $Spec.Relative) }
        finally { $zip.Dispose() }
    } finally { $stream.Dispose() }
}

function Assert-SHNativeKit {
    param([Parameter(Mandatory)][string]$Directory, [Parameter(Mandatory)]$Index)
    $base = (Get-SHPlanItem $Directory -Directory).FullName
    if (!$base) { throw 'The portable tool installation was not found.' }
    $queue = [Collections.Generic.Queue[string]]::new()
    $queue.Enqueue($base)
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $seenDirs = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    while ($queue.Count) {
        $sub = $queue.Dequeue()
        foreach ($entry in (Get-ChildItem -LiteralPath $sub -Force -ErrorAction Stop)) {
            if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
                (!$entry.PSIsContainer -and $entry.LinkType -eq 'HardLink')) {
                throw 'The portable tool installation contains a link.'
            }
            $name = [IO.Path]::GetRelativePath($base, $entry.FullName).Replace([char]92,[char]47)
            if ($entry.PSIsContainer) {
                if (!$Index.Directories.ContainsKey($name) -or $Index.Directories[$name] -cne $name -or !$seenDirs.Add($name)) {
                    throw 'The portable tool installation differs from the verified archive.'
                }
                $queue.Enqueue($entry.FullName)
                continue
            }
            if (!$Index.Files.ContainsKey($name) -or $Index.Files[$name].FullName -cne $name -or !$seen.Add($name)) {
                throw 'The portable tool installation differs from the verified archive.'
            }
            $source = $Index.Files[$name]
            if ($source.Length -ne $entry.Length) { throw 'A portable tool file differs from the verified archive.' }
            $expected = $source.Open()
            try { $archiveHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($expected)) }
            finally { $expected.Dispose() }
            $actual = [IO.File]::Open($entry.FullName, 'Open', 'Read', 'Read')
            try { $fileHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($actual)) }
            finally { $actual.Dispose() }
            if ($archiveHash -cne $fileHash) { throw 'A portable tool file differs from the verified archive.' }
        }
    }
    if ($seen.Count -ne $Index.Files.Count -or $seenDirs.Count -ne $Index.Directories.Count) {
        throw 'The portable tool installation is incomplete.'
    }
}

function Expand-SHNativeKit {
    param([Parameter(Mandatory)]$Spec, [Parameter(Mandatory)]$Index)
    if (Get-SHPlanItem $Spec.Kit -Directory) { throw 'The portable build kit already exists; refusing to overwrite it.' }
    [void][IO.Directory]::CreateDirectory($Spec.Parent)
    $parent = (Get-SHPlanItem $Spec.Parent -Directory).FullName
    $stage = Join-Path $parent ('.stage-' + [Guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $stage) { throw 'The private extraction location unexpectedly exists.' }
    $null = New-Item -Path $stage -ItemType Directory -ErrorAction Stop
    try {
        $stage = (Get-SHPlanItem $stage -Directory).FullName
        foreach ($dir in $Index.Directories.Values) {
            [void][IO.Directory]::CreateDirectory((Join-Path $stage $dir))
        }
        foreach ($entry in $Index.Files.Values) {
            $dest = Join-Path $stage $entry.FullName
            $inputEntry = $entry.Open()
            try {
                $output = [IO.File]::Open($dest, 'CreateNew', 'Write', 'None')
                try { $inputEntry.CopyTo($output) } finally { $output.Dispose() }
            } finally { $inputEntry.Dispose() }
        }
        Assert-SHNativeKit -Directory $stage -Index $Index
        [IO.Directory]::Move($stage, $Spec.Kit)
    } catch {
        throw 'Portable tool extraction was not activated. A private temporary extraction directory may remain; no prior kit was overwritten.'
    }
}

function Get-SHNativeToolPlan {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$RuntimeRoot, [Parameter(Mandatory)]$Manifest,
          [string]$ArtifactDirectory, [switch]$Offline)
    foreach ($id in @('cmake','ninja')) {
        $tool = Get-SHNativeToolSpec -RuntimeRoot $RuntimeRoot -Manifest $Manifest -Id $id
        $target = "Windows x64 $($tool.Version)"
        $kit = Get-SHPlanItem $tool.Kit -Directory
        $cache = Get-SHPlanItem (Join-Path $tool.Download $tool.Item.file)
        $supplied = if (!$cache -and $ArtifactDirectory) { Get-SHPlanItem (Join-Path $ArtifactDirectory $tool.Item.file) }
        $archive = if ($cache) { $cache } else { $supplied }
        if ($archive) {
            try {
                if ($kit) { Use-SHNativeArchive -Path $archive.FullName -Spec $tool -Action { param($index) Assert-SHNativeKit -Directory $kit.FullName -Index $index } }
                else { Use-SHNativeArchive -Path $archive.FullName -Spec $tool -Action { param($index) } }
            } catch {
                New-SHInstallRow $id $tool.Name blocked 'Archive or pinned kit failed verification' $target 'Choose a new runtime or supply an intact archive. Existing files will not be overwritten.'
                continue
            }
        } elseif ($Offline) {
            New-SHInstallRow $id $tool.Name blocked 'Pinned archive unavailable offline' $target "Supply $($tool.Item.file) in -ArtifactDirectory or keep the verified archive in the runtime cache."
            continue
        }
        if ($kit -and $archive) {
            New-SHInstallRow $id $tool.Name reuse 'Kit verified against pinned archive' $target 'No download or overwrite.'
            continue
        }
        if ($kit) {
            New-SHInstallRow $id $tool.Name new 'Kit present, evidence archive absent' $target 'Retrieve only the pinned archive and verify the existing kit; never overwrite the kit.'
            continue
        }
        $prior = if (Get-SHPlanItem $tool.Parent -Directory) {
            @(Get-ChildItem -LiteralPath $tool.Parent -Directory -Filter 'v*' |
                Where-Object { $_.Name -cmatch '^v[0-9]+\.[0-9]+\.[0-9]+$' } |
                Sort-Object Name | Select-Object -First 3 -ExpandProperty Name) -join ', '
        }
        if ($prior) {
            New-SHInstallRow $id $tool.Name replace $prior $target 'Add the new pinned kit alongside earlier versions; older kits are retained.' update
        } else {
            New-SHInstallRow $id $tool.Name new 'No installed kit' $target 'Install the publisher-pinned portable kit privately; no system PATH or SDK change.'
        }
    }
}

function Install-SHNativeTools {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$RuntimeRoot, [Parameter(Mandatory)]$Manifest,
          [string]$ArtifactDirectory, [switch]$Offline)
    foreach ($id in @('cmake','ninja')) {
        $tool = Get-SHNativeToolSpec -RuntimeRoot $RuntimeRoot -Manifest $Manifest -Id $id
        $null = Get-SHPlanItem $tool.Kit -Directory
        $null = Get-SHPlanItem (Join-Path $tool.Download $tool.Item.file)
        if ($ArtifactDirectory) { $null = Get-SHPlanItem (Join-Path $ArtifactDirectory $tool.Item.file) }
        $archive = Receive-SHArtifact -Item $tool.Item -Directory $tool.Download -ArtifactDirectory $ArtifactDirectory -Offline:$Offline
        Use-SHNativeArchive -Path $archive -Spec $tool -Action {
            param($index)
            if (Get-SHPlanItem $tool.Kit -Directory) { Assert-SHNativeKit -Directory $tool.Kit -Index $index }
            else { Expand-SHNativeKit -Spec $tool -Index $index }
        }
    }
    Get-SHNativeToolPaths -RuntimeRoot $RuntimeRoot -Manifest $Manifest
}
