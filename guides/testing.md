# Test and benchmark

Keep three kinds of evidence separate: deterministic script/unit checks, on-device inference checks, and whether a model's answer is correct.

## Windows verification ladder

1. **Preflight.** Run `.\scripts\Install.ps1 -PlanOnly` to see the read-only component inventory/plan, or `-CheckOnly` to signal a failed preflight when a required input is missing or a component is blocked. Neither mode downloads files, prompts, starts services or proves that a clean Windows installation works.
2. **Clean install and unit tests.** On a fresh supported Windows environment, follow the [Windows setup](windows.md) with a new local runtime folder, then run `.\scripts\Test-Install.ps1 -Unit`. The synthetic fixture has a checked-in base and an intentionally different working copy. Tests check scope, patch restrictions and service behavior using a fake model. Record the exact build and any skipped optional tests.
3. **Live smoke test.** Stop **Silicon Handoff Control** services and any older local AI stack using their normal controls. Run `.\scripts\Test-Install.ps1 -Live` with no competing model workload. It starts its own broker and OpenCode, checks real inference and a synthetic code review, explicitly unloads the model, and shuts down the services it started. This tests explicit unload, not timed idle release.
4. **Panel and idle release, separately.** Open **Silicon Handoff Control** and start services. A status query should leave the model unloaded. Verify that listeners on ports 18382–18384 bind only to `127.0.0.1`; the model listener may not exist yet. Run one local request to load the managed model. After the request ends, note the idle threshold and confirm that no requests are active. Leave the same broker running, without using **Release model memory**, **Stop**, or **Restart**. After the threshold, confirm that the broker still responds with the same process ID, reports the model unloaded, and no longer has a model listener. If the broker disappeared, its PID changed, or the computer slept during the test, idle release is unverified.
5. **Optional NPU.** Run `.\scripts\Test-Install.ps1 -Npu` separately, with GPU inference off. Confirm OpenVINO reports the NPU as the execution device. Then try an eligible automatic review and inspect `rank_attempted`, `rank_device` and any `rank_fallback` in the receipt. Test fallback in a disposable setup without NPU support: an automatic job should fall back visibly to CPU lexical lookup, while an explicit NPU job should fail. CPU lexical lookup and semantic ranking use different algorithms; their timings alone cannot isolate a hardware effect.
6. **Review safety.** Check staged and working scope in a disposable repository, and confirm `git status --short` and `git diff --stat` are unchanged after a review. Treat any generated patch as a proposal; inspect and test it independently before applying it.

## Verify the hardware profile

Run the two fixture tests from a Windows checkout. They check GPU and NPU inventory data, memory limits and model recommendations. On the intended PC, add `-Live` to each to exercise the actual read-only profile. That still does not prove that the devices can run inference.

~~~powershell
.\tests\test_hardware_profile.ps1
.\tests\test_hardware_profile_models.ps1
~~~

## Verify the native control panel

Run the layout and in-window control checks from the repository root on Windows:

~~~powershell
dotnet build .\ui\ControlPanel\ControlPanel.csproj -c Release
dotnet .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.dll --verify-preview
~~~

The self-check uses simulated services; it does not start a broker, load Bonsai or change runtime settings. It checks theme switching, icon frames, button behavior, feedback in the correct card, and stable card and button bounds as messages appear and clear at normal and narrow widths. The normal window must fit without scrolling; a deliberately shortened window must still scroll.

Use `Test-Install.ps1 -Unit` for the installed Python helper tests. A passing preview is not live inference evidence. When testing the panel against a real, marked runtime, start with the stack idle. Check **Start services**, **Open OpenCode**, **Release model memory** (against a loaded model), **Restart**, **Stop**, and saving and reading back the idle settings. Verify that starting services alone does not load the model. Keep the classic shortcut until the equivalent actions work on the target runtime.

For the optional workload display, run the local telemetry tests in addition to
the WPF preview check:

~~~powershell
python -B -m unittest discover -s tests -p 'test_control_telemetry.py' -v
~~~

The tests check that incomplete timings do not produce a receipt, fragmented
timing responses can be read, and observations omit payloads and credentials.
They do not measure hardware throughput on your PC.

## Verify an installer upgrade

Use a disposable Silicon Handoff runtime for installer tests, not a working private setup. Record the target runtime and release pins before comparing results.

