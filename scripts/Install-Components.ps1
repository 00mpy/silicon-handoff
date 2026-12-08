# Shared selection contract for the Windows installer and optional GUI.
function Test-SHNet11Sdk {
    [CmdletBinding()]
    param([string]$DotNetExecutable)
    if (!$DotNetExecutable) {
        $command = Get-Command dotnet.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        $DotNetExecutable = if ($command) { $command.Source }
            else { Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'dotnet\dotnet.exe' }
    }
    if (!$DotNetExecutable -or !(Test-Path -LiteralPath $DotNetExecutable -PathType Leaf)) { return $false }
    $quiet = @{DOTNET_CLI_TELEMETRY_OPTOUT='1'; DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1';
        DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true'}
    $previous = @{}
    foreach ($name in $quiet.Keys) { $previous[$name] = [Environment]::GetEnvironmentVariable($name,'Process') }
    try {
        foreach ($name in $quiet.Keys) { [Environment]::SetEnvironmentVariable($name,$quiet[$name],'Process') }
        $sdks = @(& $DotNetExecutable --list-sdks 2>$null)
        return $LASTEXITCODE -eq 0 -and [bool]($sdks -match '^11\.0\.')
    } catch { return $false }
    finally {
        foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name,$previous[$name],'Process') }
    }
}

function Get-SHComponentCatalog {
    [CmdletBinding()]
    param([switch]$DotNetAvailable, [switch]$CtagsAvailable)
    [pscustomobject]@{ Id='core'; Label='Core runtime'; Required=$true; Default=$true;
        Detail='Local bridge, OpenCode, Bonsai and the exact supported engine (reuse or trusted prebuilt where available).'}
    [pscustomobject]@{ Id='npu'; Label='Intel NPU ranking'; Required=$false; Default=$true;
        Detail='Pinned embedding model and OpenVINO. Full profile detects supported Intel hardware before auto-setup.'}
    [pscustomobject]@{ Id='knowledge'; Label='Knowledge-assisted reviews'; Required=$false; Default=$true;
        Detail='Use checked-in decision evidence by default. Does not change curated notes or require an NPU.'}
    [pscustomobject]@{ Id='roslyn'; Label='Roslyn code graph'; Required=$false; Default=[bool]$DotNetAvailable;
        Detail='Build the .NET 11 C# graph helper. Basic indexing does not require the SDK.'}
    [pscustomobject]@{ Id='ctags'; Label='Universal Ctags'; Required=$false; Default=[bool]$CtagsAvailable;
        Detail='Use a trusted local portable kit supplied with -CtagsDirectory. No unsigned download.'}
    [pscustomobject]@{ Id='shortcut'; Label='Start Menu shortcut'; Required=$false; Default=$true;
        Detail='Create or update the shortcut for this runtime only.'}
}

function Resolve-SHComponentSelection {
    [CmdletBinding()]
    param([Parameter(Mandatory)][AllowEmptyString()][string]$Components, [switch]$DotNetAvailable,
          [switch]$CtagsAvailable)
    $catalog = @(Get-SHComponentCatalog -DotNetAvailable:$DotNetAvailable -CtagsAvailable:$CtagsAvailable)
    $inputIds = @($Components -split ',' | ForEach-Object { $_.Trim().ToLowerInvariant() })
    if ($inputIds.Count -eq 1 -and $inputIds[0] -eq 'full') {
        return @($catalog | Where-Object Default | Select-Object -ExpandProperty Id)
    }
    foreach ($id in $inputIds) {
        if (!$id -or $id -notin $catalog.Id) {
            throw 'Choose full or comma-separated IDs: core, npu, knowledge, roslyn, ctags, shortcut.'
        }
    }
    if ('ctags' -in $inputIds -and !$CtagsAvailable) {
        throw 'The Ctags component requires -CtagsDirectory containing a trusted Universal Ctags kit.'
    }
    @($catalog | Where-Object { $_.Required -or $_.Id -in $inputIds } | Select-Object -ExpandProperty Id)
}
