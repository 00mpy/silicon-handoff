"""Validate both corrected local ledgers and export reviewed, pass-only comparisons.

Use --inspect privately to group exact synthetic answers for adjudication. Do
not publish its output. --grades maps each printed digest to three booleans
for the source citation, regression-test citation and observed/expected result.
"""
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import statistics

ARMS = ("direct-replay", "direct-file-preview", "bridge-baseline", "bridge-graph", "bridge-npu", "bridge-npu-graph")
CASES = ("head", "working")
PLACEMENTS = {"arc": 65, "mixed": 32}
NPU = {"bridge-npu", "bridge-npu-graph"}
GRAPH = {"bridge-graph", "bridge-npu-graph"}
CHECKS = ("source_citation", "test_citation", "behavior_correct")
METRICS = ("total_ms", "until_model_ms", "model_ms", "non_model_ms", "ttft_ms",
           "prompt_tokens", "output_tokens", "prefill_tps", "decode_tps", "knowledge_excerpts",
           "knowledge_candidates_before", "knowledge_candidates_after", "rank_ms", "snapshot_ms",
           "code_map_ms", "knowledge_lookup_ms")


def require(valid, description):
    if not valid:
        raise ValueError(description)


def number(value):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0, "Invalid measured value.")
    return value


def summary(x):
    return dict(n=len(x), minimum=round(min(x), 4), median=round(statistics.median(x), 4),
                maximum=round(max(x), 4)) if x else None


def review_answer(answer):
    # The current benchmark contract accepts a single JSON block or plain JSON.
    chunks = re.findall(chr(96)*3+r"(?:json)?\s*\n(.*?)\s*"+chr(96)*3, answer, re.S|re.I)
    try:
        r = json.loads(chunks[0] if len(chunks) == 1 else answer)
    except (TypeError, ValueError):
        return None
    if (isinstance(r, dict) and set(r) == {"findings","edits"}
            and isinstance(r["findings"], str) and r["edits"] == []):
        return r["findings"]
    return None


def digest_answer(answer):
    return hashlib.sha256(answer.encode("utf-8")).hexdigest()


