# Reproduce the corrected direct-vs-bridge benchmark

This is the corrected warm rerun of the 72-trial direct-versus-bridge comparison. Use the exact [benchmark source checkout](https://github.com/00mpy/silicon-handoff/tree/benchmark-direct-bridge-2026-12-11) for the runner and bridge; it does not update an installed runtime. The [comparison report](https://00mpy.github.io/silicon-handoff/benchmark-direct-bridge.html), [pass-only aggregate JSON](../docs/assets/direct-bridge-comparison.json) and [all 72 trial outcomes (CSV)](../docs/assets/direct-bridge-trials.csv.txt) are one dated snapshot.

## What changed

The original shortlist could omit implementation when a relevant test was selected. The corrected review bridge follows bounded static links from selected Python tests to implementation in the frozen snapshot and shows original file line numbers. It keeps the same context budget and does not let the model issue commands. We retained model answers only for these owned synthetic fixtures, then checked their meaning and citations, accepting correct plain-English explanations rather than requiring exact phrases.

The same two fixtures (committed snapshot and working-tree change), six routes and three repeats were run on each of two placements. Direct identical replay reuses the exact CPU-ranked bridge prompt; its preparation is outside the direct timer. The other direct route makes a simple file preview. The four bridge routes cross CPU text ranking or verified NPU ranking with knowledge graph off or on. The NPU ranks evidence; it never generates the answer. A pass needs a correct implementation citation, test citation and behaviour explanation, with both relevant excerpts in the input.

The measurements use Windows Balanced, one warm Bonsai 2.5 27B PTQ1_0 and SYCL b6-0e69697, 4,096 context, eight threads, fresh prompt state, reasoning and MTP off, a 256-token output limit, temperature zero and seed 42. Arc placement is 65/65 layers; CPU/Arc is 32/65 layers on Arc. Warm-up is outside the timer. These synthetic timings do not include OpenCode transport or establish model reliability on complete real projects.

## Run

From the tagged benchmark checkout use the supported Windows SYCL engine and its oneAPI libraries, matching model file and verified OpenVINO/BGE NPU runtime. Run the plan and the stub rehearsal first:

~~~powershell
python -B scripts/benchmark_warm_bridge_variation.py
python -B scripts/benchmark_warm_bridge_variation.py --dry-run --repeats 1
~~~

Set an empty local checkpoint directory outside the repo and OneDrive, and set the paths to your verified install. Do not start two placement batches at once.

~~~powershell
$bench = 'D:/example-benchmark-output'
$engine = 'D:/example-ai/engine/bin/llama-server.exe'
$models = 'D:/example-ai/models'
$oneapi = 'D:/example-ai/oneapi/bin'
$npu = 'D:/example-ai/npu-model'
$common = @('--engine',$engine,'--models-root',$models,'--oneapi-bin',$oneapi,'--npu-model-dir',$npu)

python -B scripts/benchmark_warm_bridge_variation.py @common --run --device arc --batch-size 10 --output "$bench/arc-bridge-comparison.jsonl"
python -B scripts/benchmark_warm_bridge_variation.py @common --run --device mixed --batch-size 10 --output "$bench/mixed-bridge-comparison.jsonl"
~~~

Repeat the Arc command until its 36 checkpoints are saved, then repeat the mixed command. Use the same settings to resume. An adjacent `arc-bridge-comparison.pause` or `mixed-bridge-comparison.pause` pauses between trials. Remove the marker to resume. Do not overwrite the historical checkpoint; different input code and weights intentionally produce new fingerprints.

## Review, export and compare

Use [the corrected exporter in the project](https://github.com/00mpy/silicon-handoff/blob/main/scripts/export_passed_bridge_results.py) from the current project checkout. `--inspect` privately groups identical answers by digest. Check each distinct answer against the fixture, then make a local JSON object mapping the displayed digests to three booleans in this order: correct source citation, correct test citation, correct behaviour. The exporter separately validates the response contract, excerpt presence, input match, device, warm state and complete matrix.

~~~powershell
python -B scripts/export_passed_bridge_results.py --checkpoint-root $bench --inspect
python -B scripts/export_passed_bridge_results.py --checkpoint-root $bench --grades "$bench/reviewed-grades.json" --output "$bench/aggregate.json" --trials-csv "$bench/trials.csv"
~~~

Do not publish the inspection output, verdict source material, raw responses or local checkpoint. Only passing answers contribute timing, ingest and decode rates. Paired comparisons require both answers to pass for the same placement, task and repeat. The difference is the route elapsed time minus its named control, so a negative result means the route shown was faster. The chart separates direct file preview, identical replay, and graph-on versus graph-off with the same ranker. Empty timings are not zeroes. These paired medians and ranges show this run only.
