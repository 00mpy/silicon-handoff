"""Synthetic loopback tests. No real binary, model, or Apex service is started."""
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from time import sleep
import uuid
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_warm_engine as b


def make_config(**overrides):
    settings = dict(executable=Path("llama-server.exe"), model=Path("sample.gguf"),
                    model_id="sample-gguf", device="cpu", request_timeout=1)
    settings.update(overrides)
    return b.EngineConfig(**settings)


def stats(n=16, cache=0, draft=None):
    result = dict(cache_n=cache, prompt_n=18, prompt_ms=18.1, prompt_per_second=994.47,
                  predicted_n=n, predicted_ms=n * 4.5, predicted_per_second=222.22)
    if draft is not None:
        result.update(draft_n=draft, draft_n_accepted=min(4, draft))
    return result


@contextmanager
def server(model, state):
    state["calls"] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def response(self, status, content, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            try:
                self.wfile.write(content)
            except OSError:
                pass

        def write_json(self, status, body):
            self.response(status, json.dumps(body).encode())

        def do_GET(self):
            if self.headers.get("Authorization") != "Bearer synthetic-loopback-key":
                return self.write_json(401, {})
            if self.path != "/props":
                return self.write_json(404, {})
            if state.get("delay"):
                sleep(state["delay"])
            self.write_json(200, {
                "model_path": str(state.get("return_model", model)),
                "total_slots": 1, "default_generation_settings": {"n_ctx": state.get("context", 4096)},
                "build_info": "b1839-abcdef0", "is_sleeping": state.get("sleeping", False),
            })

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer synthetic-loopback-key":
                return self.write_json(401, {})
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["calls"].append((self.path, body))
            if self.path == "/apply-template":
                if state.get("no_template"):
                    return self.write_json(404, {})
                suffix = "[assistant]"
                if not state.get("same_template") and body["chat_template_kwargs"]["enable_thinking"]:
                    suffix += "<think>"
                return self.write_json(200, {"prompt": body["messages"][0]["content"] + suffix})
            if self.path != "/completion":
                return self.write_json(404, {})
            if body.get("cache_prompt") is not False:
                return self.write_json(400, {})
            if state.get("delay"):
                sleep(state["delay"])
            n = body["n_predict"] if body.get("ignore_eos") else 4
            draft = state.get("draft")
            timings = stats(n, cache=state.get("cache", 0), draft=draft)
            frames = [dict(content="A", stop=False), dict(content="bc", stop=False)]
            if not state.get("unfinished"):
                frames.append(dict(content="", stop=True, timings=timings,
                                   stop_type="limit", truncated=state.get("truncated", False)))
            data = b"".join(b"data: " + json.dumps(frame).encode() + b"\n\n" for frame in frames)
            self.response(200, data, "text/event-stream")

    listener = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
    worker.start()
    try:
        yield listener.server_port
    finally:
        listener.shutdown()
        listener.server_close()
        worker.join(timeout=1)


@contextmanager
def mock_engine(folder, port, logs, *, file_logs=None, **settings):
    model = Path(folder) / "sample.gguf"
    model.write_bytes(b"GGUF fixture only")
    binary = Path(folder) / "llama-server.exe"
    binary.write_bytes(b"MZ synthetic header, not a binary")
    config = make_config(executable=binary, model=model, **settings)
    owned = Mock()
    owned.poll.return_value = None
    owned.stdout = io.BytesIO(logs.encode())
    def spawn_with_logs(argv, **_):
        if file_logs is not None:
            path = Path(argv[argv.index("--log-file") + 1])
            path.write_text(file_logs, encoding="utf-8")
        return owned

    # Standard-library HTTP requests target the actual disposable listener.
    # The native engine launch is mocked; no fixture binary is executed.
    with patch.object(b, "_single_engine", return_value=nullcontext()), \
            patch.object(b, "_port", return_value=port), \
            patch.object(b.secrets, "token_urlsafe", return_value="synthetic-loopback-key"), \
            patch.object(b.subprocess, "Popen", side_effect=spawn_with_logs) as spawn, \
            patch.object(b.subprocess, "CREATE_NO_WINDOW", getattr(subprocess, "CREATE_NO_WINDOW", 0), create=True):
        yield b.WarmEngine(config), owned, spawn


CPU_LOG = "load_tensors: CPU_Mapped model buffer size = 1000.00 MiB\n"
GPU_LOG = (
    "llama_prepare_model_devices: using device SYCL0 (Intel(R) Arc(TM) B390 GPU) (private ID) - 10000 MiB free\n"
    "load_tensors: offloaded 65/65 layers to GPU\n"
    "load_tensors: SYCL0 model buffer size = 1000.00 MiB\n"
)


class WarmBench(unittest.TestCase):
    def test_uses_only_explicit_safe_argv(self):
        cfg = make_config()
        argv = b._server_argv(cfg, Path("folder with space") / "llama-server.exe",
                              Path("model with spaces.gguf"), 36123, Path("local.key"))
        for flag, expected in {
            "--host": "127.0.0.1", "--port": "36123", "--device": "none",
            "--n-gpu-layers": "0", "--fit": "off", "--parallel": "1", "--spec-type": "none",
            "--sleep-idle-seconds": "-1", "--threads": "8",
        }.items():
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        self.assertIn("--no-webui", argv)
        self.assertIn("--offline", argv)
        self.assertEqual(argv[argv.index("--log-verbosity") + 1], "4")
        self.assertEqual(argv[argv.index("--log-file") + 1], "engine.log")
        self.assertIn("--no-cache-prompt", argv)
        self.assertIn("--no-kv-offload", argv)
        self.assertNotIn("--connect", argv)
        mixed = make_config(device="mixed", gpu_layers=32, mtp=True)
        args = b._server_argv(mixed, Path("llama-server.exe"), Path("sample.gguf"), 36123, Path("local.key"))
        self.assertEqual(args[args.index("--n-gpu-layers") + 1], "32")
        self.assertEqual(args[args.index("--spec-type") + 1], "draft-mtp")
        self.assertEqual(args[args.index("--spec-draft-n-max") + 1], "2")
        env = b._child_env({"LLAMA_ARG_CONNECT": "1", "llama_arg_host": "not-loopback",
                            "HUGGING_FACE_HUB_TOKEN": "removed", "SYCL_CACHE_PERSISTENT": "1"})
        self.assertNotIn("LLAMA_ARG_CONNECT", env)
        self.assertNotIn("llama_arg_host", env)
        self.assertNotIn("HUGGING_FACE_HUB_TOKEN", env)
        self.assertEqual(env["SYCL_CACHE_PERSISTENT"], "1")

    def test_gpu_and_cpu_placement_require_evidence(self):
        self.assertEqual(b._verified_device(make_config(), CPU_LOG), (0, None, None))
        self.assertEqual(b._verified_device(make_config(device="arc"), GPU_LOG), (65, 65, "SYCL0"))
        with self.assertRaisesRegex(b.EngineError, "every target layer"):
            b._verified_device(make_config(device="arc"), GPU_LOG.replace("65/65", "32/65"))
        self.assertEqual(b._verified_device(make_config(device="mixed", gpu_layers=32),
                                            GPU_LOG.replace("65/65", "32/65")), (32, 65, "SYCL0"))
        with self.assertRaisesRegex(b.EngineError, "not established"):
            b._verified_device(make_config(device="arc"), CPU_LOG)
        with self.assertRaisesRegex(b.EngineError, "CPU-only"):
            b._verified_device(make_config(), CPU_LOG + GPU_LOG)
        with self.assertRaisesRegex(b.EngineError, "not established"):
            b._verified_device(make_config(device="arc"), GPU_LOG.replace("Intel", "OtherVendor"))

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_warmup_auth_fresh_sse_and_reproducible_output_shape(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "sample.gguf"
            state = {}
            with server(model, state) as port, mock_engine(folder, port, CPU_LOG) as (engine, owned, spawn):
                with self.assertRaises(b.EngineError) as err:
                    engine.measure(case_id="reference", prompt="test", repetition=1)
                self.assertEqual(err.exception.code, "not_warm")
                with engine:
                    row, answer = engine.measure(case_id="reference", prompt="do not persist me", repetition=1)
                    self.assertEqual(answer, "Abc")
                    self.assertEqual(row["prompt_mode"], "model_chat_template")
                    self.assertEqual(row["reasoning_mode"], "off_template_switch_observed")
                    self.assertEqual(row["timings"]["cache_n"], 0)
                    self.assertEqual(row["warm_state"], "model_loaded_and_warmed")
                    self.assertTrue(row["device_verified"])
                    self.assertFalse(row["mtp_verified"])
                    self.assertEqual(row["engine_build"], "b1839-abcdef0")
                    self.assertGreater(row["wall_seconds"], 0)
                    self.assertLessEqual(row["ttft_seconds"], row["wall_seconds"])
                    record = Path(folder) / "rows.jsonl"
                    b.append_result(record, row)
                    public = record.read_text()
                    self.assertEqual(json.loads(public), row)
                    self.assertNotIn("do not persist me", public)
                    self.assertNotIn("Abc", public)
                    self.assertNotIn("synthetic-loopback-key", public)
                    self.assertNotIn(str(model), public)
                self.assertEqual([route for route, _ in state["calls"]],
                                 ["/completion", "/apply-template", "/apply-template", "/completion"])
                self.assertEqual(state["calls"][0][1]["n_predict"], 16)
                self.assertTrue(state["calls"][0][1]["ignore_eos"])
                self.assertFalse(state["calls"][-1][1]["ignore_eos"])
                self.assertFalse(spawn.call_args.kwargs["shell"])
                self.assertTrue(spawn.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW)
                owned.terminate.assert_called_once()
                self.assertIsNone(engine._process)
                self.assertIsNone(engine._scratch)

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_missing_template_does_not_silently_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            with server(Path(folder) / "sample.gguf", {"no_template": True}) as port, \
                    mock_engine(folder, port, CPU_LOG) as (engine, _, _), engine:
                with self.assertRaises(b.EngineError) as err:
                    engine.measure(case_id="reference", prompt="fixture", repetition=1)
                self.assertEqual(err.exception.code, "template_unavailable")
                row, _ = engine.measure(case_id="reference", prompt="fixture", repetition=2, chat_template=False)
                self.assertEqual(row["prompt_mode"], "raw_reconstruction")
                self.assertEqual(row["reasoning_mode"], "not_set_raw_prompt")

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_mtp_needs_runtime_marker_and_warm_draft_counters(self):
        for active, draft in ((False, 12), (True, None), (True, 0), (True, 12)):
            with self.subTest(active=active, draft=draft), tempfile.TemporaryDirectory() as folder:
                state = {"draft": draft}
                logs = GPU_LOG + ("speculative decoding enabled: draft-mtp\n" if active else "")
                with server(Path(folder) / "sample.gguf", state) as port, \
                        mock_engine(folder, port, logs, device="arc", mtp=True) as (engine, owned, _):
                    if active and draft:
                        with engine:
                            row, _ = engine.measure(case_id="reference", prompt="fixture", repetition=1)
                        self.assertTrue(row["mtp_verified"])
                        self.assertEqual(row["timings"]["draft_n"], 12)
                    else:
                        with self.assertRaises(b.EngineError) as err:
                            with engine:
                                self.fail("Engine with unverified speculation must not measure.")
                        self.assertEqual(err.exception.code, "mtp_unverified")
                        owned.terminate.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_first_placement_survives_log_tail_and_file_only_sink(self):
        noise = "unimportant launcher trace\n" * 600
        for pipe_logs, file_logs in ((GPU_LOG + noise, None), (noise, GPU_LOG + noise)):
            with tempfile.TemporaryDirectory() as folder:
                with server(Path(folder) / "sample.gguf", {}) as port, \
                        mock_engine(folder, port, pipe_logs, file_logs=file_logs, device="arc") as (engine, owned, _):
                    with engine:
                        row, _ = engine.measure(case_id="reference", prompt="fixture", repetition=1)
                        self.assertEqual(row["gpu_layers_offloaded"], 65)
                        self.assertEqual(row["gpu_backend"], "SYCL0")
                    owned.terminate.assert_called_once()
                    self.assertIsNone(engine._log_file)

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_measured_mtp_zero_not_counted_even_when_warmup_drafted(self):
        with tempfile.TemporaryDirectory() as folder:
            state = {"draft": 10}
            logs = GPU_LOG + "speculative decoding enabled: draft-mtp\n"
            with server(Path(folder) / "sample.gguf", state) as port, \
                    mock_engine(folder, port, logs, device="arc", mtp=True) as (engine, _, _), engine:
                state["draft"] = 0
                with self.assertRaises(b.EngineError) as err:
                    engine.measure(case_id="reference", prompt="fixture", repetition=1)
                self.assertEqual(err.exception.code, "mtp_unverified")

    def test_cleanup_releases_private_scratch_and_lock_on_process_failure(self):
        engine = b.WarmEngine(make_config())
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = OSError("unavailable")
        scratch, owner = Mock(), MagicMock()
        engine._process, engine._scratch, engine._owner = process, scratch, owner
        with self.assertRaises(b.EngineError) as err:
            engine.close()
        self.assertEqual(err.exception.code, "cleanup_failed")
        scratch.cleanup.assert_called_once()
        owner.__exit__.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "Live supervisor is Windows-only")
    def test_unexpected_context_stops_before_any_warmup(self):
        with tempfile.TemporaryDirectory() as folder:
            state = {"context": 2048}
            with server(Path(folder) / "sample.gguf", state) as port, \
                    mock_engine(folder, port, CPU_LOG) as (engine, owned, _):
                with self.assertRaises(b.EngineError) as err:
                    with engine:
                        self.fail("Wrong context should not be allowed to measure.")
                self.assertEqual(err.exception.code, "model_unverified")
                self.assertEqual(state["calls"], [])
                owned.terminate.assert_called_once()

    def test_missing_or_cached_timings_and_truncated_context_not_results(self):
        for final, expected in (
            ({}, "cache_unverified"),
            ({"timings": stats(cache=1)}, "cache_unverified"),
            ({"timings": stats(n=255)}, "timing_unverified"),
            ({"timings": stats(), "truncated": True}, "context_truncated"),
        ):
            with self.subTest(expected=expected), self.assertRaises(b.EngineError) as err:
                b._validated_timings(final, 128, False)
            self.assertEqual(err.exception.code, expected)
        self.assertEqual(b._startup_failure("ze_result_error_out_of_device_memory").code, "out_of_memory")
        self.assertEqual(b._startup_failure("unknown model architecture").code, "unsupported")

    def test_http_timeout_is_bounded_and_other_routes_are_rejected(self):
        with self.assertRaises(b.EngineError) as err:
            with b._local_response(38111, "", "POST", "https://not-allowed.invalid/"):
                self.fail("External route unexpectedly accepted.")
        self.assertEqual(err.exception.code, "invalid_request")
        with server(Path("not-used.gguf"), {"delay": 0.2}) as port:
            with self.assertRaises(b.EngineError) as err:
                with b._local_response(port, "synthetic-loopback-key", "GET", "/props", timeout=.03):
                    self.fail("Request should have timed out.")
            self.assertEqual(err.exception.code, "timeout")

    @unittest.skipUnless(sys.platform == "win32", "Named engine lock is Windows-specific")
    def test_concurrent_local_engine_lock_is_rejected(self):
        mutex = "Local\\SiliconHandoffWarmBenchmarkTest-" + uuid.uuid4().hex
        with patch.object(b, "_ENGINE_MUTEX_NAME", mutex), b._single_engine(), self.assertRaises(b.EngineError) as err:
            with b._single_engine():
                self.fail("Only one benchmark process can claim a session lock.")
        self.assertEqual(err.exception.code, "busy")


if __name__ == "__main__":
    unittest.main()