1. Run `-PlanOnly` against a new destination. Confirm it remains absent or unchanged and that no shortcut or service was changed. Repeat against an exact installed runtime; engine, model and verified matches should be marked `reuse`. Plan output is not proof of execution.
2. Preview with `-SkipNpu -SkipCSharpGraph -NoShortcut` and check that these components are skipped without being removed. Preview with `-Offline` before using local artifacts; an absent required input should be identified without downloading it.
3. Exercise confirmation on a disposable profile: decline a required replacement and confirm no install writes occurred. If you decline only an optional change, verify that component remains intact. Supply the original inputs for a matching interrupted engine repair; do not force reuse of missing core binaries or unrecognized provenance.
4. If a core change is blocked, verify that the previous runtime remains unchanged. Use a different `-RuntimeRoot`; confirm the plan does not adopt or replace an unrelated installation. Do not run both profiles' services at once.
5. After an approved test apply, run `.\scripts\Test-Install.ps1 -RuntimeRoot $runtime -VerifyArtifacts -Unit` against that test profile. Separately check `-Live` or `-Npu` as appropriate. Confirm a repeated apply reports matching components as reuse and does not rebuild the compatible engine.

## Verify the standalone native build tools

Use a disposable, regular local Windows checkout and a disposable runtime. Start with `-PlanOnly`: a source build should identify the standalone CMake and Ninja pins and the missing or selected host tools without downloading or starting anything. The same plan with a reused engine, or with a trusted matching engine supplied through `-EngineBinDirectory`, should not ask to provision native build tools.

For an approved source-build test, record the CMake and Ninja versions and the chosen MSVC, oneAPI and SDK. Check that setup uses the pinned tools and that the compiler/linker probe and configure complete in the same oneAPI environment. A successful configure does not verify the finished engine: confirm it linked, then run `.\scripts\Test-Install.ps1 -Live` separately. Use `-Offline -PlanOnly` to check that missing native archives are exposed without a download, and do not run an installer for missing Microsoft components during preview. See the [native build setup](windows.md#native-engine-build-prerequisites). An isolated reference probe configured, compiled, linked and ran a small C/C++/resource build using CMake 4.4.4, Ninja 1.13.2, Visual Studio 2026 MSVC 14.52, SDK 10.0.28000.0, oneAPI 2026.2, oneMKL and Intel GPU-enabled oneDNN. This checked the toolchain, not the complete engine build or model inference.

## Compare like for like

For embeddings, run the same pinned BGE OpenVINO export, tokenizer, batch size, sequence length and precision separately on CPU and NPU. If a GPU plugin supports the exact same export, add a separate GPU run. Check OpenVINO `EXECUTION_DEVICES`, not just availability, and mark unsupported cases rather than rerouting them. The included `Benchmark-Embedding.ps1` runs this comparison with a small known-answer corpus. Use direct runs to calibrate and automatic jobs afterwards to see what the bridge chooses.

Separate (1) cold compile + first inference, (2) warm index build, (3) cached query and (4) whole-job time. Give each configuration three or more repetitions, alternate device order, and evaluate a known answer before accepting a timing. Do not claim that a result about embeddings measures model reasoning. For a CPU/GPU/NPU reasoning comparison, first identify a model and runtime that actually run the **same** generative artifact and effort settings on all three. This setup does not supply one.

### Reference observations, not guarantees

OpenVINO 2026.4.1, BGE-base INT8, batch 1 / sequence 128, three repetitions per condition, no Bonsai GPU process during comparison. Rounded mean times from the original reference installation:

| Operation | CPU | NPU |
| --- | ---: | ---: |
| Cold compile + first embedding | 0.43 s | 3.52 s |
| Warm search, 8 snippets | 239 ms | 59 ms |
| Warm search, 32 snippets | 902 ms | 165 ms |
| Warm search, 128 snippets | 4.21 s | 0.58 s |
| Warm 128-snippet index build | 4.29 s | 0.60 s |
| Cached-index query | 32.32 ms | 6.52 ms |

Cold one-offs favoured CPU here. Warm/repeated embedding work favoured NPU. These are observations, not a routing threshold: automatic ranking still tries a configured NPU for eligible candidates. Code, power mode, memory pressure and driver versions matter. Measure an actual warmed handoff before claiming any whole-job gain. Routing records store timings locally, not source text. Benchmark outputs are separate from production routing so a synthetic microbenchmark does not silently alter decisions on real reviews.
