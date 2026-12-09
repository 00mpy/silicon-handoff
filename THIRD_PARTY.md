# Third-party projects and tools

The repo is setup and integration code. It contains no installers, model files, inference binaries, vendor logos or account credentials. Additional license/notice files accompany packages from their original publishers. Names identify compatibility only; no endorsement is implied.

| Project or tool | Role | Upstream |
| --- | --- | --- |
| OpenCode CLI v2.4.6 | Headless coding/review harness and local interactive terminal | [Release and source](https://github.com/anomalyco/opencode/releases/tag/v2.4.6), MIT |
| Arc Engine Bonsai / llama.cpp / ggml / SYCL | Pinned native Windows inference engine and server | [Fork](https://github.com/Jumbo-Juice/Arc-Engine-Bonsai/tree/0e6969793a019b3f70bf10ae59d2a8d534b1d711), [llama.cpp](https://github.com/ggml-org/llama.cpp), MIT; upstream dependencies have their own notices |
| Prism ML Ternary Bonsai 2.5 27B PTQ1_0 | Generative code review and raw inference | [Model card and files](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF), Apache-2.0 with upstream notices |
| Intel oneAPI DPC++/C++ and GPU runtime, Intel graphics/NPU drivers | Build environment and hardware support | [Intel oneAPI Windows](https://www.intel.com/content/www/us/en/docs/dpcpp-cpp-compiler/get-started-guide/2026-2/get-started-on-windows.html), [Intel NPU drivers](https://www.intel.com/content/www/us/en/download/794734/intel-npu-driver-windows.html); component/vendor terms |
| OpenVINO, BAAI BGE, Tokenizers, NumPy | Optional INT8 embeddings and cosine retrieval | [OpenVINO](https://github.com/openvinotoolkit/openvino) Apache-2.0; [BGE export](https://huggingface.co/OpenVINO/bge-base-en-v1.5-int8-ov) MIT; [Tokenizers](https://github.com/huggingface/tokenizers) Apache-2.0; [NumPy](https://github.com/numpy/numpy) BSD-3-Clause |
| Microsoft VS C++/Windows SDK, CMake and Ninja | Windows build toolchain | [Microsoft](https://learn.microsoft.com/en-us/cpp/build/vscpp-step-0-installation) vendor terms; [CMake](https://github.com/Kitware/CMake) BSD-3-Clause; [Ninja](https://github.com/ninja-build/ninja) Apache-2.0 |
| CPython / Tk | Bridge, tests and the classic desktop control panel | [Python licensing](https://docs.python.org/3/license.html), PSF and bundled component terms |
| Git for Windows | Worktree scope and clean review snapshots | [Git for Windows](https://gitforwindows.org/); Git GPL-2.0 and component terms |
| .NET SDK / Roslyn; Universal Ctags | Optional native C# syntax mapping and fallback tags | [Roslyn](https://github.com/dotnet/roslyn) MIT; [.NET](https://github.com/dotnet/sdk) MIT; [Universal Ctags](https://github.com/universal-ctags/ctags) GPL-2.0 |
| .NET Windows Desktop / WPF | Optional source-built Fluent control panel | [WPF source and license](https://github.com/dotnet/wpf/blob/main/LICENSE.TXT), MIT; [Microsoft .NET Desktop binaries](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) are installed separately under their distribution terms. |
| Codex | Optional same-machine STDIO caller; no runtime dependency | [Codex MCP](https://developers.openai.com/codex/mcp) |
| GitHub Pages | Optional static project website, not the runtime | [Branch publishing](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) |

Download versions and hashes are in [dependencies.json](dependencies.json). Compiler, library and driver compatibility are separate from a content hash; the hardware smoke tests remain necessary.
