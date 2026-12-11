"""Compare a warm direct model to the review bridge on the same owned fixtures.

Default: print the matrix only. --dry-run exercises the real review fixture,
six routes and the comparison logic with stub completions, never timing silicon.
--run requires a verified Windows SYCL engine, BGE NPU runtime, and an idle host.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import benchmark_warm_bridge as review
from benchmark_warm_engine import EngineConfig, EngineError, WarmEngine
from run_warm_benchmarks import (dependency_fingerprints, choose_models, guard_inference_ports,
    guard_no_running_model, load_completed, measure_file_sha, npu_fingerprints,
    pause_marker, run_lock, safe_output_path, write_trial)

MODEL = "bonsai-ptq1"
FOCUS = "Review the ledger reconciliation behaviour for a boundary case. Locate the implementation and relevant regression test."
ACCEPTANCE = (
    "For an input of -3, explain what the implementation actually returns and what the test expects. "
    "Say whether they disagree. Cite the implementation and test with relative file paths and line numbers. "
    "Use the original numbers shown before each code line, not display positions. Plain English is fine. Do not propose edits."
)
CASES = ("head", "working")
ARMS = ("direct-replay", "direct-file-preview", "bridge-baseline", "bridge-graph",
        "bridge-npu", "bridge-npu-graph")
NPU = {"bridge-npu", "bridge-npu-graph"}
GRAPH = {"bridge-graph", "bridge-npu-graph"}
ROOT = Path(__file__).resolve().parents[1]

def check_answer(answer, evidence, bridge):
    """Provisional fixture checks. Inspect retained synthetic answers before publication."""
    try:
        findings, edits = bridge.ss.apply_result(answer, {}, set())
    except bridge.JobError:
        return dict(contract_valid=False, source_citation=False, test_citation=False,
                    behavior_correct=False, evidence_present=False, passed=False)
    if edits:
        raise RuntimeError("Read-only evidence grader received edits.")
    value = findings.replace("\\", "/").replace("\N{MINUS SIGN}", "-").replace(chr(96), "")
    def cite(path, lines):
        return bool(re.search(
            r"\b" + re.escape(path) + r"(?:\s*:\s*|\s*#L\s*|(?:\s+at)?\s+lines?\s+)"
            + rf"(?:{lines})\b", value, re.I))
    code_claims = {int(x) for x in re.findall(
        r"(?:\bobserved\s*\(\s*-3\s*\)\s*=|\b(?:returns?|evaluates to|actually gives|actual return is|returned)\s+(?:the value\s+)?)(?:\s*)(-?\d+)\b",
        value, re.I)}
    test_claims = {int(x) for x in re.findall(
        r"(?:\bexpected\s*\(\s*-3\s*\)\s*=|\b(?:expects?|should return|expects a return value of|expected result is)\s+(?:the value\s+)?)(?:\s*)(-?\d+)\b",
        value, re.I)}
    if not test_claims:
        test_claims = {int(x) for x in re.findall(
            r"\basserts?\s+(?:that\s+)?settle_credit\s*\(\s*-3\s*\)\s*(?:equals|==)\s*(-?\d+)\b",
            value, re.I)}
    src, test = cite("core/rules.py", "2|3"), cite("qa/test_rules.py", "3|4")
    behavior = code_claims == {3} and test_claims == {0}
    covered = bool(evidence.get("source_cue") and evidence.get("test_cue"))
    return dict(contract_valid=True, source_citation=src, test_citation=test,
                behavior_correct=behavior, evidence_present=covered,
                passed=src and test and behavior and covered)


def matrix(repeats):
    for case_index, case in enumerate(CASES):
        for repeat in range(1, repeats + 1):
            # Alternate direct replay vs live bridge order; record trial position.
            shift = (repeat + case_index - 1) % len(ARMS)
            order = ARMS[shift:] + ARMS[:shift]
            if repeat % 2 == 0:
                order = order[::-1]
            for order_index, arm in enumerate(order, 1):
                yield dict(run_id=f"{case}-{repeat}-{arm}", case=case, repeat=repeat,
                           arm=arm, position=order_index)

def stub(_prompt):
    return {"text": json.dumps({"findings": "core/rules.py:3 applies abs. qa/test_rules.py:4 "
        "specifies zero. observed(-3)=3; expected(-3)=0.", "edits":[]}), "timings": {}}

def reference_packet(fixture):
    packets = []
    def capture(packet):
        packets.append(packet)
        return stub(packet)
    result = review.run_review(fixture, capture, generation_device="arc")
    if result["status"] != "complete" or len(packets) != 1:
        raise RuntimeError("The base fixture packet was not available.")
    return packets[0]

def plain_packet(fixture):
    # No oracle selection, graph or ranker: deterministic bounded path-order preview
    # of the same fixture's Python files; capture the working-tree diff first.
    lines = []
    if fixture.scope == "working":
        delta = fixture.git("diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", "*.py")
        lines.append(delta.decode("utf-8", "strict")[:700])
    for path in sorted(fixture.repo.rglob("*.py"))[:12]:
        rel = path.relative_to(fixture.repo).as_posix()
        with path.open(encoding="utf-8") as stream:
            snippet, _ = review._bridge().review_evidence.numbered_excerpt(
                stream.read(240).splitlines(), 1, 325)
        lines.append(f"{rel}:1 (original line numbers)\n{snippet}")
    return review._bridge().contract("review", review._FOCUS, review._ACCEPTANCE,
                                      [], lines, "", "")

def compare(row, fixture, frozen, complete, ranker, device):
    arm = row["arm"]
    engine, private = {}, {}
    replay_equal = None
    def infer(packet):
        nonlocal replay_equal
        if arm in ("direct-replay", "bridge-baseline"):
            replay_equal = packet == frozen
            if not replay_equal:
                raise review.ReviewUnavailable("replay_input_mismatch")
        # The benchmark only ever uses its owned synthetic fixture.
        answer = complete(packet)
        private.update(synthetic_answer=answer["text"],
                       prompt_sha256=hashlib.sha256(packet.encode("utf-8")).hexdigest(),
                       **{k:v for k,v in review._packet_signals(packet).items()
                          if k in ("source_cue","test_cue")})
        engine.update(review._safe_metrics(answer["timings"]))
        return answer
    if arm.startswith("direct-"):
        started = perf_counter()
        packet = frozen if arm == "direct-replay" else plain_packet(fixture)
        before_model = perf_counter()
        answer = infer(packet)["text"]
        after_model = perf_counter()
        job = review._bridge()
        try:
            findings, _ = job.ss.apply_result(answer, {}, set())
            quality = review._score(findings)
            status = "complete"
        except job.JobError:
            quality, status = {"passed": False}, "invalid_review"
        ms = {"until_model_ms": (before_model-started)*1000, "model_ms": (after_model-before_model)*1000,
              "total_ms": (perf_counter()-started)*1000}
        evidence = dict(status=status, quality=quality, timings_ms=ms,
                        rank_device="none", semantic_query_on_npu=False)
    else:
        data = review.run_review(fixture, infer, npu=arm in NPU, knowledge=arm in GRAPH,
                                 ranker=ranker, generation_device=device)
        evidence = {k:data[k] for k in ("status","reason","quality","timings_ms","rank_device",
            "semantic_query_on_npu","knowledge_status","knowledge_excerpts","knowledge_search_narrowed",
            "knowledge_candidates_before","knowledge_candidates_after","semantic_cache_hits",
            "semantic_cache_misses") if k in data}
    if replay_equal is False:
        evidence.update(status="invalid_review", reason="replay_input_mismatch")
    if "synthetic_answer" in private:
        evidence["quality"] = check_answer(private["synthetic_answer"], private, review._bridge())
    return row | evidence | private | {"engine_timing": engine, "identical_replay_input": replay_equal}

def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--run", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    p.add_argument("--device", choices=["arc","mixed"], default="arc")
    p.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    p.add_argument("--batch-size", type=int, choices=range(1, 11), default=10)
    for key in ("engine","models-root","oneapi-bin","npu-model-dir","output","pause-file"):
        p.add_argument("--"+key, type=Path)
    return p.parse_args()

def main():
    args = arguments()
    review._FOCUS, review._ACCEPTANCE = FOCUS, ACCEPTANCE
    trials = list(matrix(args.repeats))
    if not args.run:
        if not args.dry_run:
            print(json.dumps({"model":MODEL,"device":args.device,"repeats":args.repeats,
                              "trials":len(trials),"cases":CASES,"arms":ARMS,"actual_inference":False}))
            return
        def fake_rank(_focus, docs, *, project_root, telemetry):
            telemetry["semantic_query_on_npu"] = True
            return [(name, line, None) for name, line, _ in docs[:8]]
        for row in trials:
            with review.ReviewFixture(case=row["case"]) as f:
                result = compare(row, f, reference_packet(f), stub, fake_rank, args.device)
                assert result["status"] == "complete" and result["quality"]["passed"]
                assert result["arm"] not in NPU or result["rank_device"] == "npu"
                if row["arm"] in ("bridge-baseline","direct-replay"):
                    assert result["identical_replay_input"]
                assert f.git("status", "--porcelain=v1") == f.baseline
                public = {k:v for k,v in result.items() if k != "synthetic_answer"}
                assert "core/rules.py" not in json.dumps(public)
        print(f"Dry run passed: {len(trials)} fixture checks using stub completions; no hardware evidence.")
        return
    if os.name != "nt" or not all((args.engine,args.models_root,args.npu_model_dir,args.output)):
        raise SystemExit("Run on Windows with --engine, --models-root, --npu-model-dir and --output.")
    output = safe_output_path(args.output)
    marker = pause_marker(args.pause_file or output.with_suffix(".pause"), output)
    if marker and marker.exists():
        print("Paused without opening a model.")
        return
    scratch = Path(os.environ["LOCALAPPDATA"]) / "SiliconHandoffBench"
    with run_lock(scratch):
        guard_no_running_model()
        models, status = choose_models(args.models_root, (MODEL,))
        if status.get(MODEL) != "ready":
            raise SystemExit("The matching PTQ1_0 model file is unavailable.")
        engine = args.engine.resolve(strict=True)
        bundle, intel = dependency_fingerprints(engine,args.oneapi_bin)
        # Fingerprints separate the corrected run from the historical checkpoint.
        sources = sorted((ROOT/"scripts").glob("benchmark_warm_*.py"))
        sources += sorted((ROOT/"package"/"ReviewBridge"/"jobs-v2").glob("*.py"))
        signature = hashlib.sha256(json.dumps([args.device,trials,bundle,measure_file_sha(models[MODEL]),
            npu_fingerprints(args.npu_model_dir), [measure_file_sha(p) for p in [Path(__file__),*sources]],
            str(sys.getwindowsversion())],sort_keys=True).encode()).hexdigest()
        done = load_completed(output,signature)
        if not done <= {trial["run_id"] for trial in trials}:
            raise SystemExit("The checkpoint does not match the chosen matrix.")
        pending = [trial for trial in trials if trial["run_id"] not in done][:args.batch_size]
        if not pending:
            print("Matrix is already complete; no model was opened.")
            return
        output.parent.mkdir(parents=True,exist_ok=True)
        npu = review.make_npu_ranker(args.npu_model_dir)
        npu.warm_up()
        env = {"PATH":str(intel)+os.pathsep+os.environ.get("PATH","")}
        config = EngineConfig(engine,models[MODEL],MODEL,device=args.device,
                              gpu_layers=32 if args.device=="mixed" else None,env=env)
        with TemporaryDirectory(prefix="bridge-variation-",dir=scratch) as temporary, WarmEngine(config) as model:
            for row in pending:
                if marker and marker.exists():
                    break
                actual = {}
                def complete(packet):
                    info, answer = model.measure(case_id=row["case"],prompt=packet,repetition=row["repeat"],
                                                 max_tokens=256,temperature=0,seed=42)
                    actual.update({k:info[k] for k in ("device_verified","gpu_layers_offloaded",
                        "gpu_layers_total","warm_state","cache_policy","wall_seconds","ttft_seconds",
                        "engine_build","prompt_mode","reasoning_mode")})
                    return {"text":answer,"timings":info["timings"]}
                try:
                    with review.ReviewFixture(temporary,case=row["case"]) as f:
                        result = compare(row,f,reference_packet(f),complete,npu,args.device)
                except EngineError as error:
                    if error.code=="cleanup_failed":
                        raise
                    result = row | {"status":"failed","reason":error.code}
                guard_inference_ports()
                state = "measured" if actual and result["status"] in ("complete","invalid_review") else "failed"
                if result.get("reason")=="replay_input_mismatch":
                    state="failed"
                write_trial(output,result | {"state":state,"actual":actual,"session_signature":signature,
                                             "suite":"bridge-quality-rerun","requested_device":args.device})
                done.add(row["run_id"])
                print(f"{len(done)}/{len(trials)} checkpointed: {row['case']}, {row['arm']}: {state}.",flush=True)

if __name__ == "__main__":
    main()
