"""Known-answer same-model benchmark; each cold compile is a separate process."""
import argparse
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time

TARGET = "The database client repeats transient queries after an exponentially increasing delay."
QUERY = "Which component implements exponential backoff for retrying temporary database failures?"
OTHER = ("The window remembers its last position.", "Paint the empty overview panel.",
         "Calculate tax rounding for the quarterly invoice.", "The access menu has two levels.",
         "Convert temperatures from Celsius to Fahrenheit.", "The command parser accepts a file path.")

def ensure_bonsai_off():
    # Guard this workstation's known local server ports. Cannot identify every other model program.
    for port in (18080, 18081, 18083, 18380, 18381, 18383):
        try:
            with socket.create_connection(("127.0.0.1", port), .15):
                raise RuntimeError("A known model listener is active. Stop it through its own controls first.")
        except ConnectionRefusedError:
            pass
        except TimeoutError:
            continue

def sample(model, device, size):
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    import numpy as np
    import openvino as ov
    from tokenizers import Tokenizer

    stage = time.perf_counter()
    core = ov.Core()
    if device not in core.available_devices and not any(x.startswith(device+".") for x in core.available_devices):
        return dict(device=device, status="unsupported", reason="Device not reported by OpenVINO")
    tok = Tokenizer.from_file(str(model/"tokenizer.json"))
    tok.enable_truncation(max_length=128)
    tok.enable_padding(length=128)
    net = core.read_model(str(model/"openvino_model.xml"))
    net.reshape({p.any_name:[1,128] for p in net.inputs})
    try:
        compiled = core.compile_model(net, device, {"PERFORMANCE_HINT":"LATENCY"})
    except RuntimeError:
        return dict(device=device,status="unsupported",reason="Exact BGE export failed to compile on this device")
    actual=compiled.get_property("EXECUTION_DEVICES")
    if isinstance(actual,str): actual=[actual]
    if len(actual)!=1 or actual[0].split(".")[0]!=device:
        return dict(device=device,status="unsupported",reason="Actual execution device did not match")
    infer=compiled.create_infer_request()
    def vec(text):
        enc=tok.encode(text)
        vals={"input_ids":enc.ids,"attention_mask":enc.attention_mask,"token_type_ids":enc.type_ids}
        pred=infer.infer({i.any_name:np.asarray([vals[i.any_name]],dtype=np.int64) for i in compiled.inputs})
        arr=np.asarray(list(pred.values())[0]); v=np.asarray(arr[0,0] if arr.ndim==3 else arr[0],dtype=np.float32).copy()
        return v/max(float(np.linalg.norm(v)),1e-12)
    vec(QUERY)
    cold=time.perf_counter()-stage
    target_at=size//2
    docs=[OTHER[i%len(OTHER)]+f" Module number {i}." for i in range(size)]
    docs[target_at]=TARGET
    stage=time.perf_counter()
    index=np.stack([vec(t) for t in docs])
    warm=time.perf_counter()-stage
    stage=time.perf_counter()
    top=int(np.argmax(index@vec(QUERY)))
    query=time.perf_counter()-stage
    return dict(device=device,actual_device=actual[0],openvino=ov.__version__,status="passed" if top==target_at else "wrong-answer",
                cold_seconds=cold,warm_index_seconds=warm,cached_query_seconds=query)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",type=Path,required=True)
    p.add_argument("--devices",nargs="+",choices=("CPU","NPU","GPU"),default=["CPU","NPU"])
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--snippets",type=int,default=128)
    p.add_argument("--output",type=Path)
    p.add_argument("--single",choices=("CPU","NPU","GPU"))
    a=p.parse_args()
    if not 8<=a.snippets<=256 or not 1<=a.repeats<=12: p.error("Out-of-range workload")
    if a.single:
        try: print(json.dumps(sample(a.model,a.single,a.snippets)))
        except (ImportError, RuntimeError, OSError, KeyError, ValueError) as exc:
            print(json.dumps(dict(device=a.single,status="failed",reason=type(exc).__name__)))
        return 0
    ensure_bonsai_off()
    devices=list(dict.fromkeys(a.devices))
    trials=[]
    for n in range(a.repeats):
        for d in devices[n%len(devices):]+devices[:n%len(devices)]:
            ensure_bonsai_off()
            try:
                child=subprocess.run([sys.executable,"-I","-B",str(Path(__file__).resolve()),"--model",str(a.model),
                                      "--snippets",str(a.snippets),"--single",d],capture_output=True,check=True,timeout=180)
                row=json.loads(child.stdout)
            except (subprocess.SubprocessError,ValueError):
                row=dict(device=d,status="failed",reason="Child failed or timed out")
            trials.append(dict(run=n+1,**row))
    fields=("cold_seconds","warm_index_seconds","cached_query_seconds")
    summary={}
    for d in devices:
        rows=[r for r in trials if r["device"]==d and r["status"]=="passed"]
        summary[d]=dict(passed=len(rows),requested=a.repeats,
                        mean={k:statistics.mean(r[k] for r in rows) for k in fields} if rows else {})
    report=dict(task="BGE retrieval, not LLM reasoning",batch=1,sequence=128,snippets=a.snippets,trials=trials,summary=summary)
    out=json.dumps(report,indent=2)
    if a.output: a.output.write_text(out+"\n",encoding="utf-8")
    print(out)
    return 0 if all(r["status"]=="passed" for r in trials) else 1

if __name__=="__main__": sys.exit(main())
