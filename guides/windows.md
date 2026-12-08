# Native Windows setup

## Prerequisites and storage

Use Windows x64, a normal Windows account and PowerShell 7.2 or later. The installer supports 64-bit CPython 3.12, 3.13 and 3.14 with pip, venv and Tk. CPython 3.12 is the reference-tested version. Visual Studio Community is one option if its license permits your use; Build Tools with the C++ x64 workload also supply the required compiler and SDK. Install the graphics driver and optional NPU driver from Intel/OEM sources rather than changing drivers from an unattended script. Use [Intel's NPU driver notes](https://www.intel.com/content/www/us/en/download/794734/intel-npu-driver-windows.html) and [OpenVINO's compatibility notes](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino.html) for this specific generation before enabling the optional NPU path.

Default runtime: `%LOCALAPPDATA%\SiliconHandoff\runtime`. The same application's state directory also holds its generated local credential and lifecycle metadata. Do not place either in your repository, a synced folder, an archive shared with someone else or a network share. You can keep the repository in OneDrive for editing. If the installer rejects a Files On-Demand placeholder or a linked path, run setup from a regular local Windows checkout or a local copy of the reviewed release. Keep the destination outside synced storage; do not bypass the file or destination checks. Plan for extra disk space for the model, engine build, toolchain and optional BGE files. No use of WSL or Docker is necessary.

## Install modes

Start with a read-only component plan. Use the same options and runtime path in the plan and the apply command:

~~~powershell
.\scripts\Install.ps1 -PlanOnly
.\scripts\Install.ps1
~~~

`-PlanOnly` does not create or modify the runtime, contact release servers, prompt, compile, or change services or shortcuts. It reports which components would be `new`, `reuse`, `replace`, `blocked` or `skip`, and why. `-CheckOnly` gives the same read-only preflight but fails if known prerequisites are missing or an in-place change is blocked. Neither mode proves that the installed runtime works.

A normal online run may display a notice about a newer stable release from the official [Silicon Handoff releases](https://github.com/00mpy/silicon-handoff/releases) page. The notice does not pull code, download an installer, apply an update or change the dependency versions in this checkout. Review and select the release yourself. A source checkout without an exact stable tag can see the latest published tag but cannot be compared reliably.

The installer uses the pins in [dependencies.json](../dependencies.json), not the latest versions advertised by external projects. It does not install or update Windows drivers, Intel oneAPI, Visual Studio, system Python, the .NET SDK or Ctags on your behalf. Resolve missing system prerequisites from their official publishers, open a new PowerShell session, and rerun the plan. Do not change execution policy system-wide. For a ZIP blocked by Mark of the Web, verify its origin and inspect the specific script before using Windows' per-file unblock option.

| Scenario | Option |
| --- | --- |
| Separate local runtime outside the repo/sync | `-RuntimeRoot <absolute local folder>` |
| Intel setup cannot find your installed version | `-OneApiVars <absolute oneapi-vars.bat>` |
| Select Python explicitly | `-PythonExe <absolute python.exe>` |
| Supply a trusted engine built from the pinned source commit | `-EngineBinDirectory <path to bin>` |
| Supply the pinned model, archive and other artifacts locally | `-ArtifactDirectory <directory>` |
| Forbid release checks and artifact/package downloads | `-Offline`; add `-WheelDirectory <directory>` when installing NPU packages from local wheels |
| Keep existing Intel NPU components as they are | `-SkipNpu`; otherwise selected when Windows reports a working Intel NPU. `-EnableNpu` requests it explicitly. |
| Keep the existing native C# graph component as it is | `-SkipCSharpGraph`; otherwise selected when the .NET 11 SDK is available. `-BuildCSharpGraph` requests it explicitly. |
| Supply Universal Ctags | `-CtagsDirectory <directory containing ctags.exe>`; not downloaded automatically |
| Leave Start menu shortcuts unchanged | `-NoShortcut` |
| Suppress confirmation prompts | `-NonInteractive`; does not approve replacements |

NPU and native C# graph detection are setup hints, not proof of compatibility. The optional pinned NPU packages also need wheels compatible with the selected Python version. For an unavailable SDK, the lightweight code map still works. If the NPU setup cannot be installed or verified, skip it for setup and use CPU lexical fallback. A skip flag leaves already installed optional components alone; it is not an uninstall or a runtime device override. Verify NPU execution separately before relying on it.

Offline setup still needs matching local dependencies. Supply the pinned artifact files for any missing items and all required wheels, including transitive dependencies, if you are installing NPU support. For a new offline engine setup, supply a trusted matching prebuilt kit, or an already staged local checkout of the pinned engine commit and its build tools. An incomplete wheel set or wrong artifact hash is not repaired from the internet in offline mode. The Roslyn build uses the SDK's own assemblies; do not add private package feeds.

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
