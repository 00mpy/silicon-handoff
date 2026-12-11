# Native Windows setup

## Hardware preflight

Start with the [read-only Windows hardware profile](hardware-profile.md) to see every Windows-visible GPU and NPU, RAM and GPU memory, candidate backends, and manual tasks. `.\scripts\Install.ps1 -ProfileOnly` exits immediately after the same scan. For the dependency plan and reuse decisions, use `.\scripts\Install.ps1 -PlanOnly -Components full`.

## Prerequisites and storage

Use Windows x64, a normal Windows account and PowerShell 7.2 or later. The installer supports 64-bit CPython 3.12, 3.13 and 3.14 with pip, venv and Tk. CPython 3.12 is the reference-tested version. An engine built from source needs Microsoft's x64 C++ tools and a complete Windows SDK. The [native build section](#native-engine-build-prerequisites) explains when those are needed and how to install them. Install the graphics driver and optional NPU driver from Intel/OEM sources rather than changing drivers from an unattended script. Use [Intel's NPU driver notes](https://www.intel.com/content/www/us/en/download/794734/intel-npu-driver-windows.html) and [OpenVINO's compatibility notes](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino.html) for this specific generation before enabling the optional NPU path.

Default runtime: `%LOCALAPPDATA%\SiliconHandoff\runtime`. The same application's state directory also holds its generated local credential and lifecycle metadata. Do not place either in your repository, a synced folder, an archive shared with someone else or a network share. You can keep the repository in OneDrive for editing. If the installer rejects a Files On-Demand placeholder or a linked path, run setup from a regular local Windows checkout or a local copy of the reviewed release. Keep the destination outside synced storage; do not bypass the file or destination checks. Plan for extra disk space for the model, engine build, toolchain and optional BGE files. No use of WSL or Docker is necessary.

## Install modes

### Start without a checkout

Download `Install-FromGitHub.ps1` from the official [Silicon Handoff launcher on GitHub](https://github.com/00mpy/silicon-handoff/blob/main/Install-FromGitHub.ps1), inspect the downloaded file, then open PowerShell 7.2 or later in its folder:

~~~powershell
.\Install-FromGitHub.ps1
~~~

This entry point shows the component choices before retrieving any setup source. After you approve, it downloads the exact pinned GitHub snapshot, checks its SHA-256, and hands the chosen components to the same Windows installer. It does not need Git to fetch the snapshot. Git is still required for the core runtime; setup detects it and can offer installation if needed. During an interactive online apply, the launcher can also offer missing Microsoft C++ and Windows SDK setup. Each host package still needs its own approval. After a completed install, the launcher keeps a verified setup copy outside the runtime and prints where to find the verification script, wizard and project setup tools.

To see just the selection without fetching or writing, run `.\Install-FromGitHub.ps1 -Components 'core,shortcut' -PlanOnly`. Unlike the checkout installer's plan, this preview does not inventory all host dependencies; those are checked by the Windows installer after an approved fetch. To fetch the verified source and run its full read-only dependency plan, run `.\Install-FromGitHub.ps1 -Components 'core,shortcut' -InstallerPlanOnly -Apply`. That command fetches and verifies source but does not install components. Use the published launcher for an apply; an unpinned development copy cannot fetch setup. If GitHub repackages a snapshot and the archive hash no longer matches, setup stops. Use a newly pinned launcher or a reviewed checkout instead. Run the downloaded script as a file, not by piping a web response into PowerShell.

### Choose what to install

Run from a regular local checkout. For the guided setup, open the Windows wizard:

~~~powershell
pwsh -NoProfile -STA -File .\scripts\Install-Wizard.ps1
~~~

Choose a runtime folder and the components you need. **Preview plan** opens a visible PowerShell window and runs the read-only component plan. **Start setup** opens a visible PowerShell window for progress, approvals and any manual action. Keep the setup window open until it completes. The wizard is for installation; the everyday control panel and background services are unchanged.

The core Windows runtime is required for every profile; choosing an add-on includes core automatically. The optional choices are Intel NPU ranking, knowledge links for reviews, .NET 11/Roslyn mapping, a locally supplied Ctags kit, and the Start menu shortcut. Setup checks the prerequisites for the components you selected. For example, Roslyn requires the .NET 11 SDK, and Ctags needs a compatible local kit; a matching installed or trusted prebuilt engine avoids the source-build tools. Leaving an installed add-on unselected does not uninstall it. Changing the existing knowledge-review default requires separate approval.

You can also run `.\scripts\Install.ps1` directly for interactive selection. For reproducible plan and apply commands, pass the same comma-separated `-Components` list and the same runtime options in both. Examples:

~~~powershell
# Core only; no optional NPU, knowledge default, Roslyn, Ctags or shortcut.
.\scripts\Install.ps1 -PlanOnly -Components 'core'

# Core, Intel NPU, knowledge reviews and a Start menu shortcut.
.\scripts\Install.ps1 -PlanOnly -Components 'core,npu,knowledge,shortcut'
~~~

Once the selected plan is right, repeat the same command without `-PlanOnly` or select **Start setup** in the wizard. The wizard and installer may stop for a manual prerequisite, vendor setup, elevation or restart. Follow the displayed instructions and use the same selected components and runtime when you return. They do not silently fix Windows, driver or Intel toolchain problems.

`-PlanOnly` does not create or modify the runtime, contact release servers, prompt, compile, or change services or shortcuts. It reports which components would be `new`, `reuse`, `replace`, `blocked` or `skip`, and why. `-CheckOnly` gives the same read-only preflight but fails if known prerequisites are missing or an in-place change is blocked. Neither mode proves that the installed runtime works.

A normal online run may display a notice about a newer stable release from the official [Silicon Handoff releases](https://github.com/00mpy/silicon-handoff/releases) page. The notice does not pull code, download an installer, apply an update or change the dependency versions in this checkout. Review and select the release yourself. A source checkout without an exact stable tag can see the latest published tag but cannot be compared reliably.

See the [complete prerequisite checklist](prerequisites.md) for tested versions and official sources. The installer uses the pins in [dependencies.json](../dependencies.json), not the latest versions advertised by external projects. It does not silently install or update system tools. An interactive online apply can offer approved vendor installers for missing prerequisites. Preview, offline and non-interactive modes do not launch them. Resolve missing system prerequisites from their official publishers, open a new PowerShell session, and rerun the plan. Do not change execution policy system-wide. For a ZIP blocked by Mark of the Web, verify its origin and inspect the specific script before using Windows' per-file unblock option.

| Scenario | Option |
| --- | --- |
| Select components explicitly | `-Components 'core,npu,knowledge,roslyn,ctags,shortcut'` (choose a subset; Ctags also needs `-CtagsDirectory`) |
| Separate local runtime outside the repo/sync | `-RuntimeRoot <absolute local folder>` |
| Intel setup cannot find your installed version | `-OneApiVars <absolute oneapi-vars.bat>` |
| Select Python explicitly | `-PythonExe <absolute python.exe>` |
| Use an existing supported Visual Studio or Build Tools install | `-VisualStudioPath <absolute installation folder>`; optional `-WindowsSdkVersion <installed SDK version>` |
| Give permission to offer Microsoft host tool installation for a source build | `-InstallMicrosoftBuildTools`; the Microsoft installer still requires confirmation |
| Supply a trusted engine built from the pinned source commit | `-EngineBinDirectory <path to bin>` |
| Supply the pinned model, archive and other artifacts locally | `-ArtifactDirectory <directory>` |
| Forbid release checks and artifact/package downloads | `-Offline`; add `-WheelDirectory <directory>` when installing NPU packages from local wheels |
| Keep existing Intel NPU components as they are | `-SkipNpu`; otherwise selected when Windows reports a working Intel NPU. `-EnableNpu` requests it explicitly. |
| Keep the existing native C# graph component as it is | `-SkipCSharpGraph`; otherwise selected when the .NET 11 SDK is available. `-BuildCSharpGraph` requests it explicitly. |
| Supply Universal Ctags | `-CtagsDirectory <directory containing ctags.exe>`; not downloaded automatically |
| Leave Start menu shortcuts unchanged | `-NoShortcut` |
| Suppress confirmation prompts | `-NonInteractive`; does not approve replacements |

NPU and native C# graph detection are setup hints, not proof of compatibility. The optional pinned NPU packages also need wheels compatible with the selected Python version. For an unavailable SDK, the lightweight code map still works. If the NPU setup cannot be installed or verified, skip it for setup and use CPU lexical fallback. A skip flag leaves already installed optional components alone; it is not an uninstall or a runtime device override. Verify NPU execution separately before relying on it.

Offline setup still needs matching local dependencies. Supply the pinned artifact files for any missing items and all required wheels, including transitive dependencies, if you are installing NPU support. For offline source builds, supply the pinned source and build tools described below. A trusted matching prebuilt kit avoids the source-build prerequisites. An incomplete wheel set or wrong artifact hash is not repaired from the internet in offline mode. The Roslyn build uses the SDK's own assemblies; do not add private package feeds.

### If setup stops for a host prerequisite

An interactive online apply checks the requirements of your selected components before changing runtime files. Missing Git, CPython, the x64 Visual C++ Redistributable, and .NET 11 SDK when Roslyn is selected can be offered through Microsoft WinGet. A compatible Python already installed is reused; 3.14 x64 is the approved offer when Python is missing. The Intel oneAPI 2026.2 toolkit and separate Intel GPU-enabled oneDNN 2026.1 can be offered through their signed Intel installers. Each offered package needs its own consent. If the registered Microsoft WinGet source is missing, unrecognized or blocked, use the official manual link shown rather than a different package source.

Complete any vendor dialogs or requested restart, then open a fresh PowerShell and rerun setup with the same selections. Keep the final PowerShell message in view; it tells you whether runtime setup finished or whether another prerequisite is needed. If an offer cannot run or you decline, follow the official manual link shown. Windows support, PowerShell itself and Intel graphics/NPU driver changes remain manual. Setup does not update a working external tool merely because a newer release exists.

## Native engine build prerequisites

The installer uses [standalone CMake 4.4.4](https://github.com/Kitware/CMake/releases/tag/v4.4.4) and [Ninja 1.13.2](https://github.com/ninja-build/ninja/releases/tag/v1.13.2) for native x64 source builds. It verifies the pinned archives and installs them privately inside the runtime; it does not use Visual Studio's bundled copies or change your machine's PATH. CMake configures the build and Ninja runs its steps. Ninja does not need a Windows SDK itself: the compiler, resource compiler and linker use the SDK's headers, libraries and tools.

A native build still needs Intel oneAPI DPC++/SYCL and oneMKL, Intel GPU-enabled oneDNN, a compatible [Microsoft C++ desktop toolchain](https://learn.microsoft.com/en-us/cpp/build/vscpp-step-0-installation) and a complete supported [Windows SDK](https://learn.microsoft.com/en-us/windows/apps/windows-sdk/). The working reference configuration used SDK **10.0.28000.0**. The supported floor for this setup is **10.0.26100.0**. Setup reuses a complete compatible host installation and checks the build chain in the oneAPI environment. A matching engine already installed, or a trusted prebuilt from the pinned commit, skips CMake, Ninja and local compilation when compatible runtime libraries are already installed. If those libraries are missing, the full Intel Toolkit installer for Windows may still check for Visual Studio or Build Tools. That is a vendor setup prerequisite, not a request to rebuild the prebuilt engine. Intel lists compatible GPU-enabled oneDNN as a [separate Windows installation](https://www.intel.com/content/www/us/en/docs/oneapi-toolkit/installation-guide-windows/latest/install-standalone-tools.html) in the [oneAPI 2026 release notes](https://www.intel.com/content/www/us/en/developer/articles/release-notes/oneapi-toolkit/2026.html).

### If the plan says MSVC or Windows SDK is missing

For an interactive online installation, select **Offer Microsoft C++ and Windows SDK setup if needed** in the wizard, or rerun setup with `-InstallMicrosoftBuildTools` only if you want it to offer the official Microsoft installer. Review and confirm the host change when prompted; Windows may show a UAC prompt for Microsoft's installer. Setup does not silently install host tools in a plain run. `-PlanOnly`, `-CheckOnly`, `-Offline` and `-NonInteractive` cannot approve or start that installation.

To install manually, open [Visual Studio downloads](https://visualstudio.microsoft.com/downloads/) and choose **Build Tools for Visual Studio**, or modify a compatible existing Visual Studio installation using Visual Studio Installer. Select **Desktop development with C++**, including **MSVC x64/x86 build tools** and a supported **Windows 11 SDK**. You do not need Visual Studio's optional CMake/Ninja component for this project. Complete any restart requested by Microsoft, open PowerShell again and rerun the plan. If setup picked the wrong installation or SDK, select the installed ones explicitly:

~~~powershell
$vs = Read-Host 'Full path of the Visual Studio or Build Tools installation'
.\scripts\Install.ps1 -VisualStudioPath $vs -WindowsSdkVersion '10.0.28000.0' -PlanOnly
~~~

Use the SDK version actually installed. Apply with the same arguments only after the plan is right.

### Build offline or supply the portable files yourself

For an offline source build, use a recognized Silicon Handoff runtime with the exact pinned upstream Git checkout already staged, and install compatible oneAPI/MSVC/Windows SDK locally. Do not pre-populate a new unmarked runtime or bypass its ownership checks; use a trusted matching prebuilt engine for a fresh offline install. Download the two official x64 release archives, `cmake-4.4.4-windows-x86_64.zip` and `ninja-win.zip`, on a connected machine. Keep their original filenames, and put them in `-ArtifactDirectory` along with any other missing pinned artifacts. A verified cached copy can be reused instead. The installer checks the SHA-256 values from [dependencies.json](../dependencies.json), including offline. Plan with `-Offline` before applying. Use `-EngineBinDirectory` if you have a separate, trusted matching prebuilt engine and do not want to build the source.

## Upgrade an existing Silicon Handoff runtime

1. Point `-PlanOnly` at the existing **Silicon Handoff** runtime, not at a source checkout or an unrelated local AI installation. A nonempty folder without a recognized Silicon Handoff marker is not adopted, migrated or overwritten. The plan is read-only, so you can inspect it before stopping anything.
2. Stop **Silicon Handoff Control** services normally before applying an upgrade. The installer does not stop running processes. For an accepted in-place update, rerun the same command without `-PlanOnly`. An in-place update preserves project registrations and results; keep a separate backup if you need to roll back.
3. Matching components are reused. For eligible in-place replacements the installer asks separately before writes; declining a required change aborts the apply without changes, and declining an optional one keeps that component or component group as it is. `-NonInteractive` cannot consent for you.
4. After a successful apply, run `Test-Install.ps1 -VerifyArtifacts -Unit` against the same root. If you intend to use NPU ranking, also run `Test-Install.ps1 -Npu` separately.

### When the engine is reused or rebuilt

A compatible engine with recorded provenance matching the pinned commit and the expected core files is reused. CMake, Ninja and the C++ tools only run to build a missing native engine from source or resume an interrupted build with the same recorded inputs. If the plan reports a matching interrupted build or prebuilt copy, keep the original setup options and kit, then explicitly approve the repair. Do not delete its record or copy an unrelated server over it. A trusted prebuilt kit still needs the compatible oneAPI runtime.

The installer chooses a **separate runtime** rather than overwriting an incompatible or unrecognized core. Examples include a different recorded engine commit, missing core files from a completed engine install, an incompatible private Python environment, a different core model or OpenCode version, or a same-name immutable artifact with the wrong hash. Keep the old profile, and plan a new one on a fixed local drive:

~~~powershell
$next = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime-next'
.\scripts\Install.ps1 -RuntimeRoot $next -PlanOnly
~~~

A separate runtime is not an automatic migration. Review the plan before applying it; the existing files stay where they are. To leave Start menu entries unchanged, include `-NoShortcut`. Where a new shortcut is created beside an existing one, use the one reported for your chosen runtime. Separate folders preserve each runtime's binaries and artifacts, but they share loopback ports and default per-user state. Run only one runtime's services at a time; this is not full isolation.

## Optional native control panel

The standard installer still creates a **Silicon Handoff Control** shortcut for the classic Tk panel. The WPF panel is a separate, source-built option for Windows 11, not a component that the setup wizard installs automatically. Building it does not change the runtime, model or shortcut.

1. Use the [.NET 10 SDK for Windows x64](https://dotnet.microsoft.com/en-us/download/dotnet/10.0), or a newer SDK with the .NET 10 Windows Desktop targeting pack. Running the resulting app requires the **.NET 10 Desktop Runtime x64**; check for `Microsoft.WindowsDesktop.App 10.0.x` in `dotnet --list-runtimes`. This is separate from the optional .NET 11/Roslyn mapping feature.
2. From this checkout, build and try the simulated panel first. It cannot start local services or modify their settings.

   ~~~powershell
   dotnet build .\ui\ControlPanel\ControlPanel.csproj -c Release
   $panel = '.\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.exe'
   & $panel --preview-dark
   ~~~

3. To control an installed Silicon Handoff runtime, use a runtime installed or updated from the corresponding source, with the marked runtime and native control helper intact. Substitute the actual location if you used a custom root.

   ~~~powershell
   $runtime = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime'
   & $panel --runtime-root $runtime
   ~~~

The installed-runtime mode checks status on open. **Start services** starts the background broker and OpenCode without loading Bonsai. On a fresh public install, use **Open OpenCode** for the interactive terminal. **Open Web Address** opens the verified local address in your default browser; it requires a running managed service and an already authorised browser session. The public setup does not sign in your browser. If it asks for credentials, return to the panel and use the terminal. The panel shows the loaded model alias. **Idle memory settings** controls how the running broker unloads an idle model. The **Theme** menu offers **System**, **Light** and **Dark**. Status space is reserved in each card, so feedback does not move the controls. Closing the panel does not stop the background services.

The native panel distinguishes **Live** workload activity from the **Last** recorded engine timing. CPU activity can be host-side work, so it is not proof of model offload. Tokens per second are shown only when a supported engine emits them. The panel can observe recognised local benchmarks without contacting their inference endpoints; unsupported or silent engines remain unknown. The idle countdown is for the managed model only. For the precise scope and local data collected, see the [telemetry notes](../ui/ControlPanel/README.md#workload-and-memory-display).

Keep the existing Start shortcut as the fallback and do not point the public panel at an older, separate Apex profile. See the [control panel source notes](../ui/ControlPanel/README.md) and the [native panel test steps](testing.md#verify-the-native-control-panel).

## Review your own code

Register only a trusted local Git worktree that already has an initial commit. Use a short non-sensitive ID; a Codex client can see job metadata such as this ID and the chosen route.

~~~powershell
.\scripts\Register-Project.ps1 -Id my-app -Path C:\Projects\MyApp
$job = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime\ReviewBridge\jobs-v2\Job.cmd'
& $job projects
& $job review --project my-app --scope working --hardware auto --focus "Check this diff for regressions"
~~~

Supported scopes: `working` (tracked files and uncommitted changes), `staged`, `last-commit` and `head`. A new, untracked file is not reviewed until you stage it or commit it. Cloud placeholders or exotic file types can be skipped; hydrate a trusted checkout locally or use `head`/`staged` to read Git contents. Open the local result directory to read the full review, and inspect any proposed diff before independently applying it. The bridge does not run tests from an arbitrary project or automatically write into it. Only the included tiny regression fixture gets automatic execution of its constrained test recipe.

### Directed calls

~~~powershell
& $job graph --project my-app --scope head --hardware cpu
& $job rank --project my-app --scope head --hardware npu --focus "Where is retry configured?"
& $job review --project my-app --scope staged --hardware mixed --engine gpu --rank auto --schedule auto --focus "Check the error handling"
& $job generate --hardware gpu --tokens 48 --focus "List two ways to test a date parser"
& $job stats
~~~

### Enable and verify Intel NPU ranking

Setup selects NPU components when Windows detects a working Intel NPU. If the plan misses a compatible device you have already verified, use `.\scripts\Install.ps1 -EnableNpu`. Then run `.\scripts\Test-Install.ps1 -Npu` with GPU inference stopped to verify the path. The driver, OpenVINO and the pinned BGE export are required for NPU ranking. The bridge also works without the optional NPU components.

Automatic ranking tries the NPU when there are eligible source candidates. That applies to automatic ranking and to review or fix jobs with `--hardware auto` or mixed `--rank auto`. A short candidate list does not disable the NPU. If the automatic NPU attempt fails or the device cannot be verified, the job reports CPU lexical fallback. An explicit `rank --hardware npu` or mixed `--rank npu` request fails instead of substituting CPU. A standalone review pinned to `--hardware gpu` or `--hardware cpu`, or mixed mode with `--rank cpu` or no ranking choice, uses ordinary CPU lookup. There is no ranking call if there are no eligible source candidates.

Check the local receipt: `rank_requested` records the preferred ranking device, `rank_attempted` and `rank_device` distinguish an attempt from actual use, and `rank_reason` / `rank_fallback` explain the path. The NPU finds context; it does not generate tokens, control services or write files. Bonsai generation defaults to Arc GPU. CPU-only generation is explicit and should not run alongside another large model. Other model servers are outside this project's memory guard.

## Connect Codex on the same PC

Run `.\scripts\Enable-Codex.ps1` to print a configuration block. Review it and add it once to your [Codex MCP configuration](https://developers.openai.com/codex/mcp), then restart Codex. The default tool approval is prompt; only `run_local_ai_job` is exposed. This is local STDIO, not an HTTP tunnel or a connector for cloud-only ChatGPT. A Dot with authorised access to the Windows machine can invoke the same local job interface, using the same approved project and scope. OpenCode standalone can be used without Codex. Hosted orchestration should use a short instruction, local job metadata and approved excerpts rather than send repository contents outside the PC.

Background services have no terminal window. OpenCode deliberately opens a terminal only when you request the interactive session from the control panel. An explicitly opened shell or provider sign-in is separate from the background service.

## Stop, update or remove

Use **Stop services** before an update. Re-run the same installer after reviewing changes; preserve your own local registered-project file and any results you need. Stop services and remove the Start menu shortcut if retiring the setup. Manually remove the chosen runtime directory and the application's local state directory only after checking both paths and preserving reports if needed. Remove only the `silicon_handoff` Codex configuration block. Do not remove shared system prerequisites that other applications use.
