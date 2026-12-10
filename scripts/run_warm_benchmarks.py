"""Plan and run isolated, warmed Silicon Handoff benchmark configurations."""
from __future__ import annotations

import argparse
import contextlib
from dataclasses import dataclass, asdict
import hashlib
import itertools
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time

MODELS = {
    "bonsai-ptq1": ("Ternary-Bonsai-2.5-27B-PTQ1_0.gguf", 5_993_834_848, False),
    "bonsai-ptq1-mtp": ("Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf", 6_232_818_944, True),
    "bonsai-q2": ("Ternary-Bonsai-2.5-27B-Q2_0.gguf", 7_673_194_848, False),
    "bonsai-q2-mtp": ("Ternary-Bonsai-2.5-27B-Q2_0-mtp.gguf", 7_912_178_944, True),
    "qwen-iq2-s": ("Qwen3.8-27B-UD-IQ2_S.gguf", 8_422_719_488, False),
    "qwen-iq2-xs": ("Qwen3.8-27B-UD-IQ2_XS.gguf", 7_625_883_648, False),
    "qwen-iq2-xxs": ("Qwen3.8-27B-UD-IQ2_XXS.gguf", 7_206_043_648, False),
}
RAW_CASES = ("short-1", "short-2", "code-1", "code-2", "math-1", "short-3")
REVIEW_CASES = ("head", "working", "stale")
DEVICES = ("mixed", "arc")
HARDWARE_STAGES = (("mixed", True), ("arc", True), ("arc", False))
STAGE_LABELS = dict(zip(HARDWARE_STAGES, ("CPU + Arc + NPU", "Arc + NPU", "Arc only")))
BATCH_STAGE_KEYS = dict(zip(("mixed-npu", "arc-npu", "arc-only"), HARDWARE_STAGES))
FIXED_SEED = 42
TERMINAL_STATES = frozenset({"measured", "unsupported", "failed"})
# Inference endpoints only. An idle broker or OpenCode control web service is not a loaded model.
KNOWN_INFERENCE_LISTENERS = (18080, 18081, 18083, 18380, 18381, 18383)


@dataclass(frozen=True)
class Arm:
    model_id: str
    device: str
    gpu_layers: int | None
    context: int
    threads: int
    spec: str


@dataclass(frozen=True)
class Trial:
    arm: Arm
    suite: str
    case_id: str
    repetition: int
    npu: bool | None = None
    knowledge: bool | None = None

    @property
    def hardware_stage(self):
        # Mixed raw generation belongs to the mixed stage but has no NPU work.
        return (self.arm.device, self.arm.device == "mixed" or self.npu is True)

    def envelope(self):
        config = asdict(self.arm)
        del config["model_id"]
        config.update(npu=self.npu, knowledge=self.knowledge)
        value = dict(schema_version=1, suite=self.suite, model_id=self.arm.model_id,
                     case_id=self.case_id, repetition=self.repetition, config=config)
        value["run_id"] = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]
        return value


def build_matrix(models, devices, suites, cases, contexts, thread_counts, specs, mixed_layers, repeats,
                 npu_options=(False, True), knowledge_options=(False, True)):
    if any(device not in DEVICES for device in devices):
        raise ValueError("The active benchmark matrix only supports mixed or Arc generation.")
    for device, use_npu in HARDWARE_STAGES:
        if device not in devices:
            continue
        review = "review" in suites and use_npu in npu_options and bool(knowledge_options)
        # Raw inference cannot use NPU: measure each generation setup once,
        # never duplicate an Arc raw result in the Arc/NPU stage.
        raw = "reference" in suites and (device == "mixed" or not use_npu)
        if not (review or raw):
            continue
        for model_id, context, threads in itertools.product(models, contexts, thread_counts):
            has_mtp = MODELS[model_id][2]
            for spec in specs:
                if spec == "mtp" and not has_mtp:
                    continue
                arm = Arm(model_id, device, mixed_layers if device == "mixed" else None, context, threads, spec)
                for repetition in range(1, repeats + 1):
                    if review:
                        # Alternate graph off/on inside each hardware stage.
                        graphs = tuple(knowledge_options)
                        shift = (repetition - 1) % len(graphs)
                        for graph in graphs[shift:] + graphs[:shift]:
                            for case in REVIEW_CASES:
                                if case in cases:
                                    yield Trial(arm, "review", case, repetition, use_npu, graph)
                    if raw:
                        for case in RAW_CASES:
                            if case in cases:
                                yield Trial(arm, "reference", case, repetition)