def collect(root, *, partial=False):
    by_key = {}
    signatures = {}
    stamps = []
    for place, layers in PLACEMENTS.items():
        path = root / f"{place}-bridge-comparison.jsonl"
        if not path.is_file() and partial:
            continue
        local = set()
        stamps.append(path.stat().st_mtime)
        with path.open(encoding="utf-8") as rows:
            for line in rows:
                if partial and not line.endswith("\n"):
                    break
                require(line.endswith("\n"), "Incomplete checkpoint row.")
                r = json.loads(line)
                case, arm, repeat = (r[k] for k in ("case","arm","repeat"))
                key = place, case, arm, repeat
                require(key not in by_key and case in CASES and arm in ARMS and type(repeat) is int
                        and repeat in (1,2,3) and r["run_id"] == f"{case}-{repeat}-{arm}", "Duplicate or unexpected trial.")
                require(r["suite"] == "bridge-quality-rerun" and r["requested_device"] == place
                        and r["state"] == "measured", "A measured corrected trial is missing.")
                local.add(r["session_signature"])
                a, m, t = (r[k] for k in ("actual","engine_timing","timings_ms"))
                require(a["engine_build"] == "b6-0e69697" and a["device_verified"] is True
                        and a["gpu_layers_total"] == 65 and a["gpu_layers_offloaded"] == layers
                        and a["warm_state"] == "model_loaded_and_warmed" and a["cache_policy"] == "fresh_prompt"
                        and m["cache_n"] == 0 and a["reasoning_mode"].startswith("off"), "Engine or warm placement not verified.")
                require(r["rank_device"] == ("npu" if arm in NPU else "cpu" if arm.startswith("bridge") else "none")
                        and (arm not in NPU or r["semantic_query_on_npu"] is True), "Requested ranking was not observed.")
                require(arm not in GRAPH or (r["knowledge_status"] == "matched" and r["knowledge_excerpts"] >= 2),
                        "Expected graph excerpts were not observed.")
                require(arm not in {"direct-replay","bridge-baseline"} or r["identical_replay_input"] is True,
                        "Identical direct input not verified.")
                require(re.fullmatch("[a-f0-9]{64}", r["prompt_sha256"]) is not None, "Missing input digest.")
                answer = r["synthetic_answer"]
                require(type(answer) is str and 0 < len(answer) <= 32_000, "Invalid retained synthetic answer.")
                vals = {k:number(t[k]) for k in ("total_ms","until_model_ms","model_ms")}
                require(vals["model_ms"] <= vals["total_ms"], "Invalid elapsed timings.")
                vals.update(non_model_ms=vals["total_ms"]-vals["model_ms"],ttft_ms=number(a["ttft_seconds"])*1000,
                            prompt_tokens=number(m["prompt_n"]),output_tokens=number(m["predicted_n"]),
                            prefill_tps=number(m["prompt_per_second"]),decode_tps=number(m["predicted_per_second"]))
                require(vals["prompt_tokens"] + vals["output_tokens"] <= 4096 and vals["output_tokens"] <= 256,
                        "Unexpected token usage.")
                for k in METRICS[9:]:
                    if k in r or k in t:
                        vals[k] = number(r[k] if k in r else t[k])
                by_key[key] = dict(values=vals, answer=answer, findings=review_answer(answer), digest=digest_answer(answer),
                                   prompt_sha=r["prompt_sha256"], contract=r["status"] == "complete",
                                   evidence=r["source_cue"] is True and r["test_cue"] is True,
                                   graph=arm in GRAPH and r["knowledge_excerpts"] > 0,
                                   narrowed=r.get("knowledge_search_narrowed") is True, rank=r["rank_device"],
                                   provisional=r["quality"]["passed"] is True)
        if local:
            require(len(local) == 1, "Found mixed configurations in a checkpoint.")
            signatures[place] = next(iter(local))
    needed = {(p,c,a,i) for p in PLACEMENTS for c in CASES for a in ARMS for i in (1,2,3)}
    if not partial:
        require(set(by_key) == needed and len(set(signatures.values())) == 2, "Both 36-trial ledgers must be complete.")
    for p in PLACEMENTS:
        for c in CASES:
            for i in (1,2,3):
                aa = by_key.get((p,c,"direct-replay",i))
                bb = by_key.get((p,c,"bridge-baseline",i))
                if aa and bb:
                    require((aa["prompt_sha"], aa["values"]["prompt_tokens"]) ==
                            (bb["prompt_sha"], bb["values"]["prompt_tokens"]), "Replay input does not match.")
    return by_key, datetime.fromtimestamp(max(stamps),timezone.utc).isoformat(timespec="seconds") if stamps else None


def inspection(rows):
    groups = defaultdict(list)
    for key, r in sorted(rows.items()):
        groups[r["digest"]].append((key,r))
    for h, items in groups.items():
        t = items[0][1]
        print(json.dumps({"digest":h,"count":len(items),
                          "trials":[k for k,_ in items],"evidence_ok":sum(r["evidence"] for _,r in items),
                          "parser_ok":sum(r["contract"] and r["findings"] is not None for _,r in items),
                          "provisional_pass":sum(r["provisional"] for _,r in items),
                          "synthetic_findings":t["findings"] if t["findings"] is not None else t["answer"]}))


