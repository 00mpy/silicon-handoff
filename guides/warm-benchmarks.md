# Warm Windows benchmark method

The [published benchmark page](https://00mpy.github.io/silicon-handoff/benchmarks.html) and [GitHub snapshot](warm-benchmark-results.md) show the current release. The benchmark page separates Silicon Handoff measurements from the independent [Grigio openset-llm report](https://grigio.org/openset-llm-bonsai-2-27b-benchmark-on-intel-arc-b390/). Do not combine them into a ranking. Grigio used Linux, an Intel Core Ultra X7 358H and Arc B390; its Bonsai 2 PTQ1_0 measurements are CPU runs with an optional grafted MTP head. The Qwen Q4_K_M results labelled Vulkan are a different model file, backend and offload path. Our reference laptop is an X9 388H with Arc B390 on Windows and the pinned SYCL engine. Our files are Bonsai 2.5 with the official MTP releases and Qwen3.8 UD-IQ2 quantizations. The shared GPU name does not control the other differences.

## What the two suites measure

| Suite | Workloads | Measurement |
| --- | --- | --- |
| Reference prompts | Six published short QA, code and maths prompts; case IDs `short-1`, `short-2`, `short-3`, `code-1`, `code-2` and `math-1` | Prompt and decode tokens/s, time to first token, wall time and MTP acceptance where verified |
| Review fixture | A local synthetic Git repository with a planted logic error, measured on committed source, uncommitted changes and stale decision links | End-to-end time, retrieval and model phases, observed hardware and graph use, and scoring against source/test citations and the expected behaviour |

The runner verifies the model and engine state, warms the loaded model before timing, and clears prompt state for counted requests. It enables MTP only on its selected file/setting and verifies actual draft counters. The NPU is used for review retrieval, not model generation. Timing evidence and answer scoring are separate. The snapshot scores the capital-city, arithmetic and list-of-planets cases. It records timing only for the other three reference cases.

## Model lineup and routes

| Family | Files to compare |
| --- | --- |
| Ternary Bonsai 2.5 27B PTQ1_0 | Plain and official MTP |
| Ternary Bonsai 2.5 27B Q2_0 | Plain and official MTP |
| Qwen3.8 27B UD-IQ2 | S, XS and XXS |

Run each official MTP file with speculation on and off where supported. This gives nine model/file/speculation arms from seven files; speculation off on an MTP file is not a claim that it is binary-identical to the plain file. Use Arc GPU-only generation and an explicit CPU/Arc split. There is no CPU-only stage. Define an exact split, verify actual layer placement and record it; do not infer a valid split from a successful CLI exit or model availability. Mark an unavailable backend, incompatible format or not-verifiable placement as unsupported for that route. Do not silently retry on another device and count it as the requested arm.

The fixed raw matrix targets 4,096 context tokens, eight threads, six short cases and three repeats per configuration/case, up to **324 requests** if all 18 generation configurations are supported. Match the reference’s published six-case JSONL input, greedy sampling and 128-token cap. Load exact prompt text locally from the published input and confirm each case against its expected digest; only identifiers and aggregate measurements belong in the public report. Never substitute a paraphrase in a measured reference run.

## Run the Windows benchmark menu

The menu asks which model to use, whether to preview or run, batch size (default ten), generation devices, test suites, and applicable NPU, knowledge graph and MTP options. **Plan** is the default and never loads a model. **Run** uses the terminal you launched it from, displays each durable checkpoint, and stops after the selected number of unfinished trials.

~~~powershell
.\scripts\Start-WarmBenchmarks.ps1
~~~

Choose **8. All models** to share one batch limit across the seven files. For example, a batch of ten saves at most ten new records in total. The scheduler starts with the least-complete eligible models at the earliest unfinished hardware stage, groups each model's work to reduce reloads, and advances to the next hardware stage only after the earlier one is covered by the selected batch or already complete. It runs one model at a time and reuses each model's existing checkpoint for the same settings. Missing or incompatible files are listed and skipped. Use **Plan** first (or pass `-Model all -Stage Plan`) to see the next slots without loading any models. Use the printed whole-batch pause marker to stop after the current trial.

The seven direct entry points are under [scripts/bench-models](../scripts/bench-models). Each runs just its own model through the same measurement engine. For example, this previews the Bonsai MTP file with both MTP settings, and then shows how to run a separate Arc-only reference batch:

~~~powershell
.\scripts\bench-models\Run-bonsai-ptq1-mtp.ps1 -ModelsRoot $models
.\scripts\bench-models\Run-bonsai-ptq1.ps1 -Stage Run -BatchSize 10 -Devices arc -Suites reference -ModelsRoot $models -Engine $engine -ReferencePrompts $cases
~~~

Set `$models` to the folder containing the model files, `$engine` to the compatible Windows SYCL `llama-server.exe` and `$cases` to the verified JSONL input described below. Use PowerShell 7.2+ and CPython x64. Review runs with NPU selected also need a compatible Intel NPU driver, the optional OpenVINO embedding runtime and its BGE model directory. A raw reference run does not require OpenVINO. For repeated setups define the `SILICON_HANDOFF_BENCH_` environment variables for any of `PYTHON`, `MODELS_ROOT`, `ENGINE`, `ONEAPI_BIN`, `REFERENCE_PROMPTS`, `NPU_MODEL_DIR`, or `CHECKPOINT_ROOT`. Use a local, non-synced directory for checkpoints. The default stores them in the local application-data folder. Plan output prints the exact checkpoint and adjacent pause marker paths.

Rerun the same model and measurement options to resume. You can change the batch size without changing the checkpoint. Create the printed `.pause` file to let the current trial finish and stop before another starts; remove it before resuming. A failed or unsupported attempt is recorded as such, not retried silently. Engine, file or fixture changes can invalidate a checkpoint; use a new path for genuinely different inputs. The older CPU-first combined checkpoint and report are historical. Do not point the revised runner at that checkpoint. Use separate checkpoint files and the GPU-first plan for the new comparison.

## Reproduce a local subset

Run from the project checkout. Start with the plan, which does not load weights or start the model:

~~~powershell
$models = Read-Host 'Folder containing the downloaded GGUFs'
python .\scripts\run_warm_benchmarks.py --stage plan --models-root $models --suites reference
~~~

Get the exact public cases once before timing. Use `--fetch` to write a new, private local JSONL file, or `--verify` to check a file already saved locally without networking:

~~~powershell
$cases = Read-Host 'Path for the local reference JSONL'
python .\scripts\benchmark_reference.py --fetch $cases
python .\scripts\benchmark_reference.py --verify $cases
~~~

For a bounded test, close other inference workloads normally and point the runner at the trusted Windows `llama-server.exe` and a private JSONL result path outside the checkout:

~~~powershell
$engine = Read-Host 'Full path to the installed compatible llama-server.exe'
$results = Read-Host 'Private local path for benchmark results JSONL'
python .\scripts\run_warm_benchmarks.py --stage run --models-root $models --engine $engine --reference-prompts $cases --suites reference --models bonsai-ptq1 --devices arc --max-new-configurations 1 --output $results
~~~

The example bounds the test to one model/backend configuration. Read the plan before widening the matrix. The raw MTP trial needs a server and model that actually support the draft path; tool help or a filename is not evidence that speculation ran. Keep results local until the allowlisted report aggregator and a privacy review have run.

## Raw model measurement

1. Verify the exact model file, quantization, engine revision, backend and device selection outside the timed request. Keep power mode, context size, thread settings, sampling controls, output cap, speculation setting and CPU/Arc split fixed within each comparison. Record the model and engine warm-up separately.
2. Warm the loaded model and engine with a disposable request. For counted requests use fresh KV/prefix state so the repeated prompt is not a cache hit. Do not unload the model to clear the cache; if the runtime cannot demonstrate model warm and fresh KV together, report that combination as unverified rather than labelling a cold or cached result “warm”.
3. Use each case and direction three times, alternate the order where practical, and avoid concurrent model jobs. Record actual emitted tokens, input token counts, and early stops. Keep longer context sweeps and alternate thread counts separate from the 4K/eight-thread fixed arm.
4. Where a checked answer score is available, keep it separate from timing and retain the number of scored answers. A timing record does not prove an answer is correct. A missing raw-answer score is not a failed answer.

Record time to first generated token (TTFT), prompt evaluation rate, output/decode rate and complete client wall time separately. Mark whether a runtime's first reported token includes reasoning rather than visible answer text. Evaluate quality separately. Medians and ranges use valid timing samples only; record their denominators, and do not convert missing timings to zero.

## Whole review handoff

Use the same approved, frozen, non-sensitive source snapshot, review task and quality checks. Run the hardware stages in order:

| Stage | Model generation | Review retrieval |
| --- | --- | --- |
| 1. CPU + Arc GPU + NPU | Verified CPU/Arc layer split | NPU ranking |
| 2. Arc GPU + NPU | All model layers offloaded to Arc | NPU ranking |
| 3. Arc GPU only | All model layers offloaded to Arc | Ordinary CPU-side search; no NPU ranking |

“GPU only” refers to model generation and no NPU use; Windows and the runner still need CPU time. Direct raw prompts have no ranking step. There is one mixed raw set and one Arc raw set; do not repeat Arc raw prompts just to label them NPU-on. The full default plan contains **324 raw trials + 486 review trials = 810**, before any extra context or thread sweeps. If a requested hardware route does not verify, it remains unsupported rather than silently falling back.

The NPU ranks source evidence; it does not generate the answer. “Graph on” means the bridge checks the project's decision links and can use verified source/test excerpts. Record whether references actually resolved and informed retrieval. Record requested and observed ranking device, generation device, graph state and any fallback separately. An NPU attempt that falls back to CPU or a graph request that finds no usable references is not evidence for the treatment that was requested. The two toggles do not apply to direct raw inference.

Measure from starting the handoff through receipt of the result, including snapshot and context work; keep model-only TTFT and token rates distinct. Review the response against concrete source and test locations, score correct and grounded findings, and count unsupported claims. If the ranking cache is deliberately warmed, use comparable cache states or record cold retrieval separately. Proof that ranking or the model ran does not prove review quality.

## Publish aggregate evidence only

Build a candidate aggregate outside the checkout, then inspect it before updating the website's empty or older snapshot:

~~~powershell
$candidate = Read-Host 'New private path for the candidate aggregate JSON'
$summary = Read-Host 'New private path for the readable Markdown summary'
python .\scripts\build_warm_benchmark_report.py --input $results --output $candidate --markdown $summary --html (Join-Path (Split-Path -Parent $candidate) "benchmark-comparison.html") --expected-repetitions 3
~~~

Open the generated benchmark-comparison.html in a browser to compare one test case at a time across models and settings. It runs offline and separates prompt processing from output generation, both in tokens/s. Select a row to see the actual route, sample counts and spread, end-to-end time, and any available quality or draft acceptance. The comparison does not pool different cases or configurations and does not update the website.

Repeat `--input` to include separate ledgers for the same comparison. Keep the historical CPU-first ledger out of a current GPU-first report. Supply one or more exported plans with `--plan` to show how many intended trials have no results yet. Each row groups repeats for one suite, model, case and configuration. The exporter keeps incompatible measurement cohorts separate, does not double-count copied results, and flags conflicting evidence. Optional minimum/maximum values and valid sample counts describe only validated measurements; missing or failed cases do not become zeroes.

- **Scheduled** means in scope but not yet measured. **Unsupported** means the requested path is unavailable or cannot be verified. A failure is not a measured speed or quality result. **Measured** means an audited aggregate with valid samples, not necessarily passing answers or complete coverage.
- The website reads a small, versioned JSON snapshot. Publish the same checked snapshot as JSON, the Markdown results table and the interactive HTML report. Keep them to public model/configuration labels, fixed reason codes, sample counts, and checked timing or quality aggregates. Preserve the paired scenario, requested and observed settings, and whether the run was comparable. Keep unsupported and unverified measurements separate, not zero-valued.
- Do not publish the full reference prompt set, model output, review packets, logs, local paths, repository data, local machine identifiers or credentials. Independently review the approved aggregate before replacing the [public snapshot](../docs/assets/benchmark-results.json). An empty local snapshot is a valid report state.

After a publication audit approves a new snapshot, update the public JSON, chart, and Markdown results together. Run `.\scripts\Build-BenchmarkWebsite.ps1` from the checkout to regenerate the on-site method, results table and source catalog. Check the displayed snapshot date and coverage on the overview against the exported JSON before publishing the site.

Cold startup, other model versions or quantizations, simultaneous large models, unverified devices, and private or different review inputs are outside the fixed comparison. No direct Windows-versus-Linux winner follows from the external reference.
