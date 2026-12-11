"""Optional local-only semantic reranker over up to eight named, Git-tracked source files."""
from __future__ import annotations

from contextlib import nullcontext
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

MODEL = Path(__file__).resolve().parent.parent / "NPU-Bench/2026-12-08-portable/bge-base-int8-9a76c2f"
EXTS = {".cs", ".py", ".ts", ".tsx", ".js", ".jsx", ".c", ".h", ".cpp", ".hpp",
        ".rs", ".go", ".java", ".kt", ".swift", ".rb", ".php", ".vue", ".svelte"}
EXCLUDED = {"bin", "obj", "dist", "build", "vendor", "node_modules", "secrets", "credentials"}
SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "minLength": 3, "maxLength": 240},
        "files": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 8},
    },
    "required": ["query", "files"],
    "additionalProperties": False,
}
_EMBED = None


def git(root, *args):
    return subprocess.run(["git", "--literal-pathspecs", "-C", str(root), *args],
                          capture_output=True, check=True, timeout=12, creationflags=0x08000000).stdout


def embedder():
    global _EMBED
    # Local inference must not send vendor analytics. This applies only to
    # this process, before OpenVINO can initialize its telemetry worker.
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    if _EMBED is not None:
        return _EMBED
    import numpy as np
    from openvino import Core
    from tokenizers import Tokenizer

    core = Core()
    if "NPU" not in core.available_devices:
        raise RuntimeError("Intel NPU unavailable; use ordinary project search.")
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(length=128)
    graph = core.read_model(str(MODEL / "openvino_model.xml"))
    graph.reshape({port.any_name: [1, 128] for port in graph.inputs})
    compiled = core.compile_model(graph, "NPU")
    devices = compiled.get_property("EXECUTION_DEVICES")
    if isinstance(devices, str):
        devices = [devices]
    if list(devices) != ["NPU"]:
        raise RuntimeError("NPU execution could not be verified; no other device was used.")
    req = compiled.create_infer_request()

    def embed(text):
        enc = tokenizer.encode(text)
        tokens = {"input_ids": enc.ids, "attention_mask": enc.attention_mask, "token_type_ids": enc.type_ids}
        values = {port.any_name: np.asarray([tokens[port.any_name]], dtype=port.element_type.to_dtype())
                  for port in compiled.inputs}
        arr = np.array(req.infer(values)[compiled.output(0)], dtype=np.float32)
        vec = arr[0, 0] if arr.ndim == 3 else arr[0]
        return vec / max(np.linalg.norm(vec), 1e-9)

    _EMBED = embed
    return embed


def rank(query, files):
    if not isinstance(query, str) or not 3 <= len(query.strip()) <= 240:
        raise ValueError("Provide a query of 3 to 240 characters.")
    if not isinstance(files, list) or not 1 <= len(files) <= 8:
        raise ValueError("Provide one to eight relative file paths found by normal project search.")
    root = Path.cwd().resolve()
    top = Path(git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    if top != root:
        raise ValueError("OpenCode must be launched at the Git project root for NPU search.")
    candidates = []
    seen = set()
    for name in files:
        if not isinstance(name, str) or len(name) > 240 or ":" in name or "\\" in name:
            raise ValueError("Use a relative path with forward slashes.")
        rel = Path(name)
        if rel.is_absolute() or any(s.startswith(".") or s.lower() in EXCLUDED for s in rel.parts):
            raise ValueError("Hidden, generated, vendor or secrets directories are not supported.")
        if any(s in rel.stem.lower() for s in ("secret", "credential", "apikey", "private_key")):
            raise ValueError("Potential credential files are excluded.")
        if rel.suffix.lower() not in EXTS:
            raise ValueError("Only allowlisted source file types are supported.")
        actual = (root / rel).resolve(strict=True)
        if not actual.is_relative_to(root) or actual != root / rel or not actual.is_file():
            raise ValueError("Only regular files inside this project are supported.")
        if actual in seen:
            continue
        seen.add(actual)
        listed = git(root, "ls-files", "-z", "--error-unmatch", "--", rel.as_posix())
        if listed.rstrip(b"\0") != rel.as_posix().encode("utf-8"):
            raise ValueError("Only Git-tracked source files are supported.")
        if actual.stat().st_size <= 64 * 1024:
            with actual.open(encoding="utf-8-sig", errors="replace") as stream:
                lines = list(itertools.islice(stream, 320))
            for index in range(0, len(lines), 12):
                chunk = "".join(lines[index:index + 18]).strip()
                if chunk:
                    candidates.append((rel.as_posix(), index + 1, chunk[:720]))
    if not candidates:
        raise ValueError("No eligible source chunks were found.")
    embed = embedder()
    # Optional for older installations that don't ship the Control UI observer.
    jobs = Path(__file__).resolve().parent.parent / "ReviewBridge" / "jobs-v2"
    def observer():
        sys.path.insert(0, str(jobs))
        try:
            from ai_telemetry import observe
        except ImportError:
            return nullcontext()
        finally:
            sys.path.pop(0)
        return observe("npu", phase="ranking", device="npu")
    with observer() as sample:
        target = embed("Represent this sentence for searching relevant passages: " + query)
        ranked = sorted(
            [(float(target @ embed(f"{path}\n{chunk}")), path, line) for path, line, chunk in candidates],
            reverse=True,
        )
        if sample is not None:
            sample.finish()
    hits = [{"file": path, "line": line, "score": round(score, 4)} for score, path, line in ranked[:5]]
    return {"device": "NPU", "searched_chunks": len(candidates), "hits": hits}


def serve():
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            if "id" not in request:
                continue
            method = request["method"]
            params = request.get("params", {})
            if method == "initialize":
                requested = params.get("protocolVersion")
                protocol = requested if requested in {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"} else "2025-11-25"
                result = {"protocolVersion": protocol, "capabilities": {"tools": {}},
                          "serverInfo": {"name": "local-npu-search", "version": "1.0.0"}}
            elif method == "tools/list":
                result = {"tools": [{"name": "rank_code", "inputSchema": SCHEMA, "description":
                           "Use only if the user explicitly approves NPU semantic search. Ranks up to eight already identified tracked source files by meaning on the local Intel NPU. Use exact text search for names."}]}
            elif method == "tools/call" and params.get("name") == "rank_code":
                try:
                    args = params.get("arguments", {})
                    output = rank(args.get("query"), args.get("files"))
                    result = {"content": [{"type": "text", "text": json.dumps(output, ensure_ascii=True)}]}
                except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, ImportError) as exc:
                    result = {"isError": True, "content": [{"type": "text",
                              "text": (str(exc).splitlines() or ["NPU tool failed."])[0][:240]}]}
            elif method == "ping":
                result = {}
            else:
                print(json.dumps({"jsonrpc":"2.0","id":request["id"],"error":{"code":-32601,"message":"Unsupported method"}}), flush=True)
                continue
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
        except (ValueError, KeyError, TypeError):
            print(json.dumps({"jsonrpc":"2.0","id":request.get("id"),"error":{"code":-32600,"message":"Invalid request"}}), flush=True)


if __name__ == "__main__":
    serve()
