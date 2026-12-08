# Prerequisite discovery and opt-in vendor installers; dot-sourcing has no effects.
function Get-SHOneApiComponents {
    param([string]$OneApi)
    $status = [ordered]@{ Root=$null; Compiler=$false; Mkl=$false; Dnnl=$false; CoreRuntime=$false; DnnlRuntime=$false; Runtime=$false; CompleteForBuild=$false }
    if (-not $OneApi -or -not (Test-Path -LiteralPath $OneApi -PathType Leaf)) { return [pscustomobject]$status }
    $varsDir = Split-Path -Parent $OneApi
    $roots = @($varsDir)
    $versionFolder = Split-Path -Leaf $varsDir
    $parent = Split-Path -Parent $varsDir
    # Intel also exposes oneapi-vars.bat under common\<version> or common\latest.
    if ($parent -and (Split-Path -Leaf $parent) -ieq 'common') {
        $installBase = Split-Path -Parent $parent
        if ($versionFolder -match '^\d{4}\.\d+(?:\.\d+)?$') {
            $roots += Join-Path $installBase $versionFolder
        } else {
            # Do not inspect one version and then run a different 'latest' environment.
            return [pscustomobject]$status
        }
    }
    foreach ($root in ($roots | Select-Object -Unique)) {
        $has = { param([string]$File) Test-Path -LiteralPath (Join-Path $root $File) -PathType Leaf }
        $compiler = (& $has 'bin\icx.exe') -and (& $has 'include\sycl\sycl.hpp')
        $mkl = (& $has 'lib\cmake\mkl\MKLConfig.cmake') -and (& $has 'lib\mkl_sycl_blas_dll.lib')
        $dnnlConfig = Join-Path $root 'lib\cmake\dnnl\dnnl-config.cmake'
        $configExists = & $has 'lib\cmake\dnnl\dnnl-config.cmake'
        $configText = if ($configExists) { Get-Content -LiteralPath $dnnlConfig -Raw } else { '' }
        $intelDnnl = $configText -match '(?im)^\s*set\(\s*DNNL_GPU_RUNTIME\s+"?(SYCL|DPCPP)"?\s*\)' -and
            $configText -match '(?im)^\s*set\(\s*DNNL_GPU_VENDOR\s+"?INTEL"?\s*\)'
        $dnnl = (& $has 'lib\dnnl.lib') -and (& $has 'include\oneapi\dnnl\dnnl_config.h') -and $intelDnnl
        $coreRuntime = (& $has 'bin\sycl9.dll') -and
            (& $has 'bin\mkl_sycl_blas.6.dll') -and (& $has 'bin\tbb12.dll') -and (& $has 'bin\libiomp5md.dll')
        # A DLL-only runtime may omit developer CMake metadata; reject known CPU-only metadata.
        $dnnlRuntime = (& $has 'bin\dnnl.dll') -and (-not $configExists -or $intelDnnl)
        $runtime = $coreRuntime -and $dnnlRuntime
        if ($compiler -or $mkl -or $dnnl -or $coreRuntime -or $dnnlRuntime) {
            $status.Root = $root
            $status.Compiler = $compiler
            $status.Mkl = $mkl
            $status.Dnnl = $dnnl
            $status.CoreRuntime = $coreRuntime
            $status.DnnlRuntime = $dnnlRuntime
            $status.Runtime = $runtime
            $status.CompleteForBuild = $compiler -and $mkl -and $dnnl -and $runtime
            if ($status.CompleteForBuild) { break }
        }
    }
    [pscustomobject]$status
}

function Get-SHVisualCppRuntime {
    $directory = [Environment]::SystemDirectory
    $versions = [Collections.Generic.List[version]]::new()
    $missing = [Collections.Generic.List[string]]::new()
    foreach ($name in 'vcruntime140.dll','vcruntime140_1.dll','msvcp140.dll') {
        if (-not $directory) { $missing.Add($name); continue }
        $path = Join-Path $directory $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { $missing.Add($name); continue }
        $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($path)
        $versions.Add([version]::new($info.FileMajorPart,$info.FileMinorPart,$info.FileBuildPart,$info.FilePrivatePart))
    }
    [pscustomobject]@{ Present=($missing.Count -eq 0); Missing=@($missing);
        Version=($versions | Sort-Object | Select-Object -First 1) }
}

