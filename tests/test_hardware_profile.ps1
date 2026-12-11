#requires -Version 5.1
[CmdletBinding()]
param([switch]$Live)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
. (Join-Path $repo 'scripts\Hardware-Profile.ps1')
function Assert-Profile([bool]$Pass,[string]$Message) { if (!$Pass) { throw $Message } }

$adapterIntel = [pscustomobject]@{ Name='Intel Arc B390'; VendorId=0x8086; DeviceId=0xB080; SubsystemId=0xAABB1234L
    Uma=$true; DedicatedVideoBytes=128MB; DedicatedSystemBytes=0; SharedSystemLimitBytes=16GB
    LocalBudgetBytes=15GB; NonLocalBudgetBytes=0; CounterKey='luid_intel' }
$adapterNvidia = [pscustomobject]@{ Name='NVIDIA GeForce RTX 2080 Ti'; VendorId=0x10DE; DeviceId=0x1E07; SubsystemId=0x9ABC5678L
    Uma=$false; DedicatedVideoBytes=11GB; DedicatedSystemBytes=0; SharedSystemLimitBytes=24GB
    LocalBudgetBytes=10GB; NonLocalBudgetBytes=18GB; CounterKey='luid_nvidia' }
$adapterAmd = [pscustomobject]@{ Name='AMD Radeon RX 7900 XTX'; VendorId=0x1002; DeviceId=0x744C; SubsystemId=0
    Uma=$false; DedicatedVideoBytes=24GB; DedicatedSystemBytes=0; SharedSystemLimitBytes=24GB
    LocalBudgetBytes=22GB; NonLocalBudgetBytes=18GB; CounterKey='luid_amd' }
$video = @(
    [pscustomobject]@{ Name='Intel Arc B390'; PNPDeviceID='PCI\VEN_8086&DEV_B080&SUBSYS_AABB1234&REV_00\private-instance'; DriverVersion='32.0.101.8000'; ConfigManagerErrorCode=0 }
    [pscustomobject]@{ Name='NVIDIA GeForce RTX 2080 Ti'; PNPDeviceID='PCI\VEN_10DE&DEV_1E07&SUBSYS_9ABC5678\private-instance'; DriverVersion='32.0.15.9876'; ConfigManagerErrorCode=0 }
    [pscustomobject]@{ Name='Microsoft Remote Display Adapter'; PNPDeviceID='ROOT\RDP'; DriverVersion='1.0'; ConfigManagerErrorCode=0 }
)
$counters = @(
    [pscustomobject]@{ Name='luid_intel'; DedicatedUsage=0; SharedUsage=5GB }
    [pscustomobject]@{ Name='luid_nvidia'; DedicatedUsage=2GB; SharedUsage=200MB }
)
$gpus = @(ConvertTo-SHGraphics @($adapterIntel,$adapterNvidia) $video $counters)
Assert-Profile ($gpus.Count -eq 2) 'Display enumeration duplicated or included a remote adapter.'
Assert-Profile ($gpus[0].Family -eq 'Arc' -and $gpus[0].Kind -eq 'integrated' -and $gpus[0].SharedSystemLimitBytes -eq 16GB -and
    $gpus[0].AdapterSharedUsageBytes -eq 5GB -and $null -eq $gpus[0].EstimatedFreeDedicatedBytes) 'UMA data was incorrectly treated as independent VRAM.'
Assert-Profile ($gpus[1].Kind -eq 'dedicated' -and $gpus[1].DedicatedVideoBytes -eq 11GB -and
    $gpus[1].EstimatedFreeDedicatedBytes -eq 9GB -and $gpus[1].DriverVersion -eq '32.0.15.9876') 'Dedicated VRAM, free estimate, or driver was wrong.'
