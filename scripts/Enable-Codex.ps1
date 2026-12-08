[CmdletBinding()]
param([string]$RuntimeRoot = (Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime'))
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$python = Join-Path $RuntimeRoot 'NPU-Bench\2026-12-08-portable\venv\Scripts\python.exe'
$job = Join-Path $RuntimeRoot 'ReviewBridge\jobs-v2\job.py'
foreach ($p in @($python,$job)) {
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw 'Run Install.ps1 before connecting Codex.' }
    if ($p.Contains("'") -or $p.Contains([char]10) -or $p.Contains([char]13)) {
        throw 'Use an installation path without apostrophes or line breaks for these TOML literals.'
    }
}
@"
[mcp_servers.silicon_handoff]
command = '$python'
args = ['-I', '-B', '$job', 'mcp']
startup_timeout_sec = 15
tool_timeout_sec = 660
default_tools_approval_mode = 'prompt'
required = false
enabled_tools = ['run_local_ai_job']
"@