function Get-SHHostPackage {
    param([Parameter(Mandatory)][ValidateSet('git','python','vcredist','oneapi','onednn','dotnet')][string]$Id)
    switch ($Id) {
        'git' { @{Name='Git for Windows'; WinGet='Git.Git'; Manual='https://gitforwindows.org/'} }
        'python' { @{Name='64-bit CPython 3.14 (keep pip, venv and Tcl/Tk enabled)'; WinGet='Python.Python.3.14';
            Manual='https://www.python.org/downloads/windows/'} }
        'vcredist' { @{Name='Microsoft Visual C++ v14 Redistributable (x64)'; WinGet='Microsoft.VCRedist.2015+.x64';
            Manual='https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/'} }
        'dotnet' { @{Name='.NET 11 SDK (optional Roslyn index)'; WinGet='Microsoft.DotNet.SDK.11';
            Manual='https://dotnet.microsoft.com/download/dotnet/11.0'} }
        'oneapi' { @{Name='Intel oneAPI Toolkit 2026.2 (select DPC++/C++ and oneMKL)'; WinGet=$null;
            Url='https://registrationcenter-download.intel.com/akdlm/IRC_NAS/728c4418-1b40-47a9-ad51-31530fb27c94/intel-oneapi-toolkit-2026.2.0.661_offline.exe';
            Manual='https://www.intel.com/content/www/us/en/docs/oneapi-toolkit/installation-guide-windows/latest/install-oneapi-toolkit-with-installer.html';
            MaxBytes=8GB } }
        'onednn' { @{Name='Intel oneDNN 2026.1 for Windows (Intel GPU/SYCL)'; WinGet=$null;
            Url='https://registrationcenter-download.intel.com/akdlm/IRC_NAS/8f905666-c85c-43fb-9bd0-2618c7ecd33b/intel-onednn-2026.1.0.622_offline.exe';
            Manual='https://www.intel.com/content/www/us/en/developer/articles/release-notes/oneapi-toolkit/2026.html';
            MaxBytes=1GB } }
    }
}

function Test-SHWinGetSource {
    param([string]$SourceJson)
    try {
        $source = ConvertFrom-Json -InputObject $SourceJson -AsHashtable -ErrorAction Stop
        return ($source.Name -ceq 'winget' -and $source.Arg -ceq 'https://cdn.winget.microsoft.com/cache' -and
            $source.Type -ceq 'Microsoft.PreIndexed.Package' -and
            $source.Identifier -ceq 'Microsoft.Winget.Source_8wekyb3d8bbwe' -and
            $source.Data -ceq 'Microsoft.Winget.Source_8wekyb3d8bbwe' -and
            ('Trusted' -cin $source.TrustLevel) -and ('StoreOrigin' -cin $source.TrustLevel))
    } catch { return $false }
}

function Find-SHVerifiedWinGet {
    # Use the registered Microsoft package only. Do not run a lookalike supplied on PATH.
    $packages = @(Get-AppxPackage -Name 'Microsoft.DesktopAppInstaller' -ErrorAction Stop | Where-Object {
        $_.PackageFamilyName -ceq 'Microsoft.DesktopAppInstaller_8wekyb3d8bbwe' -and $_.Status -eq 'Ok'
    } | Sort-Object Version -Descending)
    foreach ($package in $packages) {
        if (-not $package.InstallLocation) { continue }
        $candidate = Join-Path $package.InstallLocation 'winget.exe'
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf -ErrorAction SilentlyContinue)) { continue }
        $sourceJson = & $candidate source export --name winget --disable-interactivity 2>$null | Out-String
        if ($LASTEXITCODE -eq 0 -and (Test-SHWinGetSource $sourceJson)) { return $candidate }
    }
}

function Test-SHIntelInstallerSignature {
    param([string]$Path)
    $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
    if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate) { return $false }
    return $signature.SignerCertificate.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false) -ceq 'Intel Corporation'
}

function Save-SHIntelInstaller {
    param([uri]$Uri,[string]$Destination,[long]$MaxBytes)
    if ($Uri.Scheme -cne 'https' -or $Uri.Host -cne 'registrationcenter-download.intel.com' -or
        -not $Uri.IsDefaultPort -or $Uri.UserInfo -or $Uri.Query -or $Uri.Fragment -or
        $Uri.AbsolutePath -notmatch '^/akdlm/IRC_NAS/[0-9a-f-]{36}/intel-(oneapi-toolkit|onednn)-[\d._a-z-]+\.exe$') {
        throw 'The Intel installer URL is not an approved Intel download location.'
    }
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $http = [Net.Http.HttpClient]::new($handler)
    $deadline = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes(90))
    $response = $null
    $source = $null
    $output = $null
    try {
        $response = $http.GetAsync($Uri,[Net.Http.HttpCompletionOption]::ResponseHeadersRead,$deadline.Token).GetAwaiter().GetResult()
        [void]$response.EnsureSuccessStatusCode()
        $length = $response.Content.Headers.ContentLength
        if ($length -and ($length -le 0 -or $length -gt $MaxBytes)) { throw 'Intel download exceeds the allowed size.' }
        $source = $response.Content.ReadAsStream($deadline.Token)
        $output = [IO.File]::Open($Destination,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        $buffer = [byte[]]::new(1MB)
        $written = 0L
        $nextProgress = 100MB
        while (($count = $source.ReadAsync($buffer,0,$buffer.Length,$deadline.Token).GetAwaiter().GetResult()) -gt 0) {
            $written += $count
            if ($written -gt $MaxBytes) { throw 'Intel download exceeds the allowed size.' }
            $output.Write($buffer,0,$count)
            if ($written -ge $nextProgress) {
                Write-Host ('Downloaded {0:N0} MiB...' -f ($written / 1MB))
                $nextProgress += 100MB
            }
        }
        if ($written -eq 0 -or ($length -and $written -ne $length)) { throw 'Intel installer download is incomplete.' }
    } finally {
        if ($output) { $output.Dispose() }
        if ($source) { $source.Dispose() }
        if ($response) { $response.Dispose() }
        $deadline.Dispose()
        $http.Dispose()
    }
}

