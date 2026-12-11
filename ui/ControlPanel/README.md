# Native Windows control panel

Build with a .NET SDK that can target the .NET 10 Windows Desktop runtime.
From the repository root on Windows:

```powershell
dotnet build .\ui\ControlPanel\ControlPanel.csproj -c Release
& .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.exe --preview-dark
```

This opens the WPF panel with simulated services and settings and no model.
Use `--preview` to begin in System mode or `--preview-light` to begin in Light.
The preview does not read or write production settings or contact the broker.
A self-check exercises the same native controls and simulated operations:

```powershell
dotnet .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.dll --verify-preview
```

WPF supplies the Windows Fluent button templates, accent, focus, caption and
theme resources. Action buttons are neutral at rest and use the live Windows
accent under the pointer. Pressed, disabled, and keyboard-focus states remain
under the Fluent template, and Windows contrast themes use their own colours.
The panel switches the application theme once, never recolours
each control individually. Contrast theme behavior remains under WPF and Windows
control. The `ThemeMode` API is still marked experimental, so it is limited
to one small handler.

The optional production adapter uses one windowless Python helper with fixed commands against
an explicitly named managed runtime that contains the corresponding
`native_control.py`. Existing Python broker ownership and lifecycle checks are
retained and kept warm in that helper; read-only polling never creates a control key.
Changing theme does not use the adapter. Opening the OpenCode console or its web address
requires an explicit click. The default public installer shortcut still opens
the classic Tk panel.

## Workload and memory display

The first status line reports observed workloads in this Windows session, independently of the OpenCode timer. Isolated benchmark llama.cpp servers are recognised by their known model alias and benchmark launch options. A listed benchmark server may be warming up or executing a trial; the panel does not query inference endpoints or guess based on memory. Other observed llama.cpp servers are reported as external, with activity unknown. Unknown AI applications are not tracked.

The **Live** line reports observed CPU time and Windows GPU-engine activity for llama.cpp processes in this session, and NPU ranking when OpenVINO has selected and verified the NPU device. CPU process activity may be host-side work, not evidence of CPU model offload. Lack of a counter sample is not proof a device was idle. The broker displays only throughput supplied by the local engine, not an estimate before ingest completes. The **Last** line is a separate, timestamped receipt. Benchmark launches outside the panel are observed passively: existing batches are unchanged, and their timing is shown after the engine logs a completed evaluation. Warm-ups may appear there too; the benchmark ledger remains the authoritative report. Unknown or uninstrumented engines may not expose live throughput. No CPU/GPU percentage is used to route or stop work.

The local broker and NPU ranker write only bounded status, a model alias, timings and timestamps to per-user local telemetry files; no prompt, response, repository name, model path or credentials are written. The benchmark reader opens only the identified engine log in the expected temporary directory, takes a bounded tail, and extracts two numeric counters. Nothing is transmitted.

The memory line shows available Windows system RAM, even with the managed broker stopped. The managed model line shows its alias when loaded and verified, and the idle countdown appears only while it is idle. Release, Start, Stop, and Restart still apply only to the managed services. Monitoring does not open model/key files or start, stop, or send prompts to benchmark engines.

## Connect to a public Silicon Handoff runtime

Run the built executable with `--runtime-root <absolute installed folder>` to connect to a Silicon Handoff runtime installed or updated from the matching checkout. It must have the installer marker and the bundled native control helper. From the checkout root, for the default installation:

~~~powershell
$runtime = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime'
& .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.exe --runtime-root $runtime
~~~

The panel starts with a status check; choose **Start services** when needed. On a fresh public install, use **Open OpenCode** for the interactive terminal. **Open Web Address** opens only the verified loopback address in your default browser when managed OpenCode is running. The browser session must already be authorised. The public setup does not configure browser authorisation, and the button does not sign in, pass credentials, or start or restart services. The idle settings and service actions report status in their own cards without resizing them. The public installer does not build the WPF app, install its Desktop Runtime, or replace the classic Start shortcut. See the [Windows guide](../../guides/windows.md#optional-native-control-panel).

## Existing Apex Windows installations

The separately packaged Apex prototype uses its existing broker and OpenCode
profile. It is not the public **Silicon Handoff** installation and must not
be pointed at that installation's profile or port. Build and test the panel
with the installed Windows SDK; no extra packages are required if the
.NET 10 Windows Desktop runtime is already present.

Place the versioned WPF build alongside the existing install. Put the
matching native control helper beside the existing Apex control script.
Do not replace the installed broker, Python runner, OpenCode profile or
model. Run the WPF executable with:

```text
--apex-root "<full path to existing local-AI installation>"
```

Add `--start-services` to the Start Menu shortcut to preserve the original
startup behavior: start the background services without loading a model.
Without that switch the panel first connects read-only. Dark/light
preferences are inherited on first run; the old panel's theme file is left
in place. Before replacing the shortcut, keep a copy and verify the live
controls when OpenCode and the review bridge are idle. Restoring the
original shortcut returns to Tk without reinstalling the stack.

The Apex helper keeps the legacy idle-settings request schema and checks
the broker identity before saving and in the response. The newer public
broker additionally enforces this identity inside the write. Stop, restart
and release refuse to interrupt an active model request or an active Apex
review-bridge job. An explicit OpenCode action is the only one that opens
a terminal; the broker and helper stay windowless.
