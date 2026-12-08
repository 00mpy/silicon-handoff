#requires -Version 7.2
[CmdletBinding()]
param([ValidateSet('Index','History','Both')][string]$Scope='Both',
      [string]$PythonExe)
$ErrorActionPreference='Stop'
if (-not $PythonExe) {
    $cmd=Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { $PythonExe=$cmd.Source; $prefix=@('-3') }
    else { $PythonExe=(Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source; $prefix=@() }
} else { $prefix=@() }
$repo = Split-Path -Parent $PSScriptRoot
& $PythonExe @prefix -I -B (Join-Path $PSScriptRoot 'audit_public.py') --repo $repo --scope $Scope
exit $LASTEXITCODE
