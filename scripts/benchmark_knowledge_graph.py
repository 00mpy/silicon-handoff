"""A/B measure evidence retrieval, not inference (Windows, Git, Python stdlib only)."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_knowledge_integration import Fixture, EVIDENCE, found_evidence, supporting, _git_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3, choices=range(1, 11), metavar="1..10",
                        help="Number of paired evaluations; order alternates (default: 3).")
    args = parser.parse_args()
    if sys.platform != "win32" or not _git_path():
        parser.error("Windows and Git are required for the actual bridge snapshot pipeline.")
    samples = {"off": [], "on": []}
    separation = "\n--- supporting excerpts ---\n"
    with TemporaryDirectory(prefix="silicon-knowledge-benchmark-") as tmp:
        f = Fixture(tmp)
        from test_knowledge_integration import job
        for repetition in range(args.runs):
            order = ("off", "on") if repetition % 2 == 0 else ("on", "off")
            mandatory = {}
            for arm in order:
                with f.bridge() as (packets, _, _):
                    start = perf_counter()
                    result = job.run(f.request(knowledge=arm))
                    seconds = perf_counter() - start
                if len(packets) != 1:
                    raise RuntimeError("The bridge did not emit exactly one review packet.")
                packet = packets[0]
                mandatory[arm] = packet.split(separation, 1)[0]
                samples[arm].append({
                    "gold_source_and_test": found_evidence(packet),
                    "supporting_chars": len(supporting(packet)),
                    "whole_packet_chars": len(packet),
                    "local_pipeline_ms": round(seconds * 1000, 2),
                    "code_map_kind": result["graph_kind"],
                    "rank_device": result["rank_device"],
                })
            if mandatory["off"] != mandatory["on"]:
                raise RuntimeError("The mandatory review evidence differed between arms.")
    expected = [f"{path}:{gold[0]}" for path, gold in EVIDENCE.items()]
    if not all(row["gold_source_and_test"] == expected for row in samples["on"]):
        raise RuntimeError("The assisted packet did not contain all anchored evidence.")
    print(json.dumps({
        "fixture": "synthetic ledger rules with lexical distractors",
        "matched_diff_and_code_map": True,
        "gold_source_and_test": expected,
        "baseline": samples["off"],
        "knowledge_graph": samples["on"],
        "median_local_pipeline_ms": {arm: median(x["local_pipeline_ms"] for x in rows)
                                     for arm, rows in samples.items()},
        "limits": "CPU-only pipeline and deterministic citation checks; generation is mocked. "
                  "Not a measure of model accuracy, token counts, realised time savings, or NPU/GPU speed.",
    }, indent=2))


if __name__ == "__main__":
    main()
