#requires -Version 5.1
[CmdletBinding()]
param([switch]$Json,[string]$TargetPath)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Hardware-Profile.ps1')
$profileResult = Get-SHHardwareProfile -TargetPath $TargetPath
if ($Json) { $profileResult | ConvertTo-Json -Depth 8 }
else { Show-SHHardwareProfile -Profile $profileResult -Full }
