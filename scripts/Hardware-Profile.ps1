# Shared by the standalone profile and Install.ps1. No prerequisites are installed here.
function Get-SHProbeCim {
    param([string]$Name, [string]$Filter, [string[]]$Property, [Collections.Generic.List[string]]$Warnings)
    try {
        $query = @{ ClassName=$Name; ErrorAction='Stop'; OperationTimeoutSec=6; Property=$Property }
        if ($Filter) { $query.Filter = $Filter }
        Get-CimInstance @query
    } catch { $Warnings.Add("$Name could not be read. Fields from that source are unknown.") }
}

function ConvertTo-SHPciKey([string]$PnpId) {
    # Drop the instance suffix: no per-device serials or machine identifiers.
    if ($PnpId -match '^PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})(?:&SUBSYS_([0-9A-F]{8}))?') {
        return ('{0}:{1}:{2}' -f $Matches[1],$Matches[2],$Matches[3]).ToUpperInvariant()
    }
}

function Get-SHAdapterBrand([string]$Vendor, [string]$Name) {
    switch ($Vendor) {
        '8086' { return 'Intel' }
        '10DE' { return 'NVIDIA' }
        { $_ -in @('1002','1022') } { return 'AMD' }
        '5143' { return 'Qualcomm' }
    }
    if ($Name -match '\bIntel\b') { return 'Intel' }
    if ($Name -match '\bNVIDIA\b') { return 'NVIDIA' }
    if ($Name -match '\b(AMD|Radeon)\b') { return 'AMD' }
    if ($Name -match '\b(Qualcomm|Adreno)\b') { return 'Qualcomm' }
    return 'Other'
}

function ConvertTo-SHGraphics {
    param([object[]]$Adapters, [object[]]$WindowsVideo, [object[]]$MemoryCounters)
    $remaining = [Collections.Generic.List[object]]::new()
    foreach ($v in $WindowsVideo) {
        $placeholder = $v.Name -match 'Microsoft.*(Basic|Remote|Render)|Indirect Display|Virtual Display'
        if ($v.Name -and (!$placeholder -or (ConvertTo-SHPciKey $v.PNPDeviceID))) { $remaining.Add($v) }
    }
    foreach ($adapter in $Adapters) {
        $vendor = '{0:X4}' -f $adapter.VendorId
        $chip = '{0:X4}' -f $adapter.DeviceId
        $key = '{0}:{1}:{2:X8}' -f $vendor,$chip,$adapter.SubsystemId
        $windowsMatch = @($WindowsVideo | Where-Object { (ConvertTo-SHPciKey $_.PNPDeviceID) -eq $key })
        if (!$windowsMatch.Count) { $windowsMatch = @($WindowsVideo | Where-Object { $_.Name -eq $adapter.Name }) }
        $versions = @($windowsMatch | ForEach-Object DriverVersion | Where-Object { $_ } | Select-Object -Unique)
        foreach ($match in $windowsMatch) { [void]$remaining.Remove($match) }
        $brand = Get-SHAdapterBrand $vendor $adapter.Name
        $type = if ($null -eq $adapter.Uma) { 'unknown' } elseif ($adapter.Uma) { 'integrated' } else { 'dedicated' }
        $problems = @($windowsMatch | ForEach-Object { $_.ConfigManagerErrorCode } | Where-Object { $null -ne $_ } | Select-Object -Unique)
        $sample = $null
        if ($adapter.CounterKey) {
            $samples = @($MemoryCounters | Where-Object Name -EQ $adapter.CounterKey)
            if ($samples.Count -eq 1) { $sample = $samples[0] }
        }
        $estimatedFree = if ($type -eq 'dedicated' -and $adapter.DedicatedVideoBytes -gt 0 -and $sample -and
            $null -ne $sample.DedicatedUsage -and [uint64]$sample.DedicatedUsage -le $adapter.DedicatedVideoBytes) {
            $adapter.DedicatedVideoBytes - [uint64]$sample.DedicatedUsage
        }
        [pscustomobject][ordered]@{
            Name=$adapter.Name; Vendor=$brand; PciVendor=$vendor; PciDevice=$chip
            Subsystem=('{0:X8}' -f $adapter.SubsystemId)
            Family=$(if ($brand -eq 'Intel' -and $adapter.Name -match '\bArc\b') {'Arc'} else {$null})
            Kind=$type; DriverVersion=$(if ($versions.Count -eq 1) {$versions[0]} else {$null})
            WindowsProblemCode=$(if ($problems.Count -eq 1) {$problems[0]} else {$null})
            DedicatedVideoBytes=$adapter.DedicatedVideoBytes; DedicatedSystemBytes=$adapter.DedicatedSystemBytes
            SharedSystemLimitBytes=$adapter.SharedSystemLimitBytes
            DxgiLocalBudgetBytes=$adapter.LocalBudgetBytes; DxgiNonLocalBudgetBytes=$adapter.NonLocalBudgetBytes
            AdapterDedicatedUsageBytes=$sample.DedicatedUsage; AdapterSharedUsageBytes=$sample.SharedUsage
            EstimatedFreeDedicatedBytes=$estimatedFree
            Source='DXGI'; ComputeVerified=$false
        }
    }
    foreach ($v in $remaining) {
        $key = ConvertTo-SHPciKey $v.PNPDeviceID
        $parts = if ($key) { $key -split ':' } else { @($null,$null,$null) }
        $brand = Get-SHAdapterBrand $parts[0] $v.Name
        [pscustomobject][ordered]@{
            Name=$v.Name; Vendor=$brand; PciVendor=$parts[0]; PciDevice=$parts[1]; Subsystem=$parts[2]
            Family=$(if ($brand -eq 'Intel' -and $v.Name -match '\bArc\b') {'Arc'} else {$null})
            Kind='unknown'; DriverVersion=$v.DriverVersion; WindowsProblemCode=$v.ConfigManagerErrorCode
            DedicatedVideoBytes=$null; DedicatedSystemBytes=$null; SharedSystemLimitBytes=$null
            DxgiLocalBudgetBytes=$null; DxgiNonLocalBudgetBytes=$null
            AdapterDedicatedUsageBytes=$null; AdapterSharedUsageBytes=$null; EstimatedFreeDedicatedBytes=$null
            Source='Windows device inventory'; ComputeVerified=$false
        }
    }
}

