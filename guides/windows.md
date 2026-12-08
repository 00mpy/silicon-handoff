# Native Windows setup

## Prerequisites and storage

Use Windows x64, a normal Windows account and PowerShell. Visual Studio Community is one option if its license permits your use; Build Tools with the C++ x64 workload also supply the required compiler and SDK. Install the graphics driver and optional NPU driver from Intel/OEM sources rather than changing drivers from an unattended script. Use [Intel's NPU driver notes](https://www.intel.com/content/www/us/en/download/794734/intel-npu-driver-windows.html) and [OpenVINO's compatibility notes](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino.html) for this specific generation before enabling the optional NPU path.

Default runtime: `%LOCALAPPDATA%\SiliconHandoff\runtime`. The same application's state directory also holds its generated local credential and lifecycle metadata. Do not place either in your repository, a synced folder, an archive shared with someone else or a network share. The setup scripts can be checked into OneDrive; open the checkout locally to run them. Plan for extra disk space for the model, engine build, toolchain and optional BGE files. No use of WSL or Docker is necessary.

## Install modes

Run `.\scripts\Install.ps1 -CheckOnly` first. Install missing OS tools using their official installers, then start a new PowerShell session and re-run the check. Do not change execution policy system-wide for this project. For a ZIP download blocked by Mark of the Web, verify the origin and inspect the specific script before using Windows' per-file unblock action; follow your organisation's policy.

| Scenario | Option |
| --- | --- |
| A short local ASCII path outside the repo/sync (use this if the default path is rejected) | `-RuntimeRoot <absolute directory>` |
| Intel setup cannot find your installed version | `-OneApiVars <absolute oneapi-vars.bat>` |
| Select Python explicitly | `-PythonExe <absolute python.exe>` |
| Reuse a trusted engine built from the pinned commit | `-EngineBinDirectory <path to bin>` |
| Supply the locked artifacts separately | `-ArtifactDirectory <directory>`; add `-Offline` to prohibit installer artifact downloads |
| Optional NPU semantic path | `-EnableNpu`; for offline Python packages also pass `-WheelDirectory <directory>` |
| Optional Roslyn and/or Ctags mapping | `-BuildCSharpGraph` supplies the Roslyn graph if the matching .NET SDK is installed; `-CtagsDirectory <directory>` accepts a Ctags installation |
| No Start menu wrapper | `-NoShortcut` |

Exact artifact filenames and hashes are in [dependencies.json](../dependencies.json). Download installers and large artifacts separately from their upstream publishers. Supply an already built, matching engine for a fully offline setup. Optional native C# graph build targets .NET 11 and uses its SDK-shipped Roslyn assemblies; do not put private NuGet feeds into the package. Without optional tools, the bridge still does Git scoping and lexical retrieval. Graph results are navigation aids, not a proof of call-graph completeness.

## Upgrade an existing Silicon Handoff runtime

Stop the runtime through its normal control panel. From the updated checkout, rerun Install.ps1 against the same runtime root. Add -EnableNpu to install the pinned NPU packages and BGE model if they are missing. The installer checks the existing model, OpenCode, and matching engine before refreshing the bridge files, and retains the project registry and review history. A checksum mismatch or a different engine release stops the upgrade; don't copy these files over an unrelated OpenCode or custom Apex installation. Use a separate runtime root for those setups.

To keep the existing Start menu entry as it is, use -NoShortcut. After the upgrade, run Test-Install.ps1 against the same root with -VerifyArtifacts and, if NPU support is enabled, -Npu. Rerunning without -EnableNpu does not uninstall an existing NPU setup.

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

Install using `.\scripts\Install.ps1 -EnableNpu`, then run `.\scripts\Test-Install.ps1 -Npu` with GPU inference stopped to verify the Intel NPU path. The driver, OpenVINO and the pinned BGE export are required for NPU ranking. The bridge also works without the optional NPU components.

Automatic ranking tries the NPU when there are eligible source candidates. That applies to automatic ranking and to review or fix jobs with `--hardware auto` or mixed `--rank auto`. A short candidate list does not disable the NPU. If the automatic NPU attempt fails or the device cannot be verified, the job reports CPU lexical fallback. An explicit `rank --hardware npu` or mixed `--rank npu` request fails instead of substituting CPU. A standalone review pinned to `--hardware gpu` or `--hardware cpu`, or mixed mode with `--rank cpu` or no ranking choice, uses ordinary CPU lookup. There is no ranking call if there are no eligible source candidates.

Check the local receipt: `rank_requested` records the preferred ranking device, `rank_attempted` and `rank_device` distinguish an attempt from actual use, and `rank_reason` / `rank_fallback` explain the path. The NPU finds context; it does not generate tokens, control services or write files. Bonsai generation defaults to Arc GPU. CPU-only generation is explicit and should not run alongside another large model. Other model servers are outside this project's memory guard.

## Connect Codex on the same PC

Run `.\scripts\Enable-Codex.ps1` to print a configuration block. Review it and add it once to your [Codex MCP configuration](https://developers.openai.com/codex/mcp), then restart Codex. The default tool approval is prompt; only `run_local_ai_job` is exposed. This is local STDIO, not an HTTP tunnel or a connector for cloud-only ChatGPT. A Dot with authorised access to the Windows machine can invoke the same local job interface, using the same approved project and scope. OpenCode standalone can be used without Codex. Hosted orchestration should use a short instruction, local job metadata and approved excerpts rather than send repository contents outside the PC.

Background services have no terminal window. OpenCode deliberately opens a terminal only when you request the interactive session from the control panel. An explicitly opened shell or provider sign-in is separate from the background service.

## Stop, update or remove

Use **Stop services** before an update. Re-run the same installer after reviewing changes; preserve your own local registered-project file and any results you need. Stop services and remove the Start menu shortcut if retiring the setup. Manually remove the chosen runtime directory and the application's local state directory only after checking both paths and preserving reports if needed. Remove only the `silicon_handoff` Codex configuration block. Do not remove shared system prerequisites that other applications use.
