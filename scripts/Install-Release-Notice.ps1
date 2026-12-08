# Read-only release notice; the installer still uses the audited dependency pins in this checkout.
function Get-SHReleaseNotice {
    [CmdletBinding()]
    param(
        [string]$CheckoutPath = (Split-Path $PSScriptRoot -Parent),
        [string]$GitExecutable
    )

    # GitHub's latest endpoint omits drafts and prereleases. It returns metadata, not an installer.
    # https://docs.github.com/en/rest/releases/releases#get-the-latest-release
    $releasesPage = 'https://github.com/00mpy/silicon-handoff/releases'
    $tagPattern = '\Av?(?<version>(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8}))(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?\z'
    $notice = [pscustomobject]@{
        Status       = 'unavailable'
        Message      = 'Could not check GitHub for a Silicon Handoff release. Continuing with this checkout.'
        LocalTag     = $null
        PublishedTag = $null
        ReleaseUrl   = $releasesPage
    }

    $localVersion = $null
    try {
        if (!$GitExecutable) {
            $gitCommand = Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($gitCommand) { $GitExecutable = $gitCommand.Source }
        }
        if ($GitExecutable) {
            $root = [IO.Path]::TrimEndingDirectorySeparator((Resolve-Path -LiteralPath $CheckoutPath -ErrorAction Stop).ProviderPath)
            $gitRoot = & $GitExecutable --no-pager -C $root rev-parse --show-toplevel 2>$null
            if ($LASTEXITCODE -eq 0 -and $gitRoot -and
                [string]::Equals($root, [IO.Path]::GetFullPath($gitRoot), [StringComparison]::OrdinalIgnoreCase)) {
                $tags = & $GitExecutable --no-pager -C $root tag --points-at=HEAD 2>$null
                if ($LASTEXITCODE -eq 0) {
                    foreach ($tag in $tags) {
                        if ($tag.Length -le 80 -and $tag -match $tagPattern) {
                            $candidate = [version]$Matches.version
                            if (!$localVersion -or $candidate -gt $localVersion) {
                                $notice.LocalTag = $tag
                                $localVersion = $candidate
                            }
                        }
                    }
                }
            }
        }
    } catch {
        # Source ZIPs, missing Git, and incomplete local tag histories are not installer failures.
        $notice.LocalTag = $null
        $localVersion = $null
    }

    $shReleaseHttpStatus = 0
    try {
        $published = Invoke-RestMethod -Method Get -Uri 'https://api.github.com/repos/00mpy/silicon-handoff/releases/latest' -Headers @{
            Accept = 'application/vnd.github+json'
            'X-GitHub-Api-Version' = '2026-03-10'
        } -UserAgent 'Silicon-Handoff-Installer' -TimeoutSec 8 -MaximumRedirection 0 -SkipHttpErrorCheck -StatusCodeVariable shReleaseHttpStatus -ErrorAction Stop
    } catch {
        return $notice
    }
    if ($shReleaseHttpStatus -eq 404) {
        $notice.Status = 'no-release'
        $notice.Message = 'No published Silicon Handoff release was found on GitHub. Continuing with this checkout.'
        return $notice
    }
    if ($shReleaseHttpStatus -ne 200 -or $null -eq $published) { return $notice }

    $remoteTag = $published.PSObject.Properties['tag_name']
    $draft = $published.PSObject.Properties['draft']
    $prerelease = $published.PSObject.Properties['prerelease']
    if (!$remoteTag -or $remoteTag.Value -isnot [string] -or
        $remoteTag.Value.Length -gt 80 -or $remoteTag.Value -notmatch $tagPattern -or
        !$draft -or $draft.Value -isnot [bool] -or $draft.Value -or
        !$prerelease -or $prerelease.Value -isnot [bool] -or $prerelease.Value) {
        $notice.Status = 'unknown'
        $notice.Message = 'GitHub returned no comparable stable version tag. Continuing with this checkout.'
        return $notice
    }
    $remoteVersion = [version]$Matches.version
    $notice.PublishedTag = $remoteTag.Value
    $notice.ReleaseUrl = "$releasesPage/tag/$([Uri]::EscapeDataString($notice.PublishedTag))"
    if (!$localVersion) {
        $notice.Status = 'unknown'
        $notice.Message = "Latest published release: $($notice.PublishedTag). This checkout has no exact stable tag to compare."
    } elseif ($remoteVersion -gt $localVersion) {
        $notice.Status = 'newer'
        $notice.Message = "A newer Silicon Handoff release is available: $($notice.PublishedTag) (checkout: $($notice.LocalTag)). No update will be installed automatically."
    } elseif ($remoteVersion -lt $localVersion) {
        $notice.Status = 'local-ahead'
        $notice.Message = "Checkout tag $($notice.LocalTag) is newer than the published release $($notice.PublishedTag)."
    } else {
        $notice.Status = 'current'
        $notice.Message = "Checkout tag $($notice.LocalTag) matches the published release version."
    }
    return $notice
}