function Start-SHIntelPrerequisite {
    param([Parameter(Mandatory)][ValidateSet('oneapi','onednn')][string]$Id)
    $package = Get-SHHostPackage $Id
    $scratch = Join-Path ([IO.Path]::GetTempPath()) ('silicon-handoff-intel-' + [guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $scratch) { throw 'Intel installer scratch path already exists.' }
    [void][IO.Directory]::CreateDirectory($scratch)
    $target = Join-Path $scratch ([IO.Path]::GetFileName(([uri]$package.Url).AbsolutePath))
    try {
        Save-SHIntelInstaller -Uri $package.Url -Destination $target -MaxBytes $package.MaxBytes
        if (-not (Test-SHIntelInstallerSignature $target)) { throw 'Downloaded installer has no valid Intel Corporation signature. Nothing was launched.' }
        Write-Host 'Finish the Intel installer in its own window. Review its licence, component selection and any restart request.'
        $result = Start-Process -FilePath $target -WorkingDirectory $scratch -WindowStyle Normal -Wait -PassThru
        if ($result.ExitCode -in @(1641,3010)) {
            Write-Warning 'The installer reported that Windows must restart.'
            return $false
        }
        if ($result.ExitCode -ne 0) { throw "Intel installer returned exit code $($result.ExitCode)." }
        return $true
    } finally {
        # Only this run's one downloaded file is removed; never recurse or clean an existing folder.
        if ([IO.File]::Exists($target)) {
            try { [IO.File]::Delete($target) } catch { Write-Warning 'The vendor installer download could not be removed.' }
        }
        if ([IO.Directory]::Exists($scratch)) {
            try { [IO.Directory]::Delete($scratch) } catch { Write-Warning 'Installer left scratch files. They were not removed.' }
        }
    }
}

function Invoke-SHHostPrerequisites {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateSet('git','python','vcredist','oneapi','onednn','dotnet')][string[]]$Components,
        [switch]$Offline,[switch]$NonInteractive,[switch]$PlanOnly,[switch]$CheckOnly
    )
    if ($Offline -or $NonInteractive -or $PlanOnly -or $CheckOnly -or
        -not [Environment]::UserInteractive -or [Console]::IsInputRedirected -or $Host.Name -ne 'ConsoleHost') {
        return
    }
    foreach ($id in ($Components | Select-Object -Unique)) {
        $package = Get-SHHostPackage $id
        Write-Host "Required host package: $($package.Name)"
        Write-Host "Vendor instructions: $($package.Manual)"
        if ($package.WinGet) {
            try { $winget = Find-SHVerifiedWinGet } catch { $winget = $null }
            if (-not $winget) {
                Write-Warning 'Microsoft App Installer (WinGet) could not be verified. Use the vendor instructions above, or install/repair Microsoft App Installer and rerun.'
                continue
            }
            Write-Host "Offered via Microsoft WinGet, exact package $($package.WinGet). No silent upgrade."
        } else {
            Write-Host 'This may be a large download. Only an Intel-signed installer can launch; its prompts open separately.'
        }
        if ((Read-Host 'Type INSTALL to approve this package only, or press Enter to skip') -cne 'INSTALL') { continue }
        try {
            if ($package.WinGet) {
                & $winget install --id $package.WinGet --exact --source winget --architecture x64 --interactive --no-upgrade | Out-Host
                if ($LASTEXITCODE -ne 0) {
                    Write-Warning "WinGet returned $LASTEXITCODE. If it is already installed but unusable, repair it from the vendor link; setup will not overwrite it."
                    continue
                }
            } elseif (-not (Start-SHIntelPrerequisite $id)) {
                break
            }
        } catch { Write-Warning $_.Exception.Message; break }
        Write-Host 'When the vendor installer finishes, open a fresh PowerShell window and rerun this selection to verify it.'
    }
}