def csv_choice(raw, choices):
    values = tuple(dict.fromkeys(part.strip().lower() for part in raw.split(",")))
    if not values or any(v not in choices for v in values):
        raise argparse.ArgumentTypeError(f"choose comma-separated values from {', '.join(choices)}")
    return values


def csv_ints(raw, lo, hi):
    try:
        values = tuple(dict.fromkeys(int(part.strip()) for part in raw.split(",")))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected comma-separated integers") from exc
    if not values or any(not lo <= val <= hi for val in values):
        raise argparse.ArgumentTypeError(f"integers must be between {lo} and {hi}")
    return values


def is_linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def choose_models(directory, ids):
    if not directory or not directory.is_dir() or is_linked(directory):
        raise SystemExit("Provide the local folder containing the seven GGUF files with --models-root.")
    paths, statuses = {}, {}
    for model_id in ids:
        filename, size, _ = MODELS[model_id]
        family = "Bonsai" if model_id.startswith("bonsai-") else "Qwen"
        if (directory / family).exists() and is_linked(directory / family):
            statuses[model_id] = "wrong_size_or_linked"
            continue
        candidates = [path for path in (directory / filename, directory / family / filename) if path.is_file()]
        if len(candidates) != 1:
            statuses[model_id] = "ambiguous" if candidates else "missing"
            continue
        file = candidates[0]
        if is_linked(file) or file.stat().st_size != size:
            statuses[model_id] = "wrong_size_or_linked"
            continue
        with file.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                statuses[model_id] = "wrong_format"
                continue
        paths[model_id] = file.resolve(strict=True)
        statuses[model_id] = "ready"
    return paths, statuses


def measure_file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependency_fingerprints(engine, chosen_bin=None):
    """Pin the shim, actual inference DLLs and selected Intel runtime together."""
    dlls = {p.name.lower(): measure_file_sha(p) for p in engine.parent.glob("*.dll")
            if p.is_file() and not is_linked(p)}
    if not all(name in dlls for name in ("llama-server-impl.dll", "llama.dll", "ggml-base.dll", "ggml-sycl.dll")):
        raise SystemExit("Supply the complete compatible Windows SYCL engine bin folder, not a copied launcher.")
    names = ("sycl9.dll", "dnnl.dll", "tbb12.dll", "libiomp5md.dll",
             "mkl_sycl_blas.6.dll", "ur_loader_shared.dll", "ur_adapter_level_zero_v2.dll")
    candidates = [chosen_bin] if chosen_bin else [engine.parent] + [
        Path(x) for x in os.environ.get("PATH", "").split(os.pathsep) if x and Path(x).is_absolute()]
    intel = next((p for p in candidates if p and (p / names[0]).is_file() and (p / names[4]).is_file()), None)
    if intel is None:
        raise SystemExit("Load the compatible Intel oneAPI environment first, or supply its bin folder with --oneapi-bin.")
    runtime = {name: measure_file_sha(intel / name) for name in names if (intel / name).is_file()}
    if not all(name in runtime for name in names[:5]):
        raise SystemExit("The selected oneAPI bin is missing a required SYCL/oneDNN runtime DLL.")
    return {"engine_binary": measure_file_sha(engine), "engine_dlls": dlls, "intel_dlls": runtime}, intel


