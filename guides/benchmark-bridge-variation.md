# Reproduce the direct-vs-bridge benchmark

Use the full Silicon Handoff repository on Windows. The [report](https://00mpy.github.io/silicon-handoff/benchmark-direct-bridge.html), [aggregate JSON](../docs/assets/direct-bridge-comparison.json) and [72-trial CSV](../docs/assets/direct-bridge-trials.csv.txt) are a dated snapshot, not reference performance for other machines.

## What is compared

Each placement runs two synthetic fixtures (committed and working-tree), three repeats and six routes. A direct replay uses the byte-identical baseline bridge prompt, prepared before the timer. A separate direct preview gathers fixed-order file excerpts and the working diff where applicable. The four bridge arms cross CPU text or NPU semantic ranking with the knowledge graph off or on. The NPU ranks inputs; it never generates the answer. A scored answer must cite both the expected code and test and describe the expected behaviour. Timing and answer accuracy are reported separately.

The published run used one warmed Bonsai 2.5 27B PTQ1_0 on Intel Arc B390 with SYCL engine `b6-0e69697`, Windows Balanced, 4,096 context, eight threads, fresh prompt state, reasoning and MTP off, 256 output tokens max, seed 42 and temperature zero. Arc was verified at 65/65 GPU layers; mixed was 32/65 on Arc with CPU sharing generation. Prebuilding the identical input and warming are outside the timer. This does not include the OpenCode UI or broker transport. The input contract and source fixture code are in the public runner and its repository dependencies; recorded prompt/answer text is not published.

## Plan, rehearse, and run

From the repository root, using the Python interpreter from a verified Silicon Handoff benchmark setup:

~~~powershell
python -B scripts/benchmark_warm_bridge_variation.py
python -B scripts/benchmark_warm_bridge_variation.py --dry-run --repeats 1
~~~

The plan does not load a model. The dry run makes 12 synthetic route checks with stub completions. It verifies no hardware or timing. For physical tests, close other model and benchmark jobs, use a supported Windows SYCL llama-server, the matching Bonsai PTQ1_0 model, its oneAPI runtime, and a working OpenVINO/BGE NPU ranker. The entire matrix needs the NPU; do not repurpose it as a CPU-only benchmark. Use an empty local checkpoint directory outside the checkout and OneDrive. Set the variables below to your actual installation locations:

~~~powershell
$bench = 'D:/local-benchmark-output/direct-bridge'
$engine = 'D:/example-ai/engine/bin/llama-server.exe'
$models = 'D:/example-ai/models'
$oneapi = 'D:/example-ai/oneapi/bin'
$npu = 'D:/example-ai/npu-model'
$common = @('--engine',$engine,'--models-root',$models,'--oneapi-bin',$oneapi,'--npu-model-dir',$npu)

# Repeat until all 36 Arc trials are recorded, then run the mixed command.
python -B scripts/benchmark_warm_bridge_variation.py @common --run --device arc --batch-size 10 --output "$bench/arc-bridge-comparison.jsonl"
python -B scripts/benchmark_warm_bridge_variation.py @common --run --device mixed --batch-size 10 --output "$bench/mixed-bridge-comparison.jsonl"
~~~

Each invocation resumes from the matching checkpoint and runs at most ten new trials. Do not run placements concurrently. To pause before the next trial, create the matching `arc-bridge-comparison.pause` or `mixed-bridge-comparison.pause` beside its checkpoint. Remove that marker to resume. Different builds, files or settings can invalidate resume fingerprints; use a new checkpoint directory rather than mixing receipts. The publishing exporter verifies the original profile, including `b6-0e69697`; a different engine build needs a separate validated report, not the original dataset's label.

## Export and compare

With all 72 measured trials recorded, export into fresh filenames:

~~~powershell
python -B scripts/export_direct_bridge_results.py --checkpoint-root $bench --output "$bench/aggregates.json" --trials-csv "$bench/trials.csv"
~~~

The CSV includes only fixture and route labels, repetition, timing and token measurements, device/graph checks and answer-check flags. Empty cells mean not applicable or not reported, not zero. Time columns are milliseconds; throughput columns are tokens per second. Compare the same placement, case and repeat. Paired overhead is bridge baseline total minus direct-identical total for each matched repeat. The aggregate reports the median of those paired differences, not the difference between the two displayed medians. Keep local checkpoint, logs, machine paths, prompts and model answers private.
