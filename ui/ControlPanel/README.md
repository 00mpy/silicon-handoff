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
Changing theme does not use the adapter. Only an explicit Open action
can launch the native OpenCode terminal. The default installer shortcut remains
Tk for the public installer.

## Connect to a public Silicon Handoff runtime

Run the built executable with `--runtime-root <absolute installed folder>` to connect to a Silicon Handoff runtime installed or updated from the matching checkout. It must have the installer marker and the bundled native control helper. From the checkout root, for the default installation:

~~~powershell
$runtime = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime'
& .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.exe --runtime-root $runtime
~~~

The panel starts with a status check; choose **Start services** when needed. The standalone **Open OpenCode** button opens the interactive terminal on request. The idle settings and service actions report status in their own cards without resizing them. The public installer does not build the WPF app, install its Desktop Runtime, or replace the classic Start shortcut. See the [Windows guide](../../guides/windows.md#optional-native-control-panel).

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
