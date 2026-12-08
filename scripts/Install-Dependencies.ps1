# Shared, pinned dependency operations. Dot-sourced by Install.ps1.
function Assert-SHWindows {
    if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or
        [Environment]::OSVersion.Version.Build -lt 22000 -or
        [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64' -or
        [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64' -or
        [Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\ProductOptions','ProductType','') -ne 'WinNT') {
        throw 'Open 64-bit PowerShell on Windows 11 x64. This installer does not support Windows 10, Windows Server, WSL or Windows ARM64.'
    }
}

function Invoke-SHNative {
    param([Parameter(Mandatory)][string]$File, [string[]]$Arguments = @(), [string]$Description = 'Native command')
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Description failed (exit $LASTEXITCODE)." }
}

function Get-SHExecutable {
    param([string]$Name, [string[]]$Known = @())
    $item = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($item -and (Test-Path -LiteralPath $item.Source -PathType Leaf)) { return $item.Source }
    foreach ($path in $Known) { if ($path -and (Test-Path -LiteralPath $path -PathType Leaf)) { return $path } }
    return $null
}

function Find-SHOneApi {
    param([string]$Requested)
    if ($Requested) {
        $file = Get-Item -LiteralPath $Requested -ErrorAction Stop
        if ($file.PSIsContainer -or $file.Name -ine 'oneapi-vars.bat') { throw '-OneApiVars must point to Intel oneapi-vars.bat.' }
        if ($file.FullName -match '\\common\\latest\\oneapi-vars\.bat$') {
            throw 'The oneAPI latest alias can change after updates. Use -OneApiVars with the primary ...\Intel\oneAPI\2026.2\oneapi-vars.bat launcher.'
        }
        if ($file.FullName -match '\\common\\2026\.2\\oneapi-vars\.bat$') {
            $base = Split-Path -Parent (Split-Path -Parent $file.DirectoryName)
            $primary = Join-Path $base '2026.2\oneapi-vars.bat'
            if (!(Test-Path -LiteralPath $primary -PathType Leaf)) {
                throw 'The common\2026.2 shim is not a complete toolkit. Install the primary Intel oneAPI 2026.2 toolkit and pass its ...\2026.2\oneapi-vars.bat.'
            }
            return (Get-Item -LiteralPath $primary -ErrorAction Stop).FullName
        }
        return $file.FullName
    }
    $base = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Intel\oneAPI'
    $primary = Join-Path $base '2026.2\oneapi-vars.bat'
    if (Test-Path -LiteralPath $primary -PathType Leaf) { return $primary }
    return $null
}

function Find-SHCMake {
    $plain = Get-SHExecutable 'cmake.exe' -Known @((Join-Path $env:ProgramFiles 'CMake\bin\cmake.exe'))
    if ($plain) { return $plain }
    $where = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $where -PathType Leaf) {
        $vs = & $where -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath |
            Select-Object -First 1
        if ($vs) {
            $inside = Join-Path $vs 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
            if (Test-Path -LiteralPath $inside -PathType Leaf) { return $inside }
        }
    }
    return $null
}

function Find-SHPython {
    param([string]$Requested)
    $candidates = [Collections.Generic.List[string]]::new()
    if ($Requested) {
        $file = Get-Item -LiteralPath $Requested -ErrorAction Stop
        if ($file.PSIsContainer -or $file.Extension -ine '.exe') { throw '-PythonExe must be a Python executable.' }
        $candidates.Add($file.FullName)
    } else {
        $launcher = Get-SHExecutable 'py.exe'
        if ($launcher) {
            $modern = [Environment]::GetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL','Process')
            $legacy = [Environment]::GetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL','Process')
            try {
                [Environment]::SetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL','false','Process')
                [Environment]::SetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL',$null,'Process')
                foreach ($version in @('3.12','3.13','3.14')) {
                    try {
                        $installed = & $launcher "-$version" -I -B -c 'import sys; print(sys.executable)' 2>$null
                        if ($LASTEXITCODE -eq 0 -and $installed) { $candidates.Add([string]($installed | Select-Object -Last 1)) }
                    } catch { }
                }
            } finally {
                [Environment]::SetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL',$modern,'Process')
                [Environment]::SetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL',$legacy,'Process')
            }
        }
        foreach ($command in Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue) {
            if ($command.Source -notlike '*\WindowsApps\python.exe') { $candidates.Add($command.Source) }
        }
        $local = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\Python'
        $global = [Environment]::GetFolderPath('ProgramFiles')
        foreach ($version in @('3.12','3.13','3.14')) {
            $leaf = 'Python' + $version.Replace('.','')
            $candidates.Add((Join-Path $local "$leaf\python.exe"))
            $candidates.Add((Join-Path $global "$leaf\python.exe"))
            foreach ($registry in @('HKCU:\Software\Python\PythonCore','HKLM:\Software\Python\PythonCore')) {
                $key = Get-Item -LiteralPath (Join-Path $registry "$version\InstallPath") -ErrorAction SilentlyContinue
                if ($key) {
                    $exe = $key.GetValue('ExecutablePath')
                    $folder = $key.GetValue('')
                    if ($exe) { $candidates.Add([string]$exe) }
                    elseif ($folder) { $candidates.Add((Join-Path $folder 'python.exe')) }
                }
            }
        }
    }
    foreach ($path in $candidates | Select-Object -Unique) {
        if (![IO.Path]::IsPathFullyQualified($path) -or !(Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        try {
            & $path -I -B -c 'import sys, sysconfig, ensurepip, venv, tkinter; sys.exit(int(not (sys.implementation.name == "cpython" and (3,12) <= sys.version_info[:2] < (3,15) and sysconfig.get_platform() == "win-amd64" and ensurepip.version())))' 2>$null
            if ($LASTEXITCODE -eq 0) { return $path }
        } catch { }
    }
    return $null
}

function Assert-SHCmdPath {
    param([string]$Value)
    # These paths are echoed into small .cmd files. Never allow CMD expansion, metacharacters or newlines.
    if ($Value -match '[%!"&|<>^\r\n]' -or $Value -match '[^\u0020-\u007e]') {
        throw 'The oneAPI or CMake path contains characters unsafe for a batch file. Use a standard ASCII installation path.'
    }
}

function Show-SHHardware {
    try {
        $display = @(Get-CimInstance Win32_VideoController -ErrorAction Stop)
        if ($display.Count) {
            Write-Host 'Detected display adapters:'
            $display | ForEach-Object { Write-Host "  $($_.Name) (driver $($_.DriverVersion))" }
        } else { Write-Warning 'Display adapters could not be identified.' }
        $driver = @(Get-CimInstance Win32_PnPSignedDriver -ErrorAction Stop | Where-Object {
            $_.DeviceName -match 'Intel.*(NPU|AI Boost|Neural)' -and $_.DriverVersion
        })
        if ($driver.Count) {
            foreach ($npu in $driver) {
                Write-Host "NPU: $($npu.DeviceName) (driver $($npu.DriverVersion))"
                if ([version]$npu.DriverVersion -lt [version]'32.0.100.5540') {
                    Write-Warning 'On Core Ultra Series 3, OpenVINO recommends Intel NPU driver 32.0.100.5540+ for releases affected by the Windows stability issue. See guides/troubleshooting.md.'
                }
            }
        } else { Write-Host 'NPU driver not reported here. It is optional; verify OpenVINO separately.' }
    } catch { Write-Warning 'Could not enumerate driver versions in this session. Check Device Manager if needed.' }
}

function Receive-SHArtifact {
    param([Parameter(Mandatory)]$Item, [string]$Directory, [string]$ArtifactDirectory, [switch]$Offline)
    $out = Join-Path $Directory $Item.file
    if (Test-Path -LiteralPath $out -PathType Leaf) {
        if ((Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash -ieq $Item.sha256) { return $out }
        throw "Checksum mismatch for existing '$out'. Move it aside yourself before retrying."
    }
    [void](New-Item -Path $Directory -ItemType Directory -Force)
    $partial = "$out.partial-$([Guid]::NewGuid().ToString('N'))"
    try {
        $local = if ($ArtifactDirectory) { Join-Path $ArtifactDirectory $Item.file } else { $null }
        if ($local -and (Test-Path -LiteralPath $local -PathType Leaf)) {
            Copy-Item -LiteralPath $local -Destination $partial
        } elseif ($Offline) {
            throw "Offline artifact missing: $($Item.file). Put the original file in -ArtifactDirectory."
        } else {
            Write-Host "Downloading $($Item.file) from its pinned upstream..."
            $ProgressPreference = 'SilentlyContinue'
            Invoke-WebRequest -UseBasicParsing -Uri $Item.url -OutFile $partial -MaximumRedirection 5
        }
        if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ine $Item.sha256) {
            throw "SHA-256 mismatch for $($Item.file). Nothing from that download was installed."
        }
        Move-Item -LiteralPath $partial -Destination $out
    } finally {
        if (Test-Path -LiteralPath $partial -PathType Leaf) { Remove-Item -LiteralPath $partial }
    }
    return $out
}

# Call only after resolving and checking the archive's pinned SHA-256.
function Assert-SHOpenCodeExecutable {
    param([Parameter(Mandatory)][string]$Archive, [Parameter(Mandatory)][string]$Directory)
    $folder = Get-Item -LiteralPath $Directory -Force -ErrorAction Stop
    if (!$folder.PSIsContainer -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The OpenCode version directory must be a regular local directory.'
    }
    $path = Join-Path $folder.FullName 'opencode.exe'
    $exe = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if (!$exe -or $exe.PSIsContainer -or !$exe.Length -or ($exe.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The OpenCode version directory has no regular nonempty opencode.exe. Use a clean runtime root or move aside the incomplete directory before retrying.'
    }
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    try {
        $entries = @($zip.Entries | Where-Object FullName -IEQ 'opencode.exe')
        if ($entries.Count -ne 1 -or $entries[0].FullName -cne 'opencode.exe' -or !$entries[0].Length) {
            throw 'The verified OpenCode archive does not contain exactly one nonempty opencode.exe at its root.'
        }
        $member = $entries[0].Open()
        try { $expected = (Get-FileHash -InputStream $member -Algorithm SHA256).Hash }
        finally { $member.Dispose() }
    } finally { $zip.Dispose() }
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -cne $expected) {
        throw 'The installed opencode.exe does not match the verified archive. Use a clean runtime root or move aside the mismatched version directory before retrying.'
    }
}

function Install-SHOpenCode {
    param([Parameter(Mandatory)][string]$Archive, [Parameter(Mandatory)][string]$Directory)
    if (Test-Path -LiteralPath $Directory) {
        Assert-SHOpenCodeExecutable -Archive $Archive -Directory $Directory
        return
    }
    $target = [IO.Path]::GetFullPath($Directory)
    $parent = [IO.Path]::GetDirectoryName($target)
    $null = [IO.Directory]::CreateDirectory($parent)
    $parentItem = Get-Item -LiteralPath $parent -Force -ErrorAction Stop
    if (!$parentItem.PSIsContainer -or ($parentItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The OpenCode installation parent must be a regular local directory.'
    }

    # Never activate a partial extraction or overwrite an existing version directory.
    $stage = Join-Path $parent ('.extract-' + [Guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $stage) { throw 'OpenCode staging directory already exists.' }
    $null = New-Item -ItemType Directory -Path $stage -ErrorAction Stop
    try {
        Expand-Archive -LiteralPath $Archive -DestinationPath $stage
        Assert-SHOpenCodeExecutable -Archive $Archive -Directory $stage
        $resolved = (Get-Item -LiteralPath $stage -Force -ErrorAction Stop).FullName
        if ([IO.Path]::GetDirectoryName($resolved) -ine $parent -or
            !([IO.Path]::GetFileName($resolved) -cmatch '^\.extract-[0-9a-f]{32}$')) {
            throw 'Unexpected OpenCode staging path.'
        }
        [IO.Directory]::Move($resolved, $target)
    } catch {
        throw "OpenCode extraction was not activated. A temporary copy may remain in '$stage'. $($_.Exception.Message)"
    }
}

function Invoke-SHGit {
    param([string]$Git, [string[]]$Arguments, [string]$Description)
    # Upstream clone and demo fixture do not use user/global URL rewrites, hooks or templates.
    $names = @('GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM', 'GIT_CONFIG_COUNT', 'GIT_CONFIG_PARAMETERS',
               'GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES')
    $previous = @{}
    foreach ($name in $names) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
    }
    try {
        $env:GIT_CONFIG_GLOBAL = 'NUL'
        $env:GIT_CONFIG_NOSYSTEM = '1'
        Invoke-SHNative $Git (@('-c', 'core.hooksPath=NUL', '-c', 'core.longpaths=true') + $Arguments) $Description
    } finally {
        foreach ($name in $names) {
            if ($null -eq $previous[$name]) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
            else { Set-Item -LiteralPath "Env:$name" -Value $previous[$name] }
        }
    }
}

function Assert-SHNativeBuildCache {
    param([string]$Build, [string]$CMake, [string]$Ninja)
    $cache = Join-Path $Build 'CMakeCache.txt'
    if (Test-Path -LiteralPath $cache) {
        $item = Get-Item -LiteralPath $cache -Force
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            $item.LinkType -eq 'HardLink' -or $item.Length -gt 1048576) {
            throw 'CMake cache is linked or unexpectedly large. Keep this runtime and use a fresh one.'
        }
        $settings = @(Get-Content -LiteralPath $cache)
        foreach ($entry in @{CMAKE_COMMAND=$CMake; CMAKE_MAKE_PROGRAM=$Ninja}.GetEnumerator()) {
            $value = @($settings | Where-Object { $_ -match ('^' + $entry.Key + ':[A-Z]+=[^=].*$') })
            if ($value.Count -ne 1 -or [IO.Path]::GetFullPath(($value[0] -split '=',2)[1]) -ine $entry.Value) {
                throw 'The interrupted CMake cache did not use the same private CMake and Ninja. It was preserved. Choose a fresh runtime root or set the old build directory aside manually before retrying.'
            }
        }
    }
}

function Get-SHEngineBuildCommands {
    param([string]$Source, [string]$Build, [string]$CMake, [string]$Ninja,
          [string]$OneApi, [string]$VcVarsAllPath, [string]$WindowsSdkVersion, [string]$VisualStudioPath)
    foreach ($arg in @($Source,$Build,$CMake,$Ninja,$OneApi,$VcVarsAllPath,$VisualStudioPath)) {
        if ($arg) { Assert-SHCmdPath $arg }
    }
    if (!$CMake -or !$Ninja -or !$OneApi) { throw 'The native build needs the private CMake and Ninja executables and Intel oneAPI.' }
    if ($WindowsSdkVersion -and $WindowsSdkVersion -notmatch '^10\.0\.[0-9]{5,9}\.0$') {
        throw 'Use a complete Windows SDK version such as 10.0.26100.0.'
    }
    '@echo off'
    'setlocal'
    if ($VcVarsAllPath) {
        foreach ($name in @('VSCMD_VER','VSCMD_ARG_TGT_ARCH','VSCMD_ARG_HOST_ARCH','VSINSTALLDIR','VCINSTALLDIR',
            'VCToolsInstallDir','WindowsSdkDir','WindowsSDKVersion','INCLUDE','LIB','LIBPATH','__VSCMD_PREINIT_PATH')) {
            'set "' + $name + '="'
        }
        ('call "' + $VcVarsAllPath + '" x64 ' + $WindowsSdkVersion).TrimEnd()
        'if errorlevel 1 (echo ERROR: Visual C++ and the selected Windows SDK could not initialize. & exit /b 1)'
    }
    'set "SETVARS_COMPLETED="'
    ('call "' + $OneApi + '" intel64')
    'if errorlevel 1 (echo ERROR: Intel oneAPI x64 environment could not initialize. & exit /b 1)'
    'if /i not "%VSCMD_ARG_TGT_ARCH%"=="x64" (echo ERROR: expected an x64 Microsoft build tool environment after oneAPI. & exit /b 1)'
    if ($VisualStudioPath) {
        'if not defined VSINSTALLDIR (echo ERROR: Visual Studio instance not available after oneAPI. & exit /b 1)'
        ('for %%I in ("%VSINSTALLDIR%\.") do if /i not "%%~fI"=="' +
            [IO.Path]::GetFullPath($VisualStudioPath).TrimEnd('\') + '" (echo ERROR: oneAPI did not retain the selected Visual Studio instance. & exit /b 1)')
    }
    'if not defined WindowsSdkDir (echo ERROR: Windows SDK root not available after oneAPI. & exit /b 1)'
    'if not defined WindowsSDKVersion (echo ERROR: Windows SDK version not available after oneAPI. & exit /b 1)'
    if ($WindowsSdkVersion) {
        ('if /i not "%WindowsSDKVersion:\=%"=="' + $WindowsSdkVersion + '" (echo ERROR: oneAPI did not retain the selected Windows SDK. & exit /b 1)')
    }
    'if not exist "%WindowsSdkDir%\Include\%WindowsSDKVersion%\um\Windows.h" (echo ERROR: Windows SDK headers are missing. & exit /b 1)'
    'if not exist "%WindowsSdkDir%\Lib\%WindowsSDKVersion%\um\x64\kernel32.lib" (echo ERROR: Windows SDK x64 libraries are missing. & exit /b 1)'
    'if not exist "%WindowsSdkDir%\Lib\%WindowsSDKVersion%\ucrt\x64\ucrt.lib" (echo ERROR: Windows SDK x64 Universal C Runtime library is missing. & exit /b 1)'
    '%SystemRoot%\System32\where.exe cl.exe || exit /b 1'
    '%SystemRoot%\System32\where.exe icx.exe || exit /b 1'
    '%SystemRoot%\System32\where.exe rc.exe || exit /b 1'
    '%SystemRoot%\System32\where.exe link.exe || exit /b 1'
    'if not defined MKLROOT (echo ERROR: Intel oneMKL developer files were not initialized. Install oneMKL from the full oneAPI Toolkit. & exit /b 1)'
    'if not exist "%MKLROOT%\include\mkl.h" (echo ERROR: oneMKL headers are missing. & exit /b 1)'
    'if not exist "%MKLROOT%\lib\cmake\mkl\MKLConfig.cmake" (echo ERROR: oneMKL CMake developer package is missing. & exit /b 1)'
    'if not exist "%MKLROOT%\lib\mkl_sycl_blas_dll.lib" (echo ERROR: oneMKL SYCL BLAS libraries are missing. & exit /b 1)'
    'if not defined DNNLROOT (echo ERROR: Intel GPU oneDNN developer files were not initialized. Install oneDNN from the full oneAPI Toolkit. & exit /b 1)'
    'if not exist "%DNNLROOT%\include\dnnl_sycl.hpp" (echo ERROR: oneDNN SYCL headers are missing. & exit /b 1)'
    'if not exist "%DNNLROOT%\lib\cmake\dnnl\dnnl-config.cmake" (echo ERROR: oneDNN CMake developer package is missing. & exit /b 1)'
    'if not exist "%DNNLROOT%\lib\dnnl.lib" (echo ERROR: oneDNN library is missing. & exit /b 1)'
    '%SystemRoot%\System32\findstr.exe /B /L /C:"#define DNNL_GPU_RUNTIME DNNL_RUNTIME_SYCL" "%DNNLROOT%\include\oneapi\dnnl\dnnl_config.h" >nul || (echo ERROR: oneDNN was not built for SYCL GPU use. & exit /b 1)'
    ('"' + $CMake + '" --version || exit /b 1')
    ('"' + $Ninja + '" --version || exit /b 1')
    ('"' + $CMake + '" -S "' + $Source + '" -B "' + $Build + '" -G Ninja "-DCMAKE_MAKE_PROGRAM=' +
        $Ninja + '" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=cl -DCMAKE_CXX_COMPILER=icx -DGGML_SYCL=ON -DGGML_SYCL_TARGET=INTEL -DGGML_SYCL_DNN=ON -DGGML_SYCL_F16=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_CURL=OFF')
    'if errorlevel 1 exit /b 1'
    ('"' + $CMake + '" --build "' + $Build + '" --target llama-server llama-completion llama-bench --parallel 4')
    'exit /b %errorlevel%'
}

function Install-SHEngine {
    param($Manifest, [string]$RuntimeRoot, [string]$Git, [string]$CMake, [string]$OneApi,
          [string]$EngineBinDirectory, [switch]$Offline, [string]$Ninja,
          [string]$VcVarsAllPath, [string]$WindowsSdkVersion, [string]$VisualStudioPath)
    $source = Join-Path $RuntimeRoot 'Arc-Engine-Bonsai'
    $build = Join-Path $source 'build-sycl2026'
    $bin = Join-Path $build 'bin'
    $server = Join-Path $bin 'llama-server.exe'
    $provenance = Join-Path $RuntimeRoot 'engine-provenance.txt'
    $pending = Join-Path $RuntimeRoot '.engine-install-pending.json'
    $expected = @('llama-server.exe', 'ggml-sycl.dll', 'llama-server-impl.dll')
    $mode = if ($EngineBinDirectory) { 'trusted-prebuilt' } else { 'pinned-source' }
    $note = if ($EngineBinDirectory) { 'User-supplied trusted native SYCL build; expected source commit: ' } else { 'Built from upstream commit ' }
    if (Test-Path -LiteralPath $provenance -PathType Leaf) {
        if ((Get-Content -LiteralPath $provenance -Raw) -notmatch [regex]::Escape($Manifest.engine.commit)) {
            throw 'The installed server is not from this release profile. Use a separate runtime root.'
        }
        $missing = @($expected | Where-Object { !(Test-Path -LiteralPath (Join-Path $bin $_) -PathType Leaf) })
        if (!$missing.Count) { return }
        throw ("Installed engine files are missing: " + ($missing -join ', ') + '. Use a new runtime root.')
    }
    $buildHash = $null
    $commands = $null
    if (!$EngineBinDirectory) {
        foreach ($tool in @($CMake,$Ninja)) {
            if (!$tool -or !(Test-Path -LiteralPath $tool -PathType Leaf)) {
                throw 'The pinned standalone CMake and Ninja are required for a native source build.'
            }
        }
        Assert-SHNativeBuildCache -Build $build -CMake $CMake -Ninja $Ninja
        $parameters = @{Source=$source; Build=$build; CMake=$CMake; Ninja=$Ninja; OneApi=$OneApi;
            VcVarsAllPath=$VcVarsAllPath; WindowsSdkVersion=$WindowsSdkVersion; VisualStudioPath=$VisualStudioPath}
        $commands = @(Get-SHEngineBuildCommands @parameters)
    }
    if ($EngineBinDirectory) {
        $inputBin = Get-Item -LiteralPath $EngineBinDirectory
        if ($inputBin.LinkType -in @('SymbolicLink','Junction') -or $inputBin.FullName -ieq $bin) {
            throw '-EngineBinDirectory must point at a separate real trusted bin directory.'
        }
        $inputBin = $inputBin.FullName
        foreach ($needed in $expected) {
            $file = Get-Item -LiteralPath (Join-Path $inputBin $needed) -ErrorAction SilentlyContinue
            if (!$file -or $file.PSIsContainer -or $file.LinkType -in @('SymbolicLink','Junction')) {
                throw "-EngineBinDirectory is incomplete or linked: $needed. Supply the bin directory of a trusted matching SYCL build."
            }
        }
        $buildHash = (Get-FileHash -LiteralPath (Join-Path $inputBin 'llama-server.exe') -Algorithm SHA256).Hash
    }
    if (!$EngineBinDirectory -and $Offline -and !(Test-Path -LiteralPath (Join-Path $source '.git'))) {
        throw '-Offline requires -EngineBinDirectory or an existing staged upstream checkout in this runtime root.'
    }
    if (Test-Path -LiteralPath $pending -PathType Leaf) {
        $intent = Get-Content -LiteralPath $pending -Raw | ConvertFrom-Json
        if ($intent.commit -cne $Manifest.engine.commit -or $intent.mode -cne $mode -or $intent.hash -cne $buildHash) {
            throw 'An interrupted engine setup used different inputs. Re-run with the original inputs or use a fresh runtime root.'
        }
    } else {
        if (Test-Path -LiteralPath $server -PathType Leaf) {
            throw 'The server has no recorded build or copy intent. It will not be reused. Choose a clean runtime root.'
        }
        # Save intent before engine files can appear; write privately and promote atomically.
        $intentNew = "$pending.$([Guid]::NewGuid().ToString('N'))"
        @{commit=$Manifest.engine.commit; mode=$mode; hash=$buildHash} | ConvertTo-Json -Compress |
            Set-Content -LiteralPath $intentNew -Encoding ascii
        Move-Item -LiteralPath $intentNew -Destination $pending
    }
    if ($EngineBinDirectory) {
        [void](New-Item -Path $bin -ItemType Directory -Force)
        $allowed = '^(ggml(?:-[a-z0-9-]+)?|llama(?:-common|-server-impl|-bench-impl|-completion-impl)?|mtmd)\.dll$|^llama-(server|completion|bench)\.exe$'
        Get-ChildItem -LiteralPath $inputBin -File | Where-Object Name -match $allowed | ForEach-Object {
            if ($_.LinkType -in @('SymbolicLink','Junction')) { throw 'Refusing a linked engine binary.' }
            $copied = Join-Path $bin $_.Name
            # Retry a partial copy from the same source, never delete or recreate the build directory.
            Copy-Item -LiteralPath $_.FullName -Destination $copied -Force
            if ((Get-FileHash -LiteralPath $copied).Hash -cne (Get-FileHash -LiteralPath $_.FullName).Hash) {
                throw 'Copied engine file did not match the supplied source.'
            }
        }
        Complete-SHEngine -Paths $expected -Directory $bin -Pending $pending -Provenance $provenance -Evidence ($note + $Manifest.engine.commit)
        return
    }
    [void](New-Item -Path $source -ItemType Directory -Force)
    if (!(Test-Path -LiteralPath (Join-Path $source '.git'))) {
        $template = Join-Path $RuntimeRoot '.empty-git-template'
        [void](New-Item -Path $template -ItemType Directory -Force)
        if (Get-ChildItem -LiteralPath $template -Force | Select-Object -First 1) { throw 'The private Git template directory is not empty.' }
        Invoke-SHGit $Git @('-C', $source, 'init', "--template=$template") 'Engine checkout initialization'
        Invoke-SHGit $Git @('-C', $source, 'remote', 'add', 'origin', $Manifest.engine.url) 'Engine remote setup'
    }
    $remote = (Invoke-SHGit $Git @('-C', $source, 'remote', 'get-url', 'origin') 'Engine remote check' | Out-String).Trim()
    if ($remote -cne $Manifest.engine.url) { throw 'Existing engine checkout has an unexpected upstream; use a new runtime root.' }
    if (!$Offline) {
        Invoke-SHGit $Git @('-C', $source, 'fetch', '--depth=1', 'origin', $Manifest.engine.commit) 'Pinned engine fetch'
    }
    $state = (Invoke-SHGit $Git @('-C', $source, 'diff', '--name-only') 'Engine checkout check' | Out-String).Trim()
    $staged = (Invoke-SHGit $Git @('-C', $source, 'diff', '--cached', '--name-only') 'Engine checkout check' | Out-String).Trim()
    if ($state -or $staged) { throw 'The staged engine sources have local edits. Use a new runtime root.' }
    Invoke-SHGit $Git @('-C', $source, 'checkout', '--detach', $Manifest.engine.commit) 'Pinned engine checkout'
    $actual = (Invoke-SHGit $Git @('-C', $source, 'rev-parse', 'HEAD') 'Engine hash check' | Out-String).Trim()
    if ($actual -cne $Manifest.engine.commit) { throw 'The engine checkout does not match the pinned commit.' }
    $remaining = (Invoke-SHGit $Git @('-C', $source, 'status', '--porcelain', '--untracked-files=no') 'Pinned engine worktree check' | Out-String).Trim()
    if ($remaining) { throw 'The pinned checkout is incomplete or modified. Use a short local runtime path and retry in a fresh folder.' }
    # Keep the probe, configure and compile in the same initialized process.
    Assert-SHCmdPath $RuntimeRoot
    $batch = Join-Path $RuntimeRoot ("build-native-{0}.cmd" -f [Guid]::NewGuid().ToString('N'))
    try {
        $commands | Set-Content -LiteralPath $batch -Encoding ASCII
        Invoke-SHNative $batch @() 'Native Intel SYCL build'
    } finally {
        if (Test-Path -LiteralPath $batch -PathType Leaf) { Remove-Item -LiteralPath $batch }
    }
    Complete-SHEngine -Paths $expected -Directory $bin -Pending $pending -Provenance $provenance -Evidence ($note + $Manifest.engine.commit)
}

function Complete-SHEngine {
    param([string[]]$Paths, [string]$Directory, [string]$Pending, [string]$Provenance, [string]$Evidence)
    foreach ($file in $Paths) {
        $item = Get-Item -LiteralPath (Join-Path $Directory $file) -ErrorAction SilentlyContinue
        if (!$item -or $item.PSIsContainer -or !$item.Length -or $item.LinkType -in @('SymbolicLink','Junction')) {
            throw "The expected native SYCL build did not produce a regular nonempty $file."
        }
    }
    $new = "$Provenance.$([Guid]::NewGuid().ToString('N'))"
    $Evidence | Set-Content -LiteralPath $new -Encoding ASCII
    Move-Item -LiteralPath $new -Destination $Provenance
    Remove-Item -LiteralPath $Pending
}
