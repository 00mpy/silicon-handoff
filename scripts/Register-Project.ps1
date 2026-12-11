[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]{1,42}$')][string]$Id,
    [Parameter(Mandatory)][string]$Path,
    [string]$RuntimeRoot = (Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($Id -eq 'job-fixture') { throw 'job-fixture is reserved for the bundled test repository.' }
$bridge = Join-Path $RuntimeRoot 'ReviewBridge'
if (-not (Test-Path -LiteralPath (Join-Path $bridge 'jobs-v2\job.py') -PathType Leaf)) {
    throw 'The runtime does not appear installed. Run Install.ps1 first.'
}
$root = (Resolve-Path -LiteralPath $Path).ProviderPath
$top = & git -C $root -c core.fsmonitor=false rev-parse --show-toplevel
if ($LASTEXITCODE -ne 0 -or [IO.Path]::GetFullPath($top.Trim()) -ne [IO.Path]::GetFullPath($root)) {
    throw 'Use the exact root of an existing trusted local Git worktree.'
}
$file = Join-Path $bridge 'projects.json'
$lock = [IO.File]::Open((Join-Path $bridge 'registry.lock'), 'OpenOrCreate','ReadWrite','None')
try {
    $data = @{}
    if (Test-Path -LiteralPath $file -PathType Leaf) {
        $existing = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
        if ($null -eq $existing -or $existing -isnot [PSCustomObject]) { throw 'Local registry is invalid.' }
        foreach ($prop in $existing.PSObject.Properties) { $data[$prop.Name] = $prop.Value }
    }
    if ($data.ContainsKey($Id) -and $data[$Id] -ne $root) {
        throw 'That ID is already registered to another checkout. Choose a different ID.'
    }
    if (-not $data.ContainsKey($Id) -and $data.Count -ge 32) { throw 'Registry is full (32 projects).' }
    if ($PSCmdlet.ShouldProcess($Id, 'Register this trusted checkout locally')) {
        $data[$Id] = $root
        $temp = Join-Path $bridge ('.registry-' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [IO.File]::WriteAllText($temp, ($data | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
            if ([IO.File]::Exists($file)) {
                # The PowerShell binder coerces $null to an empty backup path.
                [IO.File]::Replace($temp, $file, [NullString]::Value)
            } else { [IO.File]::Move($temp, $file) }
        } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
        Write-Output "Registered $Id locally."
    }
} finally { $lock.Dispose() }
