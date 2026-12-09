# Native Windows control panel preview

Build with a .NET SDK that can target the .NET 10 Windows Desktop runtime.
From the repository root on Windows:

```powershell
dotnet build .\ui\ControlPanel\ControlPanel.csproj -c Release
& .\ui\ControlPanel\bin\Release\net10.0-windows\SiliconHandoff.Control.exe --preview-dark
```

This opens the WPF panel with simulated services and settings and no model.
Use `--preview` to begin in System mode or `--preview-light` to begin in Light.
The preview does not read or write production settings or contact the broker.
Use the normal installed Tk shortcut for actual work while the preview is under review.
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
Tk. The WPF branch is not a request to replace shortcuts or restart services.
