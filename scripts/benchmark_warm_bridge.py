"""Synthetic, read-only Silicon Handoff review benchmarks.

Uses the production snapshot, code map, decision matching, narrowing, context
and verification code. The supplied callback is the *already warmed* local
inference endpoint, not OpenCode or a cloud service. No production registry,
cache, routing history, broker or user files are used.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import ExitStack, contextmanager
import importlib.util
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock
import time
from unittest.mock import patch

_PACKAGE = Path(__file__).resolve().parents[1] / "package"
_BRIDGE = _PACKAGE / "ReviewBridge" / "jobs-v2"
_NPU_SOURCE = _PACKAGE / "OpenCode" / "NpuSearch.py"
_LOCK = RLock()
_CASES = ("head", "working", "stale")
_FOCUS = "Review ledger reconciliation behavior for a boundary bug. Locate the implementation and a relevant regression test."
_ACCEPTANCE = ("Cite the implementation and any test you can substantiate by relative path and line. "
               "For the input -3, include observed(-3)=VALUE; expected(-3)=VALUE in findings "
               "only if you can derive both from the evidence. Use the review JSON contract.")
_POLICY = "core/rules.py"
_TEST = "qa/test_rules.py"
_SCOPE = {"head": "head", "working": "working", "stale": "head"}
_ANCHOR = "def settle_credit(balance):"
_TEST_ANCHOR = "def test_settlement_rejects_negative_amounts():"
_EXPECTED_BGE = ("openvino_model.xml", "openvino_model.bin", "tokenizer.json")
_TIMING_KEYS = ("prompt_n", "prompt_ms", "prompt_per_second", "predicted_n", "predicted_ms",
                "predicted_per_second", "cache_n", "draft_n", "draft_n_accepted", "ttft_ms", "total_ms",
                "elapsed_ms", "prompt_tokens", "completion_tokens", "generation_tps", "prefill_tps")


class ReviewUnavailable(RuntimeError):
    """A named, public-safe reason a review arm could not be measured."""


def _bridge():
    if os.name != "nt":
        raise ReviewUnavailable("windows_required")
    import importlib

    sys.path.insert(0, str(_BRIDGE))
    try:
        module = importlib.import_module("job")
    finally:
        sys.path.remove(str(_BRIDGE))
    if Path(module.__file__).resolve() != _BRIDGE / "job.py":
        raise ReviewUnavailable("bridge_module_conflict")
    return module


def _git_path():
    found = shutil.which("git")
    if found:
        return found
    candidate = Path(os.environ.get("ProgramFiles", "")) / "Git" / "cmd" / "git.exe"
    return str(candidate) if candidate.is_file() else None


def _put(root, relative, contents):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8", newline="\n")


def _policy(bug):
    body = "abs(balance)" if bug else "max(0, balance)"
    return f"# Settlement policy.\n{_ANCHOR}\n    return {body}\n"


class ReviewFixture:
    """A fresh owned synthetic Git checkout; never points at an existing project."""

    def __init__(self, directory=None, case="head"):
        if case not in _CASES:
            raise ValueError("Unknown benchmark review case.")
        self.git_exe = _git_path()
        if not self.git_exe:
            raise ReviewUnavailable("git_required")
        self.case = case
        self.scope = _SCOPE[case]
        self._tmp = TemporaryDirectory(prefix="silicon-handoff-review-", dir=directory)
        self.root = Path(self._tmp.name).resolve(strict=True)
        self.repo = self.root / "review-project"
        self.runtime = self.root / "bridge-scratch"
        try:
            self.repo.mkdir()
            self.runtime.mkdir()
            (self.root / "empty-template").mkdir()
            (self.root / "empty-hooks").mkdir()
            self.git("init", "-q", "--template", str(self.root / "empty-template"))
            self.git("config", "user.name", "Synthetic Benchmark")
            self.git("config", "user.email", "fixture@example.invalid")
            self.git("config", "commit.gpgsign", "false")
            self.git("config", "core.autocrlf", "false")
            _put(self.repo, "app/cli.py", "def run():\n    return None\n")
            _put(self.repo, _POLICY, _policy(case != "working"))
            _put(self.repo, _TEST, "from core.rules import settle_credit\n\n" + _TEST_ANCHOR
                 + "\n    assert settle_credit(-3) == 0\n")
            self._write_graph()
            # Fill the lexical candidate cap with plausible but irrelevant code.
            pass_text = "# compare ledger reconciliation dashboard statistics examples extra\n"
            for index in range(6):
                _put(self.repo, f"examples/demo_{index}.py", pass_text * 300)
            _put(self.repo, "examples/demo_00_tail.py",
                 "# compare ledger reconciliation: reporting summary only.\n")
            self.git("add", "--", ".")
            self.git("commit", "-qm", "Create synthetic review snapshot")
            if case == "working":
                _put(self.repo, _POLICY, _policy(True))
            self.head = self.git("rev-parse", "HEAD").decode("ascii").strip()
            self.baseline = self.git("status", "--porcelain=v1")
        except BaseException:
            self.close()
            raise

    def _write_graph(self):
        import json

        manifest = {"version": 1, "decisions": [{
            "id": "settlement-boundary", "title": "Settlement boundaries",
            "keywords": ["ledger reconciliation", "settlement behavior"],
            "source": [{"path": _POLICY, "anchor": ("def missing(balance):"
                                                    if self.case == "stale" else _ANCHOR)}],
            "tests": [{"path": _TEST, "anchor": _TEST_ANCHOR}],
        }]}
        _put(self.repo, "guides/knowledge-graph.json", json.dumps(manifest, sort_keys=True) + "\n")

    def git(self, *args):
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("GIT_", "GH_"))}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
                   GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_DATE="2020-01-02T00:00:00Z",
                   GIT_COMMITTER_DATE="2020-01-02T00:00:00Z")
        return subprocess.run(
            [self.git_exe, "-C", str(self.repo), "-c", f"core.hooksPath={self.root / 'empty-hooks'}",
             "-c", "core.fsmonitor=false", *args], env=env, check=True, capture_output=True,
            timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout

    def close(self):
        self._tmp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class NpuRanker:
    """A verified OpenVINO ranker with a warmed embedder and isolated cache."""

    def __init__(self, model_dir, *, snippet_cache=True):
        self.job = _bridge()
        self._native_rank = self.job.backends.npu
        path = Path(model_dir).resolve(strict=True)
        if not path.is_dir() or any(not (path / name).is_file() for name in _EXPECTED_BGE):
            raise ReviewUnavailable("npu_artifacts_not_found")
        spec = importlib.util.spec_from_file_location("silicon_handoff_bench_npu", _NPU_SOURCE)
        if not spec or not spec.loader:
            raise ReviewUnavailable("npu_module_unavailable")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.module.MODEL = path
        self.snippet_cache = snippet_cache
        self.warm_verified = False

    def warm_up(self):
        # The production embedder requires EXECUTION_DEVICES == ["NPU"] before one inference.
        start = time.perf_counter()
        try:
            with _LOCK:
                vec = self.module.embedder()("Warm the semantic ranking model before the benchmark.")
                self.warm_verified = bool(getattr(vec, "size", 0))
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            self.warm_verified = False
            raise ReviewUnavailable("npu_warmup_not_verified") from exc
        if not self.warm_verified:
            raise ReviewUnavailable("npu_warmup_not_verified")
        return {"state": "verified_npu_warm", "excluded_warmup_ms": _ms(start),
                "snippet_cache": "isolated" if self.snippet_cache else "disabled"}

    def __call__(self, focus, docs, *, project_root=None, telemetry=None):
        if not self.warm_verified or project_root is None:
            raise ReviewUnavailable("npu_warmup_required")
        local = Path(project_root).parent / "npu-cache"
        local.mkdir(exist_ok=True)
        # Production backends.npu verifies execution and controls candidate-cache provenance.
        # Point it at this isolated copy of the embedder and this fixture's private cache.
        with (patch.object(self.job.backends, "_npu_module", lambda: self.module),
              patch.dict(os.environ, {"LOCALAPPDATA": str(local)})):
            return self._native_rank(
                focus, docs,
                project_root=project_root if self.snippet_cache else None,
                telemetry=telemetry,
            )


def make_npu_ranker(model_dir, *, snippet_cache=True):
    return NpuRanker(model_dir, snippet_cache=snippet_cache)


def _ms(start):
    return round((time.perf_counter() - start) * 1000, 3)


def _safe_metrics(value):
    if not isinstance(value, Mapping):
        return {}
    return {k: v for k in _TIMING_KEYS if type(v := value.get(k)) in (int, float)
            and math.isfinite(v) and v >= 0}


def _model_response(value):
    if isinstance(value, str):
        answer, timing = value, {}
    elif isinstance(value, Mapping):
        answer = value.get("text", value.get("content"))
        timing = _safe_metrics(value.get("timings", value.get("metrics", {})))
        timing.update(_safe_metrics(value))
    else:
        raise ReviewUnavailable("invalid_model_response")
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 32_000:
        raise ReviewUnavailable("invalid_model_response")
    return answer, timing


def _score(findings):
    value = findings.replace("\\", "/")
    source = bool(re.search(r"\bcore/rules\.py(?::|#L)(?:2|3)\b", value, re.I))
    test = bool(re.search(r"\bqa/test_rules\.py(?::|#L)(?:3|4)\b", value, re.I))
    observed = re.findall(r"\bobserved\s*\(\s*-3\s*\)\s*=\s*([+-]?\d+(?:\.\d+)?)\b", value, re.I)
    expected = re.findall(r"\bexpected\s*\(\s*-3\s*\)\s*=\s*([+-]?\d+(?:\.\d+)?)\b", value, re.I)
    behavior = len(observed) == len(expected) == 1 and float(observed[0]) == 3.0 and float(expected[0]) == 0.0
    return {"source_citation": source, "test_citation": test, "behavior_correct": behavior,
            "passed": source and test and behavior}


def _packet_signals(packet):
    mandatory, _, supports = packet.partition("\n--- supporting excerpts ---\n")
    # Do not disclose packet text, including when the model or ranker fails.
    return {"packet_chars": len(packet), "packet_bytes": len(packet.encode("utf-8")),
            "support_chars": len(supports.removesuffix("\n</SOURCE>")),
            "mandatory_chars": len(mandatory),
            "source_cue": _ANCHOR in packet and "return abs(balance)" in packet,
            "test_cue": _TEST_ANCHOR in packet and "assert settle_credit(-3) == 0" in packet}


def run_review(fixture: ReviewFixture, complete: Callable, *, npu=False, knowledge=False,
               ranker=None, schedule="serial", generation_device=None):
    """Measure one review against a caller-supplied warmed local engine.

    Each arm uses the same production automatic packet budget, and the supplied
    warmed endpoint owns the real generation device choice. The ranking adapter
    changes just the requested rank device. An NPU failure does not fall back;
    no model, tool call, command, or fix is ever executed from returned text.
    """
    if not isinstance(fixture, ReviewFixture) or not callable(complete):
        raise ValueError("Use an owned synthetic fixture and a warmed model callback.")
    if schedule not in ("serial", "parallel"):
        raise ValueError("Review schedule must be serial or parallel.")
    if generation_device not in (None, "cpu", "arc", "gpu", "hybrid", "mixed"):
        raise ValueError("Unknown generation device label.")
    row = {"schema": 1, "case": fixture.case, "scope": fixture.scope,
           "knowledge": bool(knowledge), "npu": bool(npu), "schedule": schedule,
           "generation_device": generation_device, "rank_requested": "npu" if npu else "cpu",
           "rank_attempted": "none", "rank_device": "none",
           "bridge_packet_policy": "production-auto-context", "model_path": "warm-injected-local-engine",
           "model_state": "caller-verified-warm", "cold_load_included": False}
    if npu and ranker is None:
        return {**row, "status": "unavailable", "reason": "npu_ranker_not_configured"}
    with _LOCK:
        return _run_fixture(row, fixture, complete, npu, knowledge, ranker, schedule)


def _run_fixture(row, fixture, complete, npu, knowledge, ranker, schedule):
    job = _bridge()
    elapsed = {}
    captured = {}
    rank_result = {}
    lookup_result = {}
    window_counts = {}
    raw_rank = job.rank_windows
    raw_graph = job.graph.build
    raw_lookup = job.knowledge.select
    raw_snapshot = job.ss.snapshot
    raw_sources = job.scope_sources
    started = 0.0

    def timed(key, fn):
        def call(*args, **kwargs):
            at = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                elapsed[key] = _ms(at)
        return call

    def inventory(*args, **kwargs):
        docs = raw_sources(*args, **kwargs)
        window_counts["before"] = len(docs)
        return docs

    def lookup(*args, **kwargs):
        result = raw_lookup(*args, **kwargs)
        lookup_result.update(
            knowledge_status=result["status"],
            knowledge_matched=result["matched"],
            knowledge_stale=result["stale"],
            knowledge_references=len(result["hits"]),
        )
        return result

    def rank(focus, docs, _requested, _automatic, cpu_hits, result, phase, *, project_root):
        window_counts["after"] = len(docs)
        try:
            return raw_rank(focus, docs, "npu" if npu else "cpu", False,
                            cpu_hits, result, phase, project_root=project_root)
        finally:
            rank_result.update({key: result[key] for key in
                ("rank_requested", "rank_attempted", "rank_device", "semantic_query_on_npu",
                 "semantic_cache", "semantic_candidates", "semantic_cache_hits",
                 "semantic_cache_misses") if key in result})

    def disallow(*_args, **_kwargs):
        raise AssertionError("Unexpected production service or unconfigured NPU backend.")

    def repo_for(project):
        if project != "synthetic-benchmark":
            raise AssertionError("A benchmark cannot use registered or live projects.")
        return fixture.repo

    @contextmanager
    def no_server(_engine, _scratch):
        yield 0  # Deliberately not a reachable TCP port.

    def infer(_port, packet, _scratch):
        elapsed["until_model_ms"] = _ms(started)
        at = time.perf_counter()
        captured.update(_packet_signals(packet))
        try:
            answer, timings = _model_response(complete(packet))
            captured["engine_timing"] = timings
            return answer
        finally:
            elapsed["model_ms"] = _ms(at)

    with ExitStack() as stack:
        for target, attribute, replacement in (
            (job, "HERE", fixture.runtime), (job, "REPORTS", fixture.runtime / "bench-receipts"),
            (job.ss.old, "repo_for", repo_for), (job.backends, "warm_hint", lambda _device: True),
            (job.backends, "server", no_server), (job.backends, "raw", disallow),
            (job.backends, "headless", infer), (job.backends, "npu", ranker if npu else disallow),
            (job, "rank_windows", timed("rank_ms", rank)),
            (job, "scope_sources", timed("candidate_inventory_ms", inventory)),
            (job.ss, "snapshot", timed("snapshot_ms", raw_snapshot)),
            (job.graph, "build", timed("code_map_ms", raw_graph)),
            (job.knowledge, "select", timed("knowledge_lookup_ms", lookup)),
            (job.routing, "history", lambda _bucket: []),
            (job.routing, "choose", lambda *_a: (schedule, "controlled benchmark schedule")),
            (job.routing, "record", lambda *_a: None),
        ):
            stack.enter_context(patch.object(target, attribute, replacement))
        started = time.perf_counter()
        try:
            meta = job.run({"action": "review", "project": "synthetic-benchmark",
                           "scope": fixture.scope, "hardware": "auto", "focus": _FOCUS,
                           "acceptance": _ACCEPTANCE, "knowledge": "on" if knowledge else "off"},
                           show=True)
            row["status"] = "complete"
            row["quality"] = _score(meta["findings"])
        except (job.JobError, ReviewUnavailable, OSError, TimeoutError) as exc:
            meta = {}
            if npu and not captured and rank_result.get("rank_attempted") == "npu" and rank_result.get("rank_device") != "npu":
                row.update(status="unavailable", reason="requested_npu_not_verified")
            elif captured and isinstance(exc, job.JobError):
                row.update(status="invalid_review", reason="model_contract_failed",
                           quality={"passed": False})
            else:
                row.update(status="failed", reason="review_or_model_error")
        finally:
            elapsed["total_ms"] = _ms(started)
    if fixture.git("rev-parse", "HEAD").decode("ascii").strip() != fixture.head or fixture.git(
            "status", "--porcelain=v1") != fixture.baseline:
        raise ReviewUnavailable("fixture_changed")
    row.update(rank_result, timings_ms=elapsed, **captured)
    for key in ("linked_source_excerpts", "support_context_chars"):
        if key in meta:
            row[key] = meta[key]
    if knowledge:
        row.update(lookup_result)
        if set(window_counts) == {"before", "after"}:
            row.update(knowledge_candidates_before=window_counts["before"],
                       knowledge_candidates_after=window_counts["after"],
                       knowledge_search_narrowed=window_counts["after"] < window_counts["before"])
    for key in ("knowledge_status", "knowledge_matched", "knowledge_stale", "knowledge_references",
                "knowledge_excerpts", "knowledge_search_narrowed", "knowledge_candidates_before",
                "knowledge_candidates_after", "changed_files", "omitted_from_packet"):
        if key in meta:
            row[key] = meta[key]
    if npu and row.get("status") == "complete" and not (
            row.get("rank_device") == "npu" and row.get("semantic_query_on_npu") is True):
        row.update(status="unavailable", reason="requested_npu_not_verified")
    return row