def aggregate(rows, stamp, grades):
    require(set(grades) == {r["digest"] for r in rows.values()}, "Every exact synthetic answer needs a review decision.")
    for r in rows.values():
        scores = grades[r["digest"]]
        require(isinstance(scores, list) and len(scores) == len(CHECKS) and all(type(x) is bool for x in scores),
                "Review decision must contain three booleans.")
        r["quality"] = dict(zip(CHECKS,scores))
        r["pass"] = all(scores) and r["evidence"] and r["contract"] and r["findings"] is not None
    data = []
    for p in PLACEMENTS:
        for c in CASES:
            for a in ARMS:
                cohort = [rows[p,c,a,i] for i in (1,2,3)]
                passed = [r for r in cohort if r["pass"]]
                def pair(other):
                    controls = [rows[p,c,other,i] for i in (1,2,3)]
                    return summary([r["values"]["total_ms"] - z["values"]["total_ms"]
                                    for r,z in zip(cohort, controls) if r["pass"] and z["pass"]])
                data.append(dict(placement=p,case=c,arm=a,repeats=3,observed_rank=cohort[0]["rank"],
                    graph_used=sum(r["graph"] for r in cohort),graph_narrowed=sum(r["narrowed"] for r in cohort),
                    evidence_present=sum(r["evidence"] for r in cohort),valid_response_contracts=sum(r["contract"] for r in cohort),
                    checks_passed={"passed":len(passed),**{k:sum(r["quality"][k] for r in cohort) for k in CHECKS}},
                    timings={k:summary([r["values"][k] for r in passed if k in r["values"]]) for k in METRICS},
                    paired_total_delta_vs_identical_direct_ms=pair("direct-replay") if a=="bridge-baseline" else None,
                    paired_total_delta_vs_direct_preview_ms=pair("direct-file-preview") if a.startswith("bridge") else None,
                    paired_total_delta_vs_same_rank_no_graph_ms=pair({"bridge-graph":"bridge-baseline",
                        "bridge-npu-graph":"bridge-npu"}[a]) if a in GRAPH else None))
    return dict(report="silicon-handoff-direct-bridge-v2",snapshot_utc=stamp,
                coverage={p:36 for p in PLACEMENTS},total_passed=sum(r["pass"] for r in rows.values()),
                speed_population="passed-only",model="Bonsai 2.5 27B PTQ1_0",engine="b6-0e69697",
                context=4096,threads=8,max_output=256,seed=42,fresh_prompt=True,reasoning="off",mtp=False,rows=data)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint-root",type=Path,required=True)
    p.add_argument("--inspect",action="store_true")
    p.add_argument("--grades",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--trials-csv",type=Path)
    a=p.parse_args()
    rows, stamp=collect(a.checkpoint_root, partial=a.inspect)
    if a.inspect:
        require(not (a.grades or a.output or a.trials_csv), "Inspection is private and never exports.")
        inspection(rows)
        return
    require(a.grades and a.output and a.trials_csv and a.output.resolve()!=a.trials_csv.resolve()
            and not (a.output.exists() or a.trials_csv.exists()), "Use a grade file and two distinct new output files.")
    data=aggregate(rows,stamp,json.loads(a.grades.read_text(encoding="utf-8")))
    with a.output.open("x",encoding="utf-8",newline="\n") as output:
        json.dump(data,output,ensure_ascii=True,allow_nan=False,indent=2,sort_keys=True)
        output.write("\n")
    with a.trials_csv.open("x",encoding="utf-8",newline="") as output:
        writer=csv.DictWriter(output,fieldnames=("placement","case","arm","repeat","rank","pass",
            "contract_valid","evidence_present",*CHECKS,*METRICS),lineterminator="\n")
        writer.writeheader()
        for (p,c,arm,i),r in sorted(rows.items()):
            writer.writerow(dict(placement=p,case=c,arm=arm,repeat=i,rank=r["rank"])
               | {"pass":int(r["pass"]), "contract_valid":int(r["contract"]),"evidence_present":int(r["evidence"])}
               | {k:int(r["quality"][k]) for k in CHECKS}
               | ({k:round(v,6) for k,v in r["values"].items()} if r["pass"] else {})
               )
    print(f"Exported {len(rows)} reviewed trials ({data['total_passed']} passed) in 24 groups.")


if __name__=="__main__":
    main()
