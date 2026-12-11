"""Validate the local direct/bridge receipts and export public-safe numerical results."""
from collections import defaultdict
from datetime import datetime, timezone
import argparse, csv, json, math, statistics
from pathlib import Path

ARMS=("direct-replay","direct-file-preview","bridge-baseline","bridge-graph","bridge-npu","bridge-npu-graph")
CASES=("head","working")
NPU={"bridge-npu","bridge-npu-graph"}
GRAPH={"bridge-graph","bridge-npu-graph"}
METRICS=("total_ms","until_model_ms","model_ms","non_model_ms","ttft_ms","prompt_tokens","output_tokens",
         "prefill_tps","decode_tps","knowledge_excerpts","knowledge_candidates_before","knowledge_candidates_after","rank_ms","snapshot_ms","code_map_ms","knowledge_lookup_ms")

def fail(message):
    raise SystemExit(message)

def number(value):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:
        fail("A required measured value is invalid.")
    return value

def distribution(values):
    if not values:
        return None
    median=statistics.median(values)
    return dict(n=len(values),median=round(median,4),minimum=round(min(values),4),maximum=round(max(values),4))

def read_route(root, route):
    led=root/f"{route}-bridge-comparison.jsonl"
    found={}
    signatures=set()
    if not led.is_file():
        return found
    with led.open(encoding="utf-8") as handle:
        for record in handle:
            if not record.endswith("\n"):
                fail("A checkpoint is currently being written. Try again when the batch exits.")
            r=json.loads(record)
            case,arm,repeat=r["case"],r["arm"],r["repeat"]
            key=(case,arm,repeat)
            if case not in CASES or arm not in ARMS or repeat not in (1,2,3) or key in found:
                fail("Unexpected or duplicate trial.")
            if r.get("run_id")!=f"{case}-{repeat}-{arm}" or r.get("requested_device")!=route:
                fail("Trial ID or requested route does not match.")
            signatures.add(r["session_signature"])
            a,t,m,q=r["actual"],r["timings_ms"],r["engine_timing"],r["quality"]
            if (r["state"]!="measured" or a["device_verified"] is not True
                or a["warm_state"]!="model_loaded_and_warmed" or a["cache_policy"]!="fresh_prompt"
                or m["cache_n"]!=0 or a["gpu_layers_total"]!=65
                or a["gpu_layers_offloaded"]!=(65 if route=="arc" else 32)
                or a["engine_build"]!="b6-0e69697"):
                fail("Found an unverified model, placement, warm state or request.")
            if arm in ("direct-replay","bridge-baseline") and r["identical_replay_input"] is not True:
                fail("Identical-prompt comparison is not verified.")
            if arm in NPU and (r["rank_device"]!="npu" or r["semantic_query_on_npu"] is not True):
                fail("NPU was requested but not verified.")
            if arm not in NPU and r["rank_device"]!=("none" if arm.startswith("direct-") else "cpu"):
                fail("Unexpected observed ranking device.")
            values={k:number(t[k]) for k in ("total_ms","until_model_ms","model_ms")}
            if values["model_ms"]>values["total_ms"]:
                fail("Inconsistent phase and total timings.")
            values.update(non_model_ms=values["total_ms"]-values["model_ms"],ttft_ms=number(a["ttft_seconds"])*1000,
                          prompt_tokens=number(m["prompt_n"]),output_tokens=number(m["predicted_n"]),
                          prefill_tps=number(m["prompt_per_second"]),decode_tps=number(m["predicted_per_second"]))
            for key_metric in METRICS[9:]:
                if key_metric in r:
                    values[key_metric]=number(r[key_metric])
                elif key_metric in t:
                    values[key_metric]=number(t[key_metric])
            found[key]=dict(values=values,quality={k:q.get(k) is True for k in
                 ("passed","source_citation","test_citation","behavior_correct")},
                 graph_used=arm in GRAPH and r.get("knowledge_excerpts",0)>0,
                 graph_narrowed=arm in GRAPH and r.get("knowledge_search_narrowed") is True,
                 contract_valid=r["status"]=="complete",rank=r["rank_device"])
    if len(signatures)!=1:
        fail("Multiple benchmark configurations were mixed in one ledger.")
    for case in CASES:
        for repeat in (1,2,3):
            base=found.get((case,"bridge-baseline",repeat))
            direct=found.get((case,"direct-replay",repeat))
            if base and direct and base["values"]["prompt_tokens"]!=direct["values"]["prompt_tokens"]:
                fail("Paired baseline input token counts do not agree.")
    return found