function ConvertTo-SHAccelerators {
    param([object[]]$Devices, [object[]]$Drivers)
    foreach ($dev in $Devices) {
        if ($dev.Present -eq $false -or $dev.PNPClass -eq 'Display') { continue }
        $name = [string]$dev.Name
        $class = [string]$dev.PNPClass
        if ($class -ne 'NeuralProcessor' -and
            $name -notmatch '(?i)\b(NPU|AI Boost|Neural (Processing|Processor)|Hexagon|Ryzen AI|AMD IPU)\b') { continue }
        if ($name -match '\b(SDK|Software Component|Extension|Service|Runtime|Virtual)\b') { continue }
        $brand = if ($name -match 'Intel|AI Boost' -or $dev.PNPDeviceID -match '^PCI\\VEN_8086&') { 'Intel' }
            elseif ($name -match 'AMD|Ryzen AI' -or $dev.PNPDeviceID -match '^PCI\\VEN_(1002|1022)&') { 'AMD' }
            elseif ($name -match 'Qualcomm|Hexagon') { 'Qualcomm' } else { 'Other' }
        $driver = $Drivers | Where-Object { $_.DeviceID -eq $dev.PNPDeviceID } | Select-Object -First 1
        [pscustomobject][ordered]@{
            Name=$name; Vendor=$brand; DeviceClass=$class; Present=$dev.Present
            WindowsProblemCode=$dev.ConfigManagerErrorCode; DriverVersion=$driver.DriverVersion
            State=$(if ($null -eq $dev.ConfigManagerErrorCode) {'status-unknown'} elseif ($dev.ConfigManagerErrorCode -eq 0) {'windows-ready'} else {'device-problem'})
            RuntimeVerified=$false
        }
    }
}

