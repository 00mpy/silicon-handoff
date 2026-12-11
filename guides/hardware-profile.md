# Windows hardware preflight

Run this first on the PC that will host the models, not in WSL or a remote VM. It needs no Python, Git installation, SDK, download, account, administrator rights, or model to run once you have the checkout. Use 64-bit Windows PowerShell or PowerShell 7:

~~~powershell
.\scripts\Get-HardwareProfile.ps1
.\scripts\Get-HardwareProfile.ps1 -Json
.\scripts\Get-HardwareProfile.ps1 -TargetPath 'D:\SiliconHandoff\runtime' -Json
~~~

The JSON is optional and goes to stdout. The script does not save it, transmit it, start an inference process, or change the machine. It omits account and host names, serial numbers, device instance IDs and filesystem paths. Review the output before sharing: platform model, BIOS release and hardware are still identifying in combination. With the full checkout and PowerShell 7.2+, the same scan is the first stage of setup:

~~~powershell
.\scripts\Install.ps1 -ProfileOnly
.\scripts\Install.ps1 -PlanOnly -Components full
~~~

The first command exits before checking or running installers. The second prints the real component and dependency plan against this checkout's pins, including components setup can reuse. The installer and GUI use the same preflight. Normal setup still asks which components to install and for consent before applicable host changes. Do not run an actual install into an active benchmark or Apex runtime.

## Recommendations, not runtime changes

The standalone report includes example models and roles for the CPU, each GPU, and eligible NPUs. These come from a bundled catalog by default. To confirm the listed files and sizes against upstream, add `-CheckModelSources`; it makes bounded, read-only requests for public metadata and never sends your hardware profile. A matching listing is not a download, a benchmark, or proof that a model fits. Treat memory results as estimates and start with the suggested small context. The installer preflight and the standalone report share the hardware probe; model recommendations are only shown by the standalone report.

A laptop or desktop with several accelerators may show a possible split for each device. The installed bridge does not assign those model pairs, provide dedicated NVIDIA or AMD inference, or run two large workers in parallel. CPU work for mapping and verified Intel NPU retrieval can overlap supported Intel GPU generation without loading another large model. Keep benchmark and managed-model GPU loads separate; the Windows reservation coordinates cooperating runners, not unrelated third-party applications. An optional online second opinion still needs explicit provider selection and permission for the material shared.

## What the scan can tell you

- Windows build and architecture, CPU model, core/thread count, Windows-reported CPU instruction support, board and BIOS, installed and currently available system RAM, DIMM/SMBIOS speed records, and free space on the prospective setup drive. Soldered memory can appear as several SMBIOS records even though it has no replaceable slots.
- Each Windows-visible hardware graphics adapter, including integrated Intel Arc alongside a dedicated Intel, NVIDIA or AMD card. It reports adapter model, PCI vendor/device/subsystem when exposed, driver and device status, and classifies integrated versus dedicated using D3D12's unified-memory flag instead of confusing small amounts of reserved shared memory with a graphics card. When the driver cannot confirm the architecture, it says unknown.
- Dedicated video and system allocations, shared system-memory limit and process-local DXGI budgets are **different figures**. The Windows adapter counter, when unambiguous, adds measured shared/dedicated usage and an estimated free dedicated-VRAM figure on discrete cards. Do not add these figures or treat any of them as guaranteed model capacity. The current PowerShell process budget is not the engine's budget. On integrated graphics, shared memory competes with Windows, other processes and the CPU. The firmware/Intel app limit is a separate policy, not read by this script. If the native probe fails, memory figures are explicitly unknown; CIM's 32-bit AdapterRAM is not used for high-VRAM cards.
- Windows-visible NPU, driver version and device status. Intel NPU installed and working in Device Manager makes it eligible for the OpenVINO setup; only the separate runtime inference test proves it can rank on NPU. A disabled or missing device is not a failed model test.

## What setup installs and what still needs you

| Selected route | What setup can do |
| --- | --- |
| Core local stack | Detect and reuse Git, CPython, the VC++ runtime and compatible pinned artifacts; offer missing host packages in supported interactive online mode. |
| Intel GPU / SYCL | Verify the oneAPI/oneDNN runtime. If building from source, provision pinned standalone CMake/Ninja and check or offer the required Intel and Microsoft C++ toolchain and Windows SDK. A matching reusable engine does not need a CMake rebuild. |
| Intel NPU | Install the pinned OpenVINO dependencies in the private environment and the embedding artifacts. The full install automatically selects a present, Windows-ready Intel NPU; no firmware or driver settings are flipped. Validate it separately using the NPU test in the [Windows setup guide](windows.md#enable-and-verify-intel-npu-ranking). |
| Optional Roslyn graph | Check the selected .NET SDK; the lightweight graph works without it. |
| NVIDIA / AMD GPU and non-Intel NPU | Inventory and print the candidate backend and prerequisites. The current bridge installs **only the verified Intel path**; it does not set up CUDA, HIP, Vulkan or a non-Intel NPU, nor schedule simultaneous inference across GPUs. NVIDIA CUDA needs a compatible driver and a matching engine; add the CUDA Toolkit and supported Windows compiler only if building that engine. For AMD, check the exact GPU and OS against the HIP SDK support list before opting into a HIP build; a separately tested Vulkan engine is another possibility. |

Manual only when applicable:

1. Approve host package changes and UAC/vendor installer prompts; restart only when requested.
2. If a real device is missing, check eGPU cable, enclosure power and Thunderbolt/USB4 device approval, or check the OEM UEFI/hybrid graphics setting for an integrated GPU or NPU expected to be present. Re-profile after reconnecting or rebooting.
3. If an adapter shows a driver problem, use the supported OEM/Windows Update/vendor driver, reboot if requested, and re-profile. Do not automatically replace a known-good OEM driver with a generic one.
4. If a model will not fit on integrated Arc, review the OEM/Intel shared-memory control **if one exists**. Do not use the reference laptop's 18 GiB setting as a desktop instruction. Allow RAM for Windows and the model's KV cache. Select a smaller quantisation or context before taking all available system memory.

Sources: [Microsoft DXGI memory budgets](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/nf-dxgi1_4-idxgiadapter3-queryvideomemoryinfo), [D3D12 unified memory](https://learn.microsoft.com/en-us/windows/win32/api/d3d12/ns-d3d12-d3d12_feature_data_architecture1), [llama.cpp backends](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md), [OpenVINO NPU requirements](https://docs.openvino.ai/2026/openvino-workflow/running-inference/inference-devices-and-modes/npu-device.html), [CUDA Windows guide](https://docs.nvidia.com/cuda/cuda-installation-guide-microsoft-windows/), [AMD Windows HIP requirements](https://rocm.docs.amd.com/projects/install-on-windows/en/latest/reference/system-requirements.html).