def write_trial_csv(path, data):
    """Allowlist fields: never serialize a private receipt or its metadata."""
    quality_keys = ("passed", "source_citation", "test_citation", "behavior_correct")
    fieldnames = ("placement", "case", "arm", "repeat", "observed_rank",
                  "graph_used", "graph_narrowed", "contract_valid", *quality_keys, *METRICS)
    with path.open("x", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for route, rows in data.items():
            for case in CASES:
                for arm in ARMS:
                    for repeat in (1, 2, 3):
                        r = rows[(case, arm, repeat)]
                        writer.writerow(dict(
                            placement=route, case=case, arm=arm, repeat=repeat,
                            observed_rank=r["rank"], graph_used=int(r["graph_used"]),
                            graph_narrowed=int(r["graph_narrowed"]), contract_valid=int(r["contract_valid"]),
                            **{k: int(r["quality"][k]) for k in quality_keys},
                            **{k: round(r["values"][k], 6) for k in METRICS if k in r["values"]},
                        ))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint-root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--trials-csv",type=Path,help="Write all 72 verified trial rows to a new CSV.")
    p.add_argument("--private-preview",action="store_true")
    a=p.parse_args()
    data={route:read_route(a.checkpoint_root,route) for route in ("arc","mixed")}
    coverage={route:len(rows) for route,rows in data.items()}
    if a.trials_csv:
        if coverage != {"arc": 36, "mixed": 36} or a.private_preview:
            fail("Trial CSV requires a complete verified snapshot, not a private preview.")
        if a.trials_csv.exists() or (a.output and
            (a.output.exists() or a.output.resolve() == a.trials_csv.resolve())):
            fail("Choose distinct new paths for the exports.")
        write_trial_csv(a.trials_csv, data)
    if not a.output:
        print(json.dumps(coverage))
        return
    if coverage!={"arc":36,"mixed":36} and not a.private_preview:
        fail("Do not publish until all 72 planned measured observations are verified.")
    records=[]
    for route,rows in data.items():
        if len(rows)!=36:
            continue
        for case in CASES:
            for arm in ARMS:
                series=[rows[(case,arm,r)] for r in (1,2,3)]
                metric={k:distribution([r["values"][k] for r in series if k in r["values"]]) for k in METRICS}
                delta=None
                if arm=="bridge-baseline":
                    same=[rows[(case,"direct-replay",i)] for i in (1,2,3)]
                    delta=distribution([b["values"]["total_ms"]-d["values"]["total_ms"] for b,d in zip(series,same)])
                records.append(dict(placement=route,case=case,arm=arm,repeats=3,
                  observed_rank=series[0]["rank"],graph_used=sum(r["graph_used"] for r in series),
                  graph_narrowed=sum(r["graph_narrowed"] for r in series),
                  valid_response_contracts=sum(r["contract_valid"] for r in series),
                  checks_passed={k:sum(r["quality"][k] for r in series) for k in series[0]["quality"]},
                  timings=metric,paired_total_delta_vs_identical_direct_ms=delta))
    payload=dict(report="silicon-handoff-direct-bridge-v1",
      private_preview=a.private_preview, snapshot_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),coverage=coverage,
      model="Bonsai 2.5 27B PTQ1_0",engine="b6-0e69697",context=4096,threads=8,
      max_output=256,seed=42,fresh_prompt=True,reasoning="off",mtp=False,rows=records)
    with a.output.open("x",encoding="utf-8",newline="\n") as output:
        json.dump(payload,output,ensure_ascii=True,allow_nan=False,indent=2,sort_keys=True)
        output.write("\n")
    print(f"Exported {len(records)} aggregate rows only.")

if __name__=="__main__":
    main()
