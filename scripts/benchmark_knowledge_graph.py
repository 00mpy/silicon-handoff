"""Compare deterministic review evidence (Windows, Git, Python stdlib only)."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_knowledge_integration import (
    EVIDENCE, TAIL_MARKER, Fixture, _git_path, fake_lexical_npu, found_evidence, supporting,
)


def compare(fixture, scope, runs):
    from test_knowledge_integration import job
    samples = {"off": [], "on": []}
    expected = [f"{path}:{gold[0]}" for path, gold in EVIDENCE.items()]
    split = "\n--- supporting excerpts ---\n"
    for repetition in range(runs):
        order = ("off", "on") if repetition % 2 == 0 else ("on", "off")
        mandatory, sources, summary, rank_inputs = {}, {}, {}, {}
        for arm in order:
            fake_rank = Mock(side_effect=fake_lexical_npu)
            with fixture.bridge(npu_runner=fake_rank) as (packets, mapped, _):
                start = perf_counter()
                summary[arm] = result = job.run(
                    fixture.request(scope=scope, hardware="auto", knowledge=arm)
                )
                seconds = perf_counter() - start
            if len(packets) != 1 or len(mapped) != 1:
                raise RuntimeError("Expected exactly one review packet and normal map per run.")
            packet = packets[0]
            mandatory[arm] = packet.split(split, 1)[0]
            sources[arm] = mapped[0]
            rank_inputs[arm] = [len(call.args[1]) for call in fake_rank.call_args_list]
            samples[arm].append({
                "gold_source_and_test": found_evidence(packet),
                "ordinary_tail_included": TAIL_MARKER in supporting(packet),
                "supporting_chars": len(supporting(packet)),
                "whole_packet_chars": len(packet),
                "local_pipeline_ms": round(seconds * 1000, 2),
                "selected_rank_device": result["rank_device"],
                "mock_npu_input_counts": rank_inputs[arm],
            })
        if mandatory["off"] != mandatory["on"] or sources["off"] != sources["on"]:
            raise RuntimeError("The primary review packet or normal map inputs differed between arms.")
        on = summary["on"]
        before, after = on["knowledge_candidates_before"], on["knowledge_candidates_after"]
        samples["off"][-1]["optional_candidate_windows"] = before
        samples["on"][-1]["optional_candidate_windows"] = after
        if samples["on"][-1]["gold_source_and_test"] != expected:
            raise RuntimeError("The assisted packet did not contain all anchored evidence.")
        if scope == "head":
            if (not on["knowledge_search_narrowed"] or not 0 < after < before
                    or not samples["off"][-1]["ordinary_tail_included"]
                    or samples["on"][-1]["ordinary_tail_included"]
                    or rank_inputs["off"] != [before] or rank_inputs["on"] != [after]):
                raise RuntimeError("The strong HEAD match did not narrow actual optional selection.")
        elif (on["knowledge_search_narrowed"] or before != after
              or rank_inputs["off"] != [before] or rank_inputs["on"] != [after]):
            raise RuntimeError("Knowledge must not narrow a changed-file review.")
    return {
        "matched_diff_and_code_map": True,
        "gold_source_and_test": expected,
        "baseline": samples["off"],
        "knowledge_graph": samples["on"],
        "median_mocked_cpu_pipeline_ms": {arm: median(x["local_pipeline_ms"] for x in rows)
                                          for arm, rows in samples.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3, choices=range(1, 11), metavar="1..10",
                        help="Number of paired runs per selected scope; order alternates (default: 3).")
    parser.add_argument("--scope", choices=("head", "working", "both"), default="both",
                        help="Use both a focused HEAD review and one with tracked changes (default).")
    args = parser.parse_args()
    if sys.platform != "win32" or not _git_path():
        parser.error("Windows and Git are required for the actual bridge snapshot pipeline.")
    scopes = ("head", "working") if args.scope == "both" else (args.scope,)
    with TemporaryDirectory(prefix="silicon-knowledge-benchmark-") as tmp:
        c = Fixture(tmp)
        results = {scope: compare(c, scope, args.runs) for scope in scopes}
    print(json.dumps({
        "fixture": "synthetic ledger rules with lexical distractors",
        "scopes": results,
        "limits": "Actual Windows snapshot and review-packet pipeline. All runs execute on CPU. "
                  "Both model calls and NPU ranking are mocked; routes show selection only. "
                  "Timings are not model quality, tokens, real model time savings, or NPU/GPU speed.",
    }, indent=2))


if __name__ == "__main__":
    main()
