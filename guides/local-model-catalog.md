# Offline model catalogue

Use this optional command to identify the local model files that match Silicon Handoff's known benchmark profiles and preview a model and reasoning choice. It reads only files with known names from the selected directory and prints JSON. It never downloads, starts or loads a model, contacts a service, modifies OpenCode, or changes the public installer's pinned Bonsai route. Unprofiled files are not listed or opened.

Run from the repository checkout using the same Windows Python 3.12 or newer interpreter used for your setup:

~~~powershell
$models = Read-Host 'Full path to the trusted local model directory'
python .\scripts\local_model_catalog.py --root "$models"
~~~

The pinned Bonsai 2.5 27B PTQ1_0 checksum comes from this project's installer pins and cannot be overridden. Optional files need an explicit expected SHA-256 from a source that you trust for that exact vendor artifact. Recording a digest you computed from an untrusted download does not establish trust in it. Each approved file is read once to calculate the whole-file checksum, so avoid running this check during a timed benchmark.

~~~powershell
$expected = Read-Host 'Expected SHA-256 for the exact Bonsai 2.5 Q2_0 file'
python .\scripts\local_model_catalog.py --root "$models" --sha256 "bonsai-q2=$expected" --model bonsai-q2 --workload review --effort medium
~~~

- `verified` means the expected size, GGUF header and SHA-256 matched. It does **not** mean the engine can run the model, a hardware route is supported, or available memory is sufficient. The MTP field describes the listed file, not a runtime behavior.
- Other entries are labelled `missing`, `wrong-size`, `checksum-required`, `checksum-mismatch`, or with a read/verification reason. The command exits with code 2 if it cannot propose the requested route or any explicit pin fails validation.
- `--model auto` keeps the verified public baseline for review and fix previews. For generation or interactive previews, it may prefer an eligible, checksum-verified `--warm-model` hint supplied by the caller. It does not query any running service. `--device cpu` excludes alternatives to the baseline; the optional variants are GPU candidates only.
- An explicit alias or reasoning effort is not silently substituted. The proposed effort and token budget are advice for a later, compatible runtime, not evidence about a model's actual reasoning behavior. A verified file is never handed to a service by this command.

The catalogue is a first step toward multiple models in the public runtime. Live switching and model negotiation are **not enabled** by this command. Before enabling them, revalidate admitted files as close to launch as possible, retain the existing authenticated loopback and single-engine protections, and independently test model swaps, failure recovery and driver/backend compatibility while no benchmark is running. Keep the [hardware profiler](hardware-profile.md), [benchmark method](warm-benchmarks.md), and [synthetic answer checks](model-checks.md) separate from file verification.