function Get-SHHandoffPlan {
    param([Parameter(Mandatory)]$Profile)
    $routes = [Collections.Generic.List[object]]::new()
    $manual = [Collections.Generic.List[object]]::new()
    $setup = [Collections.Generic.List[string]]::new()
    $setup.Add('Core: Git, x64 CPython with pip/venv/Tk, and VC++ x64 runtime; install or reuse reviewed dependencies.')
    $setup.Add('Optional source graph: .NET SDK only for Roslyn; lightweight tracked-file graph needs no Roslyn.')
    $routes.Add([pscustomobject]@{ Device='CPU'; Runtime='Bridge parsing, indexing and fallback ranking'; State='available-if-core-installed' })
    $intel = @($Profile.Graphics | Where-Object Vendor -EQ 'Intel')
    $availableIntel = @($intel | Where-Object { !$_.WindowsProblemCode -and $_.Name -notmatch 'Microsoft Basic Display' })
    $nativeAlternate = @($Profile.Graphics | Where-Object { $_.Source -eq 'DXGI' -and $_.Vendor -in @('AMD','NVIDIA','Qualcomm') })
    $intelNpu = @($Profile.Accelerators | Where-Object {
        $_.Vendor -eq 'Intel' -and $_.Present -eq $true -and $_.State -eq 'windows-ready'
    })
    $manual.Add([pscustomobject]@{ When='If installing or updating host prerequisites'; Task='Approve the proposed packages and Windows UAC prompts. Restart Windows only if the vendor installer or Windows requests it.' })
    if ($Profile.Windows.PendingReboot) {
        $manual.Add([pscustomobject]@{ When='Windows reports a pending update restart'; Task='Save your work, restart at a convenient time, then run setup again.' })
    }
    if ($intel.Count) {
        $setup.Add('Intel engine: approved oneAPI SYCL runtime, oneMKL, TBB, OpenMP and Intel GPU oneDNN.')
        $setup.Add('Intel engine source build only: pinned standalone CMake/Ninja, oneAPI DPC++ and development libraries, MSVC x64 and compatible Windows SDK.')
    }
    foreach ($gpu in $Profile.Graphics) {
        $state = 'alternate-backend-not-installed'
        switch ($gpu.Vendor) {
            'Intel' {
                $runtime = 'Intel SYCL (current installer; verify exact GPU with the engine)'
                $state = if ($gpu.Kind -eq 'unknown') {'needs-device-verification'} else {'current-installer-candidate'}
            }
            'NVIDIA' { $runtime = 'CUDA-capable driver and CUDA engine; CUDA Toolkit/MSVC only for a matching source build' }
            'AMD' { $runtime = 'Supported Radeon driver and matching HIP engine, or a verified Vulkan engine; HIP SDK only when needed by that build' }
            default { $runtime = 'Separate verified backend required; detection does not imply compute support' }
        }
        if ($gpu.WindowsProblemCode -or !$gpu.DriverVersion -or $gpu.Name -match 'Microsoft Basic Display') {
            $manual.Add([pscustomobject]@{ When=$gpu.Name; Task='Check Device Manager. Use Windows Update or an approved OEM/vendor driver if the adapter lacks a working driver, then re-profile.' })
            if ($gpu.WindowsProblemCode) { $state = 'device-problem' }
        }
        $routes.Add([pscustomobject]@{ Device=$gpu.Name; Runtime=$runtime; State=$state })
    }
    if ($intelNpu.Count) {
        $setup.Add('Intel NPU: private pinned OpenVINO and embedding model; setup defaults to NPU for eligible work after validation.')
    }
    foreach ($dev in $Profile.Accelerators) {
        if ($dev.Vendor -eq 'Intel') {
            $runtime = 'OpenVINO NPU and embedding model for semantic ranking, not Bonsai generation'
            $state = if ($dev.State -eq 'windows-ready') {'current-installer-candidate'} else {'needs-device-verification'}
        } else {
            $runtime = 'Vendor-specific NPU runtime needed; Intel OpenVINO NPU steps do not provision this device'
            $state = 'alternate-backend-not-installed'
        }
        if ($dev.State -ne 'windows-ready') {
            $manual.Add([pscustomobject]@{ When=$dev.Name; Task='Check Device Manager and install or repair the OEM NPU driver if needed, then re-profile.' })
        }
        $routes.Add([pscustomobject]@{ Device=$dev.Name; Runtime=$runtime; State=$state })
    }
    if ($Profile.Graphics.Count -gt 1 -or !$intel.Count -or !$intelNpu.Count) {
        $manual.Add([pscustomobject]@{ When='If a physically present GPU or NPU is not listed'; Task='Check the cable, enclosure power and Thunderbolt/USB4 approval for an eGPU. Check UEFI/BIOS or OEM hybrid graphics settings only if the missing device is meant to be enabled. Re-profile after reboot or reconnect.' })
    }
    if ($intel | Where-Object Kind -NE 'dedicated') {
        $manual.Add([pscustomobject]@{ When='If a model does not fit on integrated Intel graphics'; Task='Check the OEM/Intel graphics memory setting where available. Do not copy the 18 GiB laptop setting to other machines. Leave headroom for Windows, KV cache, and devices using RAM.' })
    }
    [pscustomobject][ordered]@{
        Routes=@($routes.ToArray()); ScriptedPrerequisites=@($setup.ToArray()); ManualTasks=@($manual.ToArray())
        AutoIntelNpu=($intelNpu.Count -gt 0); IntelGpuCandidate=($availableIntel.Count -gt 0)
        AlternateGpuOnly=($Profile.GraphicsProbe -eq 'DXGI' -and $nativeAlternate.Count -gt 0 -and !$availableIntel.Count)
    }
}

