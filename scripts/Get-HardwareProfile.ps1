#requires -Version 5.1
<#
.SYNOPSIS
Print a read-only Windows hardware profile and recommend models and workload roles.
.DESCRIPTION
The default uses a bundled catalog offline. CheckModelSources optionally reads exact
public model file metadata from Hugging Face; it sends no hardware or project data.
It never installs a dependency, downloads a model, or starts a runtime.
.EXAMPLE
.\Get-HardwareProfile.ps1
.EXAMPLE
.\Get-HardwareProfile.ps1 -Json -CheckModelSources
#>
[CmdletBinding()]
param([switch]$Json,[string]$TargetPath,[Alias('SearchModels')][switch]$CheckModelSources)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Hardware-Profile.ps1')
. (Join-Path $PSScriptRoot 'Hardware-Profile.Models.ps1')
$profileResult = Get-SHHardwareProfile -TargetPath $TargetPath
$advice = Get-SHModelRecommendations -Profile $profileResult -CheckModelSources:$CheckModelSources
$profileResult | Add-Member -NotePropertyName ModelRecommendations -NotePropertyValue $advice
if ($Json) { $profileResult | ConvertTo-Json -Depth 12 }
else {
    Show-SHHardwareProfile -Profile $profileResult -Full
    Show-SHModelRecommendations -Report $advice
}