$bound = @(ConvertTo-SHGraphics @($adapterAmd) @() @([pscustomobject]@{ Name='luid_amd'; DedicatedUsage=25GB; SharedUsage=0 }))
Assert-Profile ($bound[0].DedicatedVideoBytes -eq 24GB -and $null -eq $bound[0].EstimatedFreeDedicatedBytes) 'Inconsistent counters must not become a fake free-memory estimate.'
$fallback = @(ConvertTo-SHGraphics @() $video @())
Assert-Profile ($fallback.Count -eq 2 -and $fallback[0].Kind -eq 'unknown' -and $null -eq $fallback[0].DedicatedVideoBytes) 'Fallback pretended to know memory or device type.'
$basic = @(ConvertTo-SHGraphics @() @([pscustomobject]@{
    Name='Microsoft Basic Display Adapter'; PNPDeviceID='PCI\VEN_10DE&DEV_1E07\private-instance'; DriverVersion='1.0'; ConfigManagerErrorCode=28
}) @())
Assert-Profile ($basic.Count -eq 1 -and $basic[0].Vendor -eq 'NVIDIA' -and $basic[0].WindowsProblemCode -eq 28) 'Show real PCI hardware even with only the generic display driver.'
$gpusLive = @($gpus)
$npu = [pscustomobject]@{ Name='Intel(R) NPU'; Present=$true; PNPClass='ComputeAccelerator'; PNPDeviceID='PCI\VEN_8086&DEV_0001\private-instance'; ConfigManagerErrorCode=0 }
$disabled = [pscustomobject]@{ Name='AMD Ryzen AI NPU'; Present=$true; PNPClass='ComputeAccelerator'; PNPDeviceID='PCI\VEN_1022&DEV_0001\private-instance'; ConfigManagerErrorCode=22 }
$phantom = [pscustomobject]@{ Name='Intel NPU Phantom'; Present=$false; PNPClass='ComputeAccelerator'; PNPDeviceID='PCI\VEN_8086&DEV_0001\old-instance'; ConfigManagerErrorCode=0 }
$driver = [pscustomobject]@{ DeviceID=$npu.PNPDeviceID; DriverVersion='32.0.100.5000' }
$accel = @(ConvertTo-SHAccelerators @($npu,$disabled,$phantom) @($driver))
Assert-Profile ($accel.Count -eq 2 -and $accel[0].DriverVersion -eq $driver.DriverVersion -and
    $accel[0].State -eq 'windows-ready' -and $accel[1].State -eq 'device-problem') 'NPU readiness, driver or presence was classified incorrectly.'
$inventory = [pscustomobject]@{ Windows=[pscustomobject]@{PendingReboot=$true}; Graphics=$gpusLive
    GraphicsProbe='DXGI'; Accelerators=$accel }
$plan = Get-SHHandoffPlan $inventory
Assert-Profile ($plan.AutoIntelNpu -and $plan.IntelGpuCandidate -and !$plan.AlternateGpuOnly -and
    ($plan.Routes.Runtime -match 'CUDA') -and ($plan.ManualTasks.When -match 'pending')) 'Mixed GPU/NPU or reboot plan was wrong.'
$inventory.Graphics = @($bound)
$inventory.Accelerators = @($accel[1])
$alt = Get-SHHandoffPlan $inventory
Assert-Profile ($alt.AlternateGpuOnly -and !$alt.AutoIntelNpu -and
    $alt.Routes[1].Runtime -match 'Radeon' -and $alt.ScriptedPrerequisites -notmatch 'oneAPI') 'AMD-only inventory should not plan an Intel install.'
$brokenIntel = $gpusLive[0].PSObject.Copy()
$brokenIntel.WindowsProblemCode = 28
$inventory.Graphics = @($bound[0],$brokenIntel)
Assert-Profile ((Get-SHHandoffPlan $inventory).AlternateGpuOnly) 'A disabled Intel GPU does not qualify a working AMD adapter for Intel setup.'
$inventory.Graphics = @()
$inventory.GraphicsProbe = 'Windows inventory (memory unavailable)'
Assert-Profile (!(Get-SHHandoffPlan $inventory).AlternateGpuOnly) 'A failed probe falsely concluded there is no supported hardware.'
$json = @($gpus,$accel) | ConvertTo-Json -Depth 6
Assert-Profile ($json -notmatch 'private-instance|old-instance|luid_') 'Device instance or counter ID leaked in output.'

if ($Live) {
    $scan = & (Join-Path $repo 'scripts\Get-HardwareProfile.ps1') -Json | ConvertFrom-Json
    Assert-Profile ($scan.SchemaVersion -eq 1 -and $scan.Cpu.Count -gt 0 -and $scan.Memory.InstalledBytes -gt 0) 'Windows inventory smoke test failed.'
    Assert-Profile ($scan.GraphicsProbe -eq 'DXGI') 'Native DXGI probe failed on the smoke test host.'
    Assert-Profile (!($scan.Graphics | Where-Object ComputeVerified)) 'Read-only enumeration claimed an inference test.'
    $entry = Join-Path $repo 'scripts\Install.ps1'
    $lines = @(& $entry -ProfileOnly 6>&1) -join [Environment]::NewLine
    Assert-Profile ($lines -match 'hardware preflight' -and $lines -match 'Manual steps' -and $lines -notmatch 'Installation files ready') 'Installer profile mode did not end before setup.'
}
'Hardware profile tests passed.'
