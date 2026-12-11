# Silicon Handoff

**A local-first AI coding setup for Windows.**

The aim is to hand a code review to your own workstation without uploading the checkout to a model provider. The bridge freezes eligible Git-tracked files, builds a small review packet, and submits it to a verified local model endpoint. OpenCode is also available for interactive work. It returns a review or a proposed patch. Nothing is committed or pushed for you. Most people should start with read-only review.

This is the setup, glue code and test recipe. It is not a model, a fork of OpenCode, or a recommendation to buy particular hardware.

## Quick start

Use native **64-bit Windows 11** and **PowerShell 7.2+**. You can keep the Git repo in OneDrive for editing; if the installer rejects synced placeholders or linked files, run it from a regular local checkout. Keep the runtime, models, reports and credentials outside both the repository and synced storage.

1. Start with the [read-only Windows hardware profile](guides/hardware-profile.md): run `.\scripts\Get-HardwareProfile.ps1` from a complete checkout. It identifies compute devices, memory limits, candidate backends, and manual checks. Then use native Windows 11 x64 with [PowerShell 7.2 or later](https://learn.microsoft.com/en-us/powershell/scripting/install/install-powershell-on-windows). Setup starts with the same scan, then offers component selection and checks the required host tools and tells you what is missing. The runtime supports [x64 CPython 3.12–3.14](https://www.python.org/downloads/windows/); 3.12 is the reference-tested version. See the [native build options](guides/windows.md#native-engine-build-prerequisites) if you build the engine rather than reuse a matching one. Do not use administrator mode for day-to-day operation.
2. [Download the standalone setup script](guides/windows.md#start-without-a-checkout) to choose components and fetch the verified setup without cloning. If you already have a local checkout, open PowerShell in it and use the wizard:

   ~~~powershell
   pwsh -NoProfile -STA -File .\scripts\Install-Wizard.ps1
   ~~~

   The wizard opens a visible PowerShell window for the plan or install. If you prefer the command line, run `.\scripts\Install.ps1 -PlanOnly -Components 'core'` for a minimal preview, or [choose additional components](guides/windows.md#choose-what-to-install). Setup uses the pins in this checkout, reuses matching components and asks before supported in-place replacements. A fresh setup needs roughly 6 GB for the model download plus toolchain files. Run `.\scripts\Test-Install.ps1 -Unit` after setup.
3. With both existing and new local AI services stopped, use the included synthetic fixture to verify first generation and review. The test starts and stops its own services:

   ~~~powershell
   .\scripts\Test-Install.ps1 -Live
   ~~~

4. In daily use, open **Silicon Handoff Control** from Start and select **Start services**. That starts the private loopback services, not the model. [Register a trusted Git checkout](guides/windows.md#review-your-own-code), then start with `review --hardware auto`. [Codex MCP](guides/windows.md#connect-codex-on-the-same-pc) is optional; no cloud provider or login is needed for the local workflow.

The public setup shortcut still opens the classic Tk panel. The [optional native Windows control panel](guides/windows.md#optional-native-control-panel) is available to build from source. It uses the same local services and does not replace the shortcut. It can show local workload activity and separate prompt-ingest and generation rates when the engine reports them.

## What runs where

| Work | Default route | Why |
| --- | --- | --- |
| Scope Git changes, refresh code map, verify exact references | CPU | Deterministic work against the selected snapshot. |
| Rank eligible review context automatically | Intel NPU when available | The BGE embedder ranks candidates. If the NPU path is unavailable, automatic jobs report a CPU lexical fallback. |
| Generate a local review or proposed edit | Intel Arc GPU | Bonsai is the large model. The control process loads it on demand and can unload it after inactivity. |
| CPU-only Bonsai | Explicit, experimental | Higher latency and a RAM guard. It is not the NPU route. |

Automatic ranking tries the configured Intel NPU when it has eligible candidates, even for a short shortlist. Install the [optional NPU components](guides/windows.md#enable-and-verify-intel-npu-ranking) to use that path. Explicit device and ranking choices stay explicit. The bridge uses comparable local timings to choose serial or overlapping preparation, not to train Bonsai or invent a universally fastest device. A successful review is not proof that its findings are true; check them against the source.

## Reference workstation

Built from a native Windows setup on an **Intel Core Ultra X9 388H**, **Arc B390 integrated GPU**, **Intel NPU** and **32 GB shared RAM**, using the High Performance profile and an 18 GB configurable shared graphics-memory limit. That is the reference configuration, not a universal minimum or an 18 GB dedicated-VRAM requirement. Bonsai PTQ1_0 used the pinned Arc/SYCL fork; an earlier on-device check offloaded 65/65 layers. WSL2, other accelerators and general cross-device Bonsai reasoning are not supported by this release recipe.

On the reference setup the same BGE export built a warm 128-snippet index in **4.29 s on CPU** versus **0.60 s on NPU**. The cold compile and first embedding went the other way: **0.43 s CPU** versus **3.52 s NPU**. GPU generation was off for these samples. See [what was measured and how to repeat it](guides/testing.md). These are single-machine observations, not product claims.

## More

- [Workflow map](docs/workflow.html) and [GPU generation route](docs/components/gpu.html).
- [Project source map](docs/code-graph.html) and [how to regenerate it](guides/code-graph.md).
- [Knowledge graph for read-only review](guides/knowledge-graph.md): enabled by default when a project supplies verified decision links. Use `--knowledge off` for the ordinary, wider search.

- [Windows setup and bringing your own repository](guides/windows.md)
- [Prerequisite checklist and official sources](guides/prerequisites.md)
- [Review larger snapshots in saved batches](guides/batch-review.md)
- [Verification, hardware comparisons and interpretation](guides/testing.md)
- [Troubleshooting and the fixes that worked](guides/troubleshooting.md)
- [Upstream dependencies, attribution and licensing](THIRD_PARTY.md)
- [Security boundaries and public reporting](SECURITY.md)
- [Pre-publish privacy audit](guides/release-audit.md)
- [Check models with any AI chat or API](guides/model-checks.md)
- [Project site source](docs/) and [hosting notes](guides/site-maintenance.md).

The MIT license here covers this project's original setup and bridge code. It does not relicense the independently downloaded tools, drivers or weights.

## Warm-model benchmarks

- [Published results and interactive charts](https://00mpy.github.io/silicon-handoff/benchmarks.html)
- [Test methodology and reproduction commands](guides/warm-benchmarks.md)
- [Direct vs bridge: 72-trial report](https://00mpy.github.io/silicon-handoff/benchmark-direct-bridge.html) and [reproduction guide](guides/benchmark-bridge-variation.md)
- [Dated results table](guides/warm-benchmark-results.md)
- [Benchmark scripts and verifier tests on the website](https://00mpy.github.io/silicon-handoff/benchmark-scripts.html)