def npu_fingerprints(directory):
    if not directory:
        return {}
    expected = ("openvino_model.xml", "openvino_model.bin", "tokenizer.json")
    artifacts = {n: measure_file_sha(directory / n) for n in expected if (directory / n).is_file()}
    versions = {}
    for distribution in ("openvino", "tokenizers", "numpy"):
        try:
            versions[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            versions[distribution] = "unavailable"
    return {"artifacts": artifacts, "versions": versions}


def guard_inference_ports():
    for port in KNOWN_INFERENCE_LISTENERS:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                raise SystemExit("Another inference endpoint is active. Close it normally; the benchmark will not stop it.")
        except OSError:
            continue


def guard_no_running_model():
    guard_inference_ports()
    if os.name != "nt":
        raise SystemExit("Active measurements require the supported Windows benchmark host.")
    windows = Path(os.environ.get("SystemRoot", ""))
    tasklist = windows / "System32" / "tasklist.exe"
    if not tasklist.is_file():
        raise SystemExit("Could not verify that no other model is running.")
    result = subprocess.run([str(tasklist), "/fo", "csv", "/nh"], capture_output=True, timeout=15,
                            encoding="utf-8", errors="replace", check=True)
    if re.search(r'^"llama-(server|completion|bench)[^"]*\.exe",', result.stdout, re.I | re.M):
        raise SystemExit("Another llama process is active. The benchmark does not stop it.")


def safe_output_path(path):
    root = Path(__file__).resolve().parents[1]
    path = path.resolve()
    if (
        path.is_relative_to(root) or path.drive.startswith("\\\\")
        or any(p.lower() == "onedrive" or p.lower().startswith("onedrive - ") for p in path.parts)
        or path.suffix.lower() != ".jsonl"
    ):
        raise SystemExit("Choose a local .jsonl results path outside the source checkout and OneDrive.")
    return path


@contextlib.contextmanager
def run_lock(directory):
    import msvcrt
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / ".active-warm-benchmark.lock"
    with lock.open("a+b") as stream:
        stream.seek(0)
        if not stream.read(1):
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise SystemExit("Another warm benchmark already owns the local hardware lock.") from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def load_completed(output, signature):
    if not output.exists():
        return set()
    done = set()
    with output.open("r", encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                value = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"Checkpoint row {number} is incomplete or invalid. No rows were changed.") from exc
            if not line.endswith("\n") or not isinstance(value, dict):
                raise SystemExit(f"Checkpoint row {number} is incomplete or invalid. No rows were changed.")
            if value.get("session_signature") != signature:
                raise SystemExit("The checkpoint belongs to different weights, engine or suite options. Choose another results file.")
            if value.get("state") in TERMINAL_STATES:
                run_id = value.get("run_id")
                if not isinstance(run_id, str) or not run_id or run_id in done:
                    raise SystemExit(f"Checkpoint row {number} repeats or lacks a trial ID. No rows were changed.")
                done.add(run_id)
    return done


def next_batch(trials, completed, limit):
    pending = (t for t in trials if t.envelope()["run_id"] not in completed)
    return list(pending if limit is None else itertools.islice(pending, limit))


def next_stage_batch(trials, completed, limit, requested_stage):
    """Keep a cross-model segment inside the next unfinished hardware stage."""
    pending = (t for t in trials if t.envelope()["run_id"] not in completed)
    first = next(pending, None)
    if first is None:
        return []
    expected = BATCH_STAGE_KEYS[requested_stage]
    if first.hardware_stage != expected:
        raise SystemExit("The checkpoint advanced or the wrong hardware stage was selected. Replan the all-model batch.")
    stage = itertools.takewhile(lambda trial: trial.hardware_stage == expected, itertools.chain((first,), pending))
    return list(itertools.islice(stage, limit))


def pause_marker(path, output):
    if path is None:
        return None
    # Read a sentinel next to the private checkpoint. Never create or remove
    # it, and never treat an arbitrary path or the checkpoint as this signal.
    marker = path.resolve()
    if marker.parent != output.parent or marker.suffix.lower() != ".pause" or marker == output:
        raise SystemExit("--pause-file must be a .pause file beside the local checkpoint.")
    return marker


def compatible_source_fingerprints(sources):
    """Recognize only reviewed, byte-identical runner changes to scheduling."""
    from warm_batch_compat import COMPATIBLE_RUNNER_SHA256
    key = "scripts/run_warm_benchmarks.py"
    result = dict(sources)
    if key in result:
        result[key] = COMPATIBLE_RUNNER_SHA256.get(result[key], result[key])
    return result


def write_trial(output, row):
    with output.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def raw_quality(case, answer):
    # Fast objective markers only. Never execute model-supplied source.
    lowered = answer.lower()
    if case == "short-1":
        return bool(re.search(r"\bparis\b", lowered))
    if case == "math-1":
        return bool(re.search(r"\b391\b", lowered))
    if case == "short-3":
        tokens = set(re.findall(r"\b(?:mercury|venus|earth|mars|jupiter|saturn|uranus|neptune)\b", lowered))
        return len(tokens) == 3 and "pluto" not in lowered
    return None


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("plan", "run"), default="plan")
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--models", type=lambda x: csv_choice(x, MODELS), default=tuple(MODELS))
    parser.add_argument("--devices", type=lambda x: csv_choice(x, DEVICES), default=DEVICES)
    parser.add_argument("--suites", type=lambda x: csv_choice(x, ("reference", "review")), default=("reference", "review"))
    parser.add_argument("--cases", type=lambda x: csv_choice(x, RAW_CASES + REVIEW_CASES), default=RAW_CASES + REVIEW_CASES)
    parser.add_argument("--contexts", type=lambda x: csv_ints(x, 4096, 65536), default=(4096,))
    parser.add_argument("--threads", type=lambda x: csv_ints(x, 1, 32), default=(8,))
    parser.add_argument("--specs", type=lambda x: csv_choice(x, ("off", "mtp")), default=("off", "mtp"))
    parser.add_argument("--mixed-layers", type=int, default=32)
    parser.add_argument("--npu", choices=("off", "on", "both"), default="both")
    parser.add_argument("--knowledge", choices=("off", "on", "both"), default="both")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--max-new-configurations", type=int)
    parser.add_argument("--batch-size", type=int, metavar="N",
                        help="checkpoint at most N unfinished trials, then exit; use 10 for ten-trial batches")
    parser.add_argument("--pause-file", type=Path,
                        help="a .pause file beside --output; stop after the current trial when it exists")
    parser.add_argument("--batch-hardware-stage", choices=BATCH_STAGE_KEYS)
    parser.add_argument("--expected-completed", type=int)
    parser.add_argument("--shared-pause-file", type=Path)
    parser.add_argument("--print-matrix", action="store_true")
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--oneapi-bin", type=Path)
    parser.add_argument("--gpu-device", default="SYCL0")
    parser.add_argument("--reference-prompts", type=Path)
    parser.add_argument("--npu-model-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not 1 <= args.repeats <= 10 or not 1 <= args.mixed_layers <= 63:
        parser.error("repeats must be 1–10 and mixed layers must be 1–63")
    if args.max_new_configurations is not None and args.max_new_configurations < 1:
        parser.error("maximum new configurations must be positive")
    if args.batch_size is not None and not 1 <= args.batch_size <= 10000:
        parser.error("batch size must be between 1 and 10000")
    if (args.pause_file is not None or args.shared_pause_file is not None) and args.stage != "run":
        parser.error("pause-file options apply to a run, not a plan")
    if args.batch_hardware_stage is not None and (
        args.stage != "run" or len(args.models) != 1 or args.batch_size is None
        or args.expected_completed is None or args.expected_completed < 0
    ):
        parser.error("hardware-stage dispatch needs one model, run mode, a batch size and the expected checkpoint count")
    if args.expected_completed is not None and args.batch_hardware_stage is None:
        parser.error("the checkpoint count belongs to a hardware-stage dispatch")
    if not re.fullmatch(r"SYCL[0-9]{1,2}", args.gpu_device):
        parser.error("the Windows Arc device ID must be a SYCL device, e.g. SYCL0")
    return args


def plan_details(trials, model_status):
    viable = [t for t in trials if model_status.get(t.arm.model_id) in (None, "ready")]
    return dict(model_files=model_status, engine_configurations=len({t.arm for t in viable}),
                reference_trials=sum(t.suite == "reference" for t in viable),
                review_trials=sum(t.suite == "review" for t in viable),
                unsupported_or_missing_file_trials=len(trials) - len(viable),
                hardware_stages=[STAGE_LABELS[stage] for stage in HARDWARE_STAGES
                                 if any(t.hardware_stage == stage for t in trials)],
                note="NPU and graph apply to review only. CPU-only generation is excluded. A planned profile is not proof the model fits.")


def run(args, trials, model_paths, model_status):
    from benchmark_reference import load_reference_prompts
    from benchmark_warm_engine import EngineConfig, EngineError, WarmEngine
    if "review" in args.suites:
        from benchmark_warm_bridge import ReviewFixture, make_npu_ranker, run_review

    if not args.engine or not args.engine.is_file() or not args.output or not model_paths:
        raise SystemExit("Run requires an installed --engine, local --output and at least one verified model file.")
    if not args.reference_prompts and "reference" in args.suites:
        raise SystemExit("Run needs --reference-prompts (downloaded once before timing).")
    prompts = load_reference_prompts(args.reference_prompts) if "reference" in args.suites else {}
    output = safe_output_path(args.output)
    marker = pause_marker(args.pause_file, output)
    shared_marker = pause_marker(getattr(args, "shared_pause_file", None), output)

    def paused():
        return any(path is not None and path.exists() for path in (marker, shared_marker))

    if paused():
        print("Paused before opening a model. Remove the pause marker to resume.", flush=True)
        return 0
    scratch_parent = Path(os.environ["LOCALAPPDATA"]) / "SiliconHandoffBench"
    with run_lock(scratch_parent):
        guard_no_running_model()
        print("Verifying checkpoint and model files before loading the next trial...", flush=True)
        engine = args.engine.resolve(strict=True)
        bundle, intel_bin = dependency_fingerprints(engine, args.oneapi_bin)
        child_env = {"PATH": str(intel_bin) + os.pathsep + os.environ.get("PATH", "")}
        repo = Path(__file__).resolve().parents[1]
        candidates = [Path(__file__), repo / "scripts" / "benchmark_reference.py"]
        candidates.extend((repo / "scripts").glob("benchmark_warm_*.py"))
        if "review" in args.suites:
            candidates.extend((repo / "package" / "ReviewBridge" / "jobs-v2").glob("*.py"))
        signature_evidence = dict(schema_version=1, engine_sha256=bundle["engine_binary"], dependency_bundle=bundle,
                                  model_sha256={k: measure_file_sha(v) for k, v in model_paths.items()},
                                  sources=compatible_source_fingerprints(
                                      {x.relative_to(repo).as_posix(): measure_file_sha(x) for x in candidates}),
                                  prompt_digests={k: hashlib.sha256(v.encode()).hexdigest() for k, v in prompts.items()},
                                  npu_inputs=npu_fingerprints(args.npu_model_dir) if "review" in args.suites else {},
                                  os_version=str(sys.getwindowsversion()), trial_ids=[t.envelope()["run_id"] for t in trials],
                                  gpu_device=args.gpu_device)
        signature = hashlib.sha256(json.dumps(signature_evidence, sort_keys=True).encode()).hexdigest()
        output.parent.mkdir(parents=True, exist_ok=True)
        completed = load_completed(output, signature)
        trial_ids = set(signature_evidence["trial_ids"])
        if not completed <= trial_ids:
            raise SystemExit("The checkpoint contains a trial outside this matrix. No rows were changed.")
        previous_count = len(completed)
        dispatch = getattr(args, "batch_hardware_stage", None)
        if dispatch:
            if previous_count != args.expected_completed:
                raise SystemExit("The checkpoint advanced after planning. Replan the all-model batch.")
            selected = next_stage_batch(trials, completed, args.batch_size, dispatch)
        else:
            selected = next_batch(trials, completed, args.batch_size)
        try_count = len(selected)
        batch_count = 0
        if not try_count:
            print(f"Matrix complete: {previous_count}/{len(trials)} checkpointed. No model opened.", flush=True)
            return 0
        cursor = selected[0]
        print(f"Batch: {previous_count}/{len(trials)} checkpointed; up to {try_count} new trials. "
              f"Next: {cursor.arm.model_id} {cursor.arm.device}/{cursor.arm.spec} "
              f"{cursor.suite}/{cursor.case_id}, repeat {cursor.repetition}.", flush=True)

        def record(value):
            nonlocal batch_count
            write_trial(output, value)
            completed.add(value["run_id"])
            batch_count += 1
            config = value["config"]
            print(f"Checkpointed {batch_count}/{try_count} this batch, {len(completed)}/{len(trials)} total: "
                  f"{value['model_id']} {config['device']}/{config['spec']} {value['suite']}/{value['case_id']} "
                  f"repeat {value['repetition']} ({value['state']})", flush=True)

        any_timed = False
        with tempfile.TemporaryDirectory(prefix="fixture-", dir=scratch_parent) as scratch:
            ranker = None
            phase = None
            npu_skip = "npu_model_not_supplied"
            budget = args.max_new_configurations or math.inf
            tries = 0
            for (stage, arm), group in itertools.groupby(selected, key=lambda t: (t.hardware_stage, t.arm)):
                if paused():
                    break
                pending = list(group)
                if stage != phase:
                    # Drop the warmed NPU ranker before advancing to Arc-only.
                    ranker = None
                    phase = stage
                    npu_skip = "npu_model_not_supplied"
                    print(f"Hardware stage: {STAGE_LABELS[stage]} (NPU is for review only)", flush=True)
                    if args.npu_model_dir and any(t.hardware_stage == stage and t.npu for t in selected):
                        try:
                            ranker = make_npu_ranker(args.npu_model_dir)
                            ranker.warm_up()
                        except (OSError, RuntimeError, ImportError, ValueError):
                            ranker = None
                            npu_skip = "npu_runtime_not_verified"
                if model_status.get(arm.model_id) != "ready":
                    for trial in pending:
                        if paused():
                            break
                        record(trial.envelope() | dict(session_signature=signature,
                            state="unsupported", observation={}, reason="model_file_unverified"))
                    continue
                if tries >= budget:
                    break
                tries += 1
                guard_no_running_model()
                config = EngineConfig(executable=engine, model=model_paths[arm.model_id], model_id=arm.model_id,
                                      device=arm.device, gpu_device=args.gpu_device, gpu_layers=arm.gpu_layers,
                                      context=arm.context, threads=arm.threads, mtp=arm.spec == "mtp", env=child_env)
                registered = set()
                print(f"Warming {arm.model_id} {arm.device}/{arm.spec}, context {arm.context}, threads {arm.threads}", flush=True)
                try:
                    with WarmEngine(config) as server:
                        for trial in pending:
                            if paused():
                                break
                            guard_inference_ports()
                            row = trial.envelope() | dict(session_signature=signature, state="measured", reason=None)
                            if trial.suite == "reference":
                                obs, answer = server.measure(case_id=trial.case_id, prompt=prompts[trial.case_id],
                                                             max_tokens=128, repetition=trial.repetition,
                                                             temperature=0.0, seed=FIXED_SEED)
                                obs["quality_pass"] = raw_quality(trial.case_id, answer)
                            elif trial.npu and ranker is None:
                                row.update(state="unsupported", reason=npu_skip)
                                obs = {}
                            else:
                                generation = {}

                                def completion(packet):
                                    evidence, answer = server.measure(case_id=trial.case_id, prompt=packet,
                                            max_tokens=256, repetition=trial.repetition, temperature=0.0, seed=FIXED_SEED)
                                    generation.update(evidence)
                                    return {"text": answer, "timings": evidence["timings"]}

                                with ReviewFixture(scratch, case=trial.case_id) as fixture:
                                    obs = run_review(fixture, completion, npu=trial.npu, knowledge=trial.knowledge,
                                                     ranker=ranker, generation_device=arm.device)
                                if obs.get("status") in ("complete", "invalid_review") and generation:
                                    obs["generation"] = generation
                                else:
                                    row.update(state="failed", reason="review_not_verified")
                                    obs = {}
                            guard_inference_ports()
                            obs = obs | {"engine_binary_sha256": signature_evidence["engine_sha256"],
                                         "model_sha256": signature_evidence["model_sha256"][arm.model_id]}
                            record(row | {"observation": obs})
                            registered.add(row["run_id"])
                            any_timed |= row["state"] == "measured"
                except EngineError as error:
                    if error.code == "cleanup_failed":
                        raise SystemExit("Could not confirm benchmark process cleanup. No further model was started.") from None
                    print(f"Configuration could not be verified: {error.code}. {error}", flush=True)
                    code = "unsupported" if error.code in ("unsupported", "out_of_memory") else "failed"
                    # Do not record partial/fallback runs as a success or publish local logs.
                    for trial in pending:
                        if paused():
                            break
                        row = trial.envelope()
                        if row["run_id"] not in registered:
                            record(row | dict(session_signature=signature,
                                state=code, observation={}, reason="engine_or_device_not_verified"))
        if len(completed) == len(trials):
            end = "Matrix complete"
        elif paused():
            end = "Paused after checkpoint"
        elif batch_count == try_count:
            end = "Batch complete"
        else:
            end = "Configuration limit reached"
        print(f"{end}: {batch_count} new records; {len(trials) - len(completed)} unfinished. "
              "Rerun with the same checkpoint and suite choices to resume.", flush=True)
    # Failed and unsupported results are terminal records, not an instruction
    # for a batch launcher to stop advancing after a completed slice.
    return 0 if args.batch_size is not None or paused() or any_timed or not tries else 2


def main(argv=None):
    args = parse_args(argv)
    switches = {"off": (False,), "on": (True,), "both": (False, True)}
    trials = list(build_matrix(args.models, args.devices, args.suites, set(args.cases), args.contexts,
                               args.threads, args.specs, args.mixed_layers, args.repeats,
                               switches[args.npu], switches[args.knowledge]))
    if not trials:
        raise SystemExit("The requested model/mode/scenario combination has no applicable trials.")
    paths, status = choose_models(args.models_root, args.models) if args.models_root else ({}, {})
    print(json.dumps(plan_details(trials, status), indent=2), flush=True)
    if args.print_matrix:
        for trial in trials:
            print(json.dumps(trial.envelope(), sort_keys=True))
    if args.stage == "run":
        return run(args, trials, paths, status)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