function Get-SHHardwareProfile {
    param([string]$TargetPath)
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'This hardware profile runs on Windows.' }
    $issues = [Collections.Generic.List[string]]::new()
    $os = Get-SHProbeCim Win32_OperatingSystem -Property @('Caption','BuildNumber','TotalVisibleMemorySize','FreePhysicalMemory') -Warnings $issues | Select-Object -First 1
    $system = Get-SHProbeCim Win32_ComputerSystem -Property @('Manufacturer','Model','TotalPhysicalMemory') -Warnings $issues | Select-Object -First 1
    $board = Get-SHProbeCim Win32_BaseBoard -Property @('Manufacturer','Product') -Warnings $issues | Select-Object -First 1
    $bios = Get-SHProbeCim Win32_BIOS -Property @('SMBIOSBIOSVersion') -Warnings $issues | Select-Object -First 1
    $cpus = @(Get-SHProbeCim Win32_Processor -Property @('Name','Manufacturer','NumberOfCores','NumberOfLogicalProcessors',
            'Architecture','MaxClockSpeed','L2CacheSize','L3CacheSize') -Warnings $issues)
    $dimms = @(Get-SHProbeCim Win32_PhysicalMemory -Property @('Capacity','ConfiguredClockSpeed','Speed','SMBIOSMemoryType') -Warnings $issues)
    $windowsVideo = @(Get-SHProbeCim Win32_VideoController -Property @('Name','PNPDeviceID','DriverVersion','ConfigManagerErrorCode') -Warnings $issues)
    $npuMatch = "Name LIKE '%NPU%' OR Name LIKE '%AI Boost%' OR Name LIKE '%Neural%' OR Name LIKE '%Hexagon%' OR Name LIKE '%Ryzen AI%' OR Name LIKE '%AMD IPU%'"
    $devices = @(Get-SHProbeCim Win32_PnPEntity -Filter ("PNPClass='Display' OR PNPClass='NeuralProcessor' OR PNPClass='ComputeAccelerator' OR " + $npuMatch) -Property @('Name','PNPClass','PNPDeviceID','Present','ConfigManagerErrorCode') -Warnings $issues)
    $drivers = if ($devices.Count) {
        @(Get-SHProbeCim Win32_PnPSignedDriver -Filter ("DeviceClass='DISPLAY' OR DeviceClass='NEURALPROCESSOR' OR DeviceClass='COMPUTEACCELERATOR' OR " + ($npuMatch -replace '\bName LIKE','DeviceName LIKE')) -Property @('DeviceID','DriverVersion') -Warnings $issues)
    }
    foreach ($display in $devices | Where-Object { $_.PNPClass -eq 'Display' -and $_.Present -ne $false }) {
        if (!$display.PNPDeviceID -or $display.PNPDeviceID -in $windowsVideo.PNPDeviceID) { continue }
        $driver = $drivers | Where-Object DeviceID -EQ $display.PNPDeviceID | Select-Object -First 1
        $windowsVideo += [pscustomobject]@{
            Name=$display.Name; PNPDeviceID=$display.PNPDeviceID
            ConfigManagerErrorCode=$display.ConfigManagerErrorCode; DriverVersion=$driver.DriverVersion
        }
    }
    $native = @()
    $graphicsProbe = 'Windows inventory (memory unavailable)'
    $simd = $null
    $osArch = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    if ([Environment]::Is64BitProcess) {
        try {
            if (-not ('SiliconHandoff.Profile.WindowsHardware' -as [type])) {
                Add-Type -Path (Join-Path $PSScriptRoot 'Hardware-Profile.Native.cs') -ErrorAction Stop
            }
            if ($osArch -eq 'X64') {
                $simd = [pscustomobject]@{
                    Avx=[SiliconHandoff.Profile.WindowsHardware]::IsProcessorFeaturePresent(39)
                    Avx2=[SiliconHandoff.Profile.WindowsHardware]::IsProcessorFeaturePresent(40)
                    Avx512F=[SiliconHandoff.Profile.WindowsHardware]::IsProcessorFeaturePresent(41)
                }
            }
            $native = @([SiliconHandoff.Profile.WindowsHardware]::EnumerateAdapters())
            $graphicsProbe = 'DXGI'
        } catch {
            $issues.Add('Native graphics enumeration failed. Using Windows device names without memory figures.')
        }
    } else { $issues.Add('Run from 64-bit PowerShell to read native graphics and memory budgets.') }
    $counters = if ($native.Count) {
        @(Get-SHProbeCim Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory -Property @('Name','DedicatedUsage','SharedUsage') -Warnings $issues)
    }
    $graphics = @(ConvertTo-SHGraphics $native $windowsVideo $counters)
    if (!$graphics.Count) { $issues.Add('No hardware graphics adapters were exposed. This does not rule out disabled or disconnected hardware.') }
    $accelerators = @(ConvertTo-SHAccelerators $devices $drivers)
    $drive = $null
    try {
        $target = if ($TargetPath) { $TargetPath } else { $env:SystemDrive + '\' }
        $root = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($target))
        if ($root -match '^[A-Za-z]:\\$') {
            $d = [IO.DriveInfo]::new($root)
            if ($d.IsReady) { $drive = [pscustomobject]@{ Type=[string]$d.DriveType; TotalBytes=$d.TotalSize; AvailableBytes=$d.AvailableFreeSpace } }
        }
    } catch { $issues.Add('Free storage could not be read for the setup drive.') }
    $installedRam = $null
    $ramSource = 'unknown'
    if ($dimms.Count -and !@($dimms | Where-Object { !$_.Capacity }).Count) {
        $installedRam = [uint64](($dimms | Measure-Object Capacity -Sum).Sum)
        $ramSource = 'SMBIOS memory devices'
    } elseif ($system.TotalPhysicalMemory) {
        $installedRam = [uint64]$system.TotalPhysicalMemory
        $ramSource = 'Windows system total (may exclude reserved memory)'
    }
    $result = [pscustomobject][ordered]@{
        SchemaVersion=1
        Windows=[pscustomobject]@{
            Edition=$os.Caption; Build=$os.BuildNumber; Architecture=$osArch
            PendingReboot=((Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
                (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'))
        }
        System=[pscustomobject]@{ Manufacturer=$system.Manufacturer; Model=$system.Model
            BoardManufacturer=$board.Manufacturer; BoardModel=$board.Product; BiosVersion=$bios.SMBIOSBIOSVersion }
        Cpu=@(foreach ($cpu in $cpus) {
            [pscustomobject]@{ Name=$cpu.Name; Vendor=$cpu.Manufacturer; Cores=$cpu.NumberOfCores
                LogicalProcessors=$cpu.NumberOfLogicalProcessors; MaxClockMHz=$cpu.MaxClockSpeed
                L2KiB=$cpu.L2CacheSize; L3KiB=$cpu.L3CacheSize; Simd=$simd }
        })
        Memory=[pscustomobject]@{
            InstalledBytes=$installedRam; InstalledSource=$ramSource
            WindowsVisibleBytes=$(if ($os.TotalVisibleMemorySize) { [uint64]$os.TotalVisibleMemorySize * 1KB } else {$null})
            WindowsAvailableBytes=$(if ($null -ne $os.FreePhysicalMemory) { [uint64]$os.FreePhysicalMemory * 1KB } else {$null})
            Devices=@(foreach ($dimm in $dimms) {
                [pscustomobject]@{ CapacityBytes=$dimm.Capacity; ConfiguredSpeed=$dimm.ConfiguredClockSpeed
                    ReportedSpeed=$dimm.Speed; SmbiosMemoryType=$dimm.SMBIOSMemoryType }
            })
        }
        SetupDrive=$drive
        GraphicsProbe=$graphicsProbe; Graphics=$graphics
        NpuInventoryStatus=$(if ($issues -match '^Win32_PnPEntity ') {'unavailable'} elseif ($accelerators.Count) {'detected'} else {'not-visible-to-windows'})
        Accelerators=$accelerators
        Warnings=@($issues.ToArray())
    }
    $result | Add-Member -NotePropertyName SetupPlan -NotePropertyValue (Get-SHHandoffPlan $result)
    $result
}

function Show-SHHardwareProfile {
    param([Parameter(Mandatory)]$Profile, [switch]$Full)
    function Format-SHGiB($Bytes) {
        if ($null -eq $Bytes) { return 'unknown' }
        '{0:F2} GiB' -f ($Bytes / 1GB)
    }
    Write-Host 'Silicon Handoff hardware preflight (read-only)'
    Write-Host "  Windows: $($Profile.Windows.Edition) build $($Profile.Windows.Build), $($Profile.Windows.Architecture)"
    if ($Profile.System.Model) { Write-Host "  System: $($Profile.System.Manufacturer) $($Profile.System.Model); board $($Profile.System.BoardModel); BIOS $($Profile.System.BiosVersion)" }
    foreach ($cpu in $Profile.Cpu) {
        Write-Host "  CPU: $($cpu.Name), $($cpu.Cores) cores / $($cpu.LogicalProcessors) threads"
        if ($cpu.Simd) { Write-Host "    Windows CPU flags: AVX $($cpu.Simd.Avx), AVX2 $($cpu.Simd.Avx2), AVX-512F $($cpu.Simd.Avx512F)" }
    }
    Write-Host "  RAM: $(Format-SHGiB $Profile.Memory.InstalledBytes) installed, $(Format-SHGiB $Profile.Memory.WindowsAvailableBytes) available to Windows now"
    if ($Profile.SetupDrive) { Write-Host "  Setup drive: $(Format-SHGiB $Profile.SetupDrive.AvailableBytes) free ($($Profile.SetupDrive.Type))" }
    foreach ($gpu in $Profile.Graphics) {
        $driverLabel = if ($gpu.DriverVersion) { $gpu.DriverVersion } else { 'unknown' }
        Write-Host "  GPU: $($gpu.Name) [$($gpu.Vendor)] ($($gpu.Kind), driver $driverLabel)"
        if ($gpu.PciVendor -and $gpu.PciDevice) { Write-Host "    PCI vendor:device $($gpu.PciVendor):$($gpu.PciDevice)" }
        Write-Host "    Dedicated video $(Format-SHGiB $gpu.DedicatedVideoBytes); dedicated system $(Format-SHGiB $gpu.DedicatedSystemBytes); shared limit $(Format-SHGiB $gpu.SharedSystemLimitBytes)"
        Write-Host "    DXGI process budget: local $(Format-SHGiB $gpu.DxgiLocalBudgetBytes); non-local $(Format-SHGiB $gpu.DxgiNonLocalBudgetBytes)"
        if ($null -ne $gpu.AdapterSharedUsageBytes) {
            Write-Host "    Adapter usage: dedicated $(Format-SHGiB $gpu.AdapterDedicatedUsageBytes); shared $(Format-SHGiB $gpu.AdapterSharedUsageBytes)"
        }
        if ($null -ne $gpu.EstimatedFreeDedicatedBytes) {
            Write-Host "    Estimated free dedicated VRAM: $(Format-SHGiB $gpu.EstimatedFreeDedicatedBytes)"
        }
    }
    foreach ($npu in $Profile.Accelerators) { Write-Host "  NPU: $($npu.Name) ($($npu.State), driver $($npu.DriverVersion))" }
    if (!$Profile.Accelerators.Count) { Write-Host "  NPU inventory: $($Profile.NpuInventoryStatus)" }
    foreach ($warning in $Profile.Warnings) { Write-Warning $warning }
    Write-Host '  Memory numbers are snapshots or limits, not guaranteed model capacity; no model or compute backend was started.'
    if ($Full) {
        Write-Host 'Candidate workload routes:'
        foreach ($route in $Profile.SetupPlan.Routes) { Write-Host "  $($route.Device): $($route.Runtime) [$($route.State)]" }
        Write-Host 'Setup handles when selected:'
        foreach ($line in $Profile.SetupPlan.ScriptedPrerequisites) { Write-Host "  $line" }
        Write-Host 'Manual steps only when applicable:'
        foreach ($task in $Profile.SetupPlan.ManualTasks) { Write-Host "  $($task.When): $($task.Task)" }
    }
}
