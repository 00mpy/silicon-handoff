"""Read-only local inference benchmark against an owned Windows llama-server.

The dedicated process starts once per model/profile, runs an unmeasured warm-up,
then measures fresh-prompt completions. Never use production broker ports or
publish the returned answer, server logs, model path, or any credentials.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import perf_counter, sleep


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
_DEVICE = re.compile(r"(?:SYCL|Vulkan)[0-9]{1,2}\Z", re.IGNORECASE)
_OFFLOAD = re.compile(r"\boffloaded\s+(\d+)/(\d+)\s+layers to GPU", re.IGNORECASE)
_USED = re.compile(r"\bllama_prepare_model_devices:\s+using device\s+(\S+)\s+\((.*)", re.IGNORECASE)
_CPU_BUFFER = re.compile(r"\bCPU(?:_Mapped|_Repack)?\s+model buffer size", re.IGNORECASE)
_MTP = re.compile(r"speculative decoding enabled:\s*[^\r\n]*\bdraft-mtp\b", re.IGNORECASE)
_BUILD = re.compile(r"(?:b|build:?\s*)?\d{1,9}\s*[-(]\s*[0-9a-f]{7,40}\)?\Z", re.IGNORECASE)
_PROCESS_LOCK = threading.Lock()
_ENGINE_MUTEX_NAME = "Local\\SiliconHandoffWarmBenchmarkV1"
_JSON_MAX = 4 * 1024 * 1024
_SSE_MAX = 8 * 1024 * 1024
_PROMPT_MAX = 1024 * 1024
_LOG_EDGE_BYTES = 1024 * 1024
_PLACEMENT_MARKERS = (_USED, _OFFLOAD, _CPU_BUFFER, _MTP)
_LIVE = {"GET": {"/health", "/props"}, "POST": {"/apply-template", "/completion"}}


class EngineError(RuntimeError):
    """Controlled failure code. The message contains no server or model data."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class EngineConfig:
    executable: Path
    model: Path
    model_id: str
    device: str = "arc"
    gpu_device: str = "SYCL0"
    gpu_layers: int | None = None
    context: int = 4096
    threads: int = 8
    threads_batch: int | None = None
    mtp: bool = False
    mtp_draft_max: int = 2
    env: Mapping[str, str] | None = None
    startup_timeout: float = 240
    request_timeout: float = 300


def _range_int(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def _bounded_float(value, lower, upper):
    return type(value) in (int, float) and math.isfinite(value) and lower <= value <= upper


def _check_config(config: EngineConfig):
    if not isinstance(config.model_id, str) or not _ID.fullmatch(config.model_id):
        raise EngineError("invalid_config", "Use a short machine-readable model ID.")
    if config.device not in ("cpu", "arc", "mixed"):
        raise EngineError("invalid_config", "Choose CPU, Intel Arc, or mixed offload.")
    if config.device != "cpu" and (
        not isinstance(config.gpu_device, str) or not _DEVICE.fullmatch(config.gpu_device)
    ):
        raise EngineError("invalid_config", "Specify one SYCL or Vulkan device name.")
    if (config.device == "mixed" and not _range_int(config.gpu_layers, 1, 127)) or (
        config.device != "mixed" and config.gpu_layers is not None
    ):
        raise EngineError("invalid_config", "Set a positive partial layer count only for mixed offload.")
    if not (
        _range_int(config.context, 256, 131072)
        and _range_int(config.threads, 1, 128)
        and (config.threads_batch is None or _range_int(config.threads_batch, 1, 128))
        and type(config.mtp) is bool
        and _range_int(config.mtp_draft_max, 1, 16)
        and _bounded_float(config.startup_timeout, 1, 1800)
        and _bounded_float(config.request_timeout, 1, 1800)
    ):
        raise EngineError("invalid_config", "Invalid context, threads, MTP depth, or time limit.")


def _child_env(overrides: Mapping[str, str] | None):
    env = dict(os.environ)
    if overrides:
        env.update(overrides)
    # llama.cpp environment options can enable routing, downloads, tools, API
    # endpoints and logging. The benchmark owns these options, not the shell.
    return {
        key: value for key, value in env.items()
        if not key.upper().startswith(("LLAMA_", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"))
    }


def _server_argv(config: EngineConfig, exe: Path, model: Path, port: int, key_file: Path):
    device = "none" if config.device == "cpu" else config.gpu_device
    layers = "0" if config.device == "cpu" else "all" if config.device == "arc" else str(config.gpu_layers)
    args = [
        str(exe), "--model", str(model), "--alias", config.model_id,
        "--host", "127.0.0.1", "--port", str(port),
        "--api-key-file", str(key_file), "--no-webui", "--no-agent", "--offline",
        # Core GGML info is mapped to TRACE by the pinned engine's common log
        # callback. At the default verbosity 3, placement never reaches the sink.
        "--log-verbosity", "4", "--log-file", str(key_file.with_name("engine.log")),
        "--cors-origins", "localhost", "--no-cors-credentials",
        "--no-cache-prompt", "--no-slots", "--jinja", "--parallel", "1",
        "--sleep-idle-seconds", "-1", "--ctx-size", str(config.context),
        "--threads", str(config.threads), "--threads-batch", str(config.threads_batch or config.threads),
        "--device", device, "--n-gpu-layers", layers, "--fit", "off",
        "--spec-type", "draft-mtp" if config.mtp else "none",
    ]
    if config.device == "cpu":
        args += ["--no-op-offload", "--no-kv-offload"]
    if config.mtp:
        args += ["--spec-draft-device", device, "--spec-draft-n-max", str(config.mtp_draft_max)]
    return args


def _verified_device(config: EngineConfig, logs: str):
    layers = [(int(n), int(total)) for n, total in _OFFLOAD.findall(logs)]
    # First entry is the target model; a speculative context can have separate
    # layer counts. Never use a later auxiliary result to "pass" the target.
    count, total = layers[0] if layers else (0, None)
    devices = _USED.findall(logs)
    if config.device == "cpu":
        if any(n for n, _ in layers) or devices or not _CPU_BUFFER.search(logs):
            raise EngineError("device_unverified", "CPU-only execution was not established by the engine.")
        return count, total, None
    if total is None or total < 1 or not devices or any(
        d.lower() != config.gpu_device.lower() or not re.search(r"\bIntel\b", name, re.IGNORECASE)
        for d, name in devices
    ):
        raise EngineError("device_unverified", "The selected Intel GPU and offloaded layers were not established.")
    if config.device == "arc" and count != total:
        raise EngineError("device_unverified", "The GPU profile did not offload every target layer.")
    if config.device == "mixed" and (count != config.gpu_layers or not 0 < count < total):
        raise EngineError("device_unverified", "The mixed profile did not match the partial layer count.")
    return count, total, config.gpu_device


def _startup_failure(logs: str):
    if re.search(r"out of (?:device |host )?memory|out_of_(?:device|host)_memory|bad_alloc"
                 r"|ZE_RESULT_ERROR_OUT_OF_(?:HOST|DEVICE)_MEMORY", logs, re.IGNORECASE):
        return EngineError("out_of_memory", "Engine reported insufficient memory for this profile.")
    if re.search(r"unknown (?:model )?architecture|unsupported (?:model|architecture|tensor)"
                 r"|invalid argument:|unknown argument|unrecognized option", logs, re.IGNORECASE):
        return EngineError("unsupported", "This engine rejected a required model or profile option.")
    if re.search(r"bind.*(?:failed|in use)|address already in use", logs, re.IGNORECASE):
        return EngineError("bind_failed", "The private benchmark port could not be bound.")
    return EngineError("startup_failed", "The owned engine exited before readiness; no timing was recorded.")


def _port():
    # The API key and verified /props protect against unrelated listeners in
    # the small interval between giving up this socket and starting the child.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def _single_engine():
    if sys.platform != "win32":
        raise EngineError("unsupported_host", "Live model profiling requires native Windows.")
    if not _PROCESS_LOCK.acquire(blocking=False):
        raise EngineError("busy", "A benchmark engine is already active.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait.restype = wintypes.DWORD
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    release = kernel.ReleaseMutex
    release.argtypes = [wintypes.HANDLE]
    release.restype = wintypes.BOOL
    handle, owned = None, False
    try:
        handle = create(None, False, _ENGINE_MUTEX_NAME)
        if not handle:
            raise EngineError("isolation_failed", "Could not acquire the benchmark process lock.")
        state = wait(handle, 0)
        owned = state in (0, 0x80)
        if not owned:
            raise EngineError("busy", "Another benchmark engine is active or the lock is unavailable.")
        if state == 0x80:
            raise EngineError("isolation_failed", "A previous benchmark abandoned its process lock. Check that it stopped.")
        yield
    finally:
        if owned:
            release(handle)
        if handle:
            close(handle)
        _PROCESS_LOCK.release()


@contextmanager
def _local_response(port, key, method, route, *, body=None, timeout=5):
    if route not in _LIVE.get(method, ()) or not _range_int(port, 1024, 65535):
        raise EngineError("invalid_request", "Only explicit benchmark loopback routes are allowed.")
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    expired = threading.Event()
    response = timer = None
    payload = json.dumps(body, ensure_ascii=True, allow_nan=False).encode("utf-8") if body is not None else None
    if payload is not None and len(payload) > _SSE_MAX:
        raise EngineError("invalid_request", "Benchmark request is too large.")
    deadline = perf_counter() + timeout
    try:
        connection.connect()
        sock = connection.sock

        def expire():
            expired.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(max(0, deadline - perf_counter()), expire)
        timer.daemon = True
        timer.start()
        headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, route, body=payload, headers=headers)
        response = connection.getresponse()
        yield response
        if expired.is_set():
            raise EngineError("timeout", "The loopback request exceeded its time budget.")
    except EngineError:
        if expired.is_set():
            raise EngineError("timeout", "The loopback request exceeded its time budget.") from None
        raise
    except (OSError, HTTPException) as exc:
        if isinstance(exc, TimeoutError) or expired.is_set():
            raise EngineError("timeout", "The loopback request exceeded its time budget.") from None
        raise EngineError("transport_failed", "The owned engine did not complete the loopback request.") from None
    finally:
        if timer is not None:
            timer.cancel()
        if response is not None:
            response.close()
        connection.close()


def _json_object(data):
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError, RecursionError):
        raise EngineError("protocol_failed", "The engine returned an invalid JSON result.") from None
    if not isinstance(value, dict):
        raise EngineError("protocol_failed", "The engine did not return a result object.")
    return value


def _decode_sse(response, started: float):
    final, fragments, first, length = None, [], None, 0
    if "text/event-stream" not in (response.getheader("Content-Type") or "").lower():
        raise EngineError("protocol_failed", "The engine did not return a streaming completion.")
    for line in iter(lambda: response.readline(_JSON_MAX + 1), b""):
        length += len(line)
        if len(line) > _JSON_MAX or length > _SSE_MAX:
            raise EngineError("protocol_failed", "The engine response exceeded its bounded size.")
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        entry = _json_object(data)
        if "error" in entry:
            error = entry["error"]
            message = error.get("message", "") if isinstance(error, dict) else ""
            if isinstance(message, str) and re.search(r"out of .{0,12}memory|bad_alloc", message, re.I):
                raise EngineError("out_of_memory", "Engine reported insufficient memory during generation.")
            raise EngineError("generation_failed", "The engine rejected the benchmark request.")
        value = entry.get("content")
        if entry.get("stop") is True:
            final = entry
            if not fragments and value and isinstance(value, str):
                fragments.append(value)
            break
        if value and isinstance(value, str):
            if first is None:
                first = perf_counter() - started
            fragments.append(value)
    if final is None:
        raise EngineError("protocol_failed", "The generation stream ended without final timings.")
    return final, "".join(fragments), first


def _validated_timings(final, max_tokens, mtp):
    timings = final.get("timings")
    if final.get("truncated") is True:
        raise EngineError("context_truncated", "The requested context did not fit this benchmark prompt.")
    if not isinstance(timings, dict) or not _range_int(timings.get("cache_n"), 0, 0):
        raise EngineError("cache_unverified", "The engine did not prove that this request evaluated a fresh prompt.")
    if (not _range_int(timings.get("prompt_n"), 1, 131072)
            or not _range_int(timings.get("predicted_n"), 1, max_tokens)):
        raise EngineError("timing_unverified", "The engine did not report valid prompt and generation token counts.")
    metrics = {name: timings[name] for name in ("cache_n", "prompt_n", "predicted_n")}
    for name in ("prompt_ms", "prompt_per_second", "predicted_ms", "predicted_per_second"):
        value = timings.get(name)
        if not _bounded_float(value, 0, 1e12) or value == 0:
            raise EngineError("timing_unverified", "The engine reported a missing or invalid timing.")
        metrics[name] = value
    draft = timings.get("draft_n")
    accepted = timings.get("draft_n_accepted")
    if mtp:
        if not _range_int(draft, 0, max_tokens * 32) or not _range_int(accepted, 0, draft):
            raise EngineError("mtp_unverified", "The engine did not return valid MTP draft and acceptance counters.")
        if draft == 0:
            raise EngineError("mtp_unverified", "No draft tokens were observed for the MTP trial.")
        metrics.update(draft_n=draft, draft_n_accepted=accepted)
    elif (draft not in (None, 0)) or (accepted not in (None, 0)):
        raise EngineError("mtp_unverified", "The non-MTP run unexpectedly drafted tokens.")
    return metrics


class WarmEngine:
    """Own an isolated process for one serial model/profile. No reuse of Apex."""

    def __init__(self, config: EngineConfig):
        _check_config(config)
        self.config = config
        self._owner = None
        self._process = None
        self._scratch = None
        self._logs = deque(maxlen=512)
        self._pipe_placement = []
        self._logs_guard = threading.Lock()
        self._log_file = None
        self._reader = None
        self._warmed = False
        self._running = threading.Lock()
        self._key = ""
        self._port = 0
        self._engine_build = None
        self._engine_hash = ""
        self._model_size = 0
        self._placement = (0, None, None)

    def _json(self, method, route, body=None, timeout=5):
        with _local_response(self._port, self._key, method, route, body=body, timeout=timeout) as response:
            if response.status != 200:
                raise EngineError("http_" + str(response.status), "The engine rejected a benchmark endpoint request.")
            data = response.read(_JSON_MAX + 1)
        if len(data) > _JSON_MAX:
            raise EngineError("protocol_failed", "The engine response exceeded its bounded size.")
        return _json_object(data)

    def _capture_logs(self, stream):
        with stream:
            while line := stream.readline(16384):
                decoded = line.decode("utf-8", errors="replace")
                with self._logs_guard:
                    self._logs.append(decoded)
                    # Preserve the first target-model events even if a noisy
                    # backend fills the ordinary rolling diagnostic tail.
                    if len(self._pipe_placement) < 64 and any(p.search(decoded) for p in _PLACEMENT_MARKERS):
                        self._pipe_placement.append(decoded)

    def _file_log_parts(self):
        if self._log_file is None:
            return "", ""
        try:
            with self._log_file.open("rb") as handle:
                head = handle.read(_LOG_EDGE_BYTES)
                end = handle.seek(0, os.SEEK_END)
                if end > len(head):
                    start = max(len(head), end - _LOG_EDGE_BYTES)
                    handle.seek(start)
                    tail = handle.read(_LOG_EDGE_BYTES)
                    # Never synthesize a matching line at a clipped boundary.
                    if start > len(head) or not head.endswith(b"\n"):
                        tail = tail.partition(b"\n")[2]
                    head = head.rpartition(b"\n")[0]
                else:
                    tail = b""
            return head.decode("utf-8", errors="replace"), tail.decode("utf-8", errors="replace")
        except OSError:
            # The private engine file may not exist or be readable until its
            # logging thread opens it. The independently piped records remain.
            return "", ""

    def _log_snapshot(self):
        head, tail = self._file_log_parts()
        with self._logs_guard:
            pipe = tuple(self._pipe_placement) + tuple(self._logs)
        # Prefer early file/captured placement to later supplementary draft
        # output. Do not double-count entries mirrored to both sinks.
        lines = (*head.splitlines(), *pipe, *tail.splitlines())
        return "\n".join(dict.fromkeys(line.rstrip("\r\n") for line in lines))

    def _files(self):
        try:
            exe = Path(self.config.executable).resolve(strict=True)
            model = Path(self.config.model).resolve(strict=True)
            if exe.name.lower() != "llama-server.exe" or model.suffix.lower() != ".gguf":
                raise OSError()
            if not re.fullmatch(r"[a-zA-Z]:", exe.drive) or not re.fullmatch(r"[a-zA-Z]:", model.drive):
                raise OSError()
            with model.open("rb") as handle:
                if handle.read(4) != b"GGUF":
                    raise OSError()
            with exe.open("rb") as handle:
                if handle.read(2) != b"MZ":
                    raise OSError()
                handle.seek(0)
                self._engine_hash = hashlib.file_digest(handle, "sha256").hexdigest()
            self._model_size = model.stat().st_size
            return exe, model
        except (TypeError, ValueError, OSError):
            raise EngineError("file_unavailable", "Supply an explicit local Windows llama-server.exe and GGUF weights.") from None

    def _prove_ready(self, model):
        deadline = perf_counter() + self.config.startup_timeout
        while perf_counter() < deadline:
            if self._process.poll() is not None:
                self._reader.join(timeout=1)
                raise _startup_failure(self._log_snapshot())
            try:
                props = self._json("GET", "/props", timeout=min(2, max(.05, deadline - perf_counter())))
            except EngineError as error:
                if error.code not in {"http_503", "timeout", "transport_failed"}:
                    raise
                sleep(.2)
                continue
            actual = props.get("model_path")
            try:
                match = isinstance(actual, str) and model.samefile(actual)
            except OSError:
                match = False
            settings = props.get("default_generation_settings")
            context = settings.get("n_ctx") if isinstance(settings, dict) else None
            if not match or props.get("total_slots") != 1 or context != self.config.context or props.get("is_sleeping") is True:
                raise EngineError("model_unverified", "The engine did not verify the requested model, exact context and single slot.")
            build = props.get("build_info")
            self._engine_build = build if isinstance(build, str) and _BUILD.fullmatch(build) else None
            # The state is already ready but the pipe reader may be catching up.
            for i in range(10):
                logs = self._log_snapshot()
                try:
                    self._placement = _verified_device(self.config, logs)
                    if self.config.mtp and not _MTP.search(logs):
                        raise EngineError("mtp_unverified", "The engine did not report an active draft-MTP implementation.")
                    break
                except EngineError:
                    if i == 9:
                        raise
                    sleep(.05)
            return
        raise EngineError("startup_timeout", "The owned model did not become ready within the startup limit.")

    def __enter__(self):
        if self._owner is not None:
            raise EngineError("busy", "This benchmark engine context is already open.")
        owner = _single_engine()
        owner.__enter__()
        self._owner = owner
        try:
            exe, model = self._files()
            with self._logs_guard:
                self._logs.clear()
                self._pipe_placement.clear()
            self._scratch = TemporaryDirectory(prefix="silicon-handoff-warm-engine-")
            key_file = Path(self._scratch.name) / "local.key"
            self._log_file = key_file.with_name("engine.log")
            self._key = secrets.token_urlsafe(32)
            key_file.write_text(self._key + "\n", encoding="ascii")
            self._port = _port()
            try:
                self._process = subprocess.Popen(
                    _server_argv(self.config, exe, model, self._port, key_file),
                    cwd=exe.parent, env=_child_env(self.config.env), shell=False,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except OSError:
                raise EngineError("launch_failed", "The explicit Windows engine could not be launched.") from None
            self._reader = threading.Thread(target=self._capture_logs, args=(self._process.stdout,), daemon=True)
            self._reader.start()
            self._prove_ready(model)
            # Exercise generation as well as model load. The clocked results
            # below never include this request, or reuse its KV cache.
            try:
                final, _, _, _ = self._complete(
                    "Continue this simple sequence of integers: 1, 2, 3, 4, 5,", 16, 0.0, 42, force_length=True
                )
                timings = _validated_timings(final, 16, self.config.mtp)
            except EngineError as error:
                if error.code in ("out_of_memory", "mtp_unverified"):
                    raise
                raise EngineError("warmup_failed", "Unmeasured warm-up did not complete; no trials were run.") from None
            if timings["predicted_n"] != 16:
                raise EngineError("warmup_failed", "Warm-up did not complete the requested decode steps.")
            self._warmed = True
            return self
        except BaseException:
            self.close()
            raise

    def _format_chat(self, prompt, reasoning):
        def render(enabled):
            try:
                result = self._json("POST", "/apply-template", {
                    "messages": [{"role": "user", "content": prompt}],
                    "add_generation_prompt": True, "chat_template_kwargs": {"enable_thinking": enabled},
                }, timeout=min(15, self.config.request_timeout))
            except EngineError:
                raise EngineError("template_unavailable", "This engine could not apply its model chat template. No raw fallback was used.") from None
            content = result.get("prompt")
            if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > _PROMPT_MAX:
                raise EngineError("template_unavailable", "The engine returned no usable template result.")
            return content

        formatted = render(reasoning)
        other = render(not reasoning)
        mode = ("on" if reasoning else "off") + (
            "_template_switch_observed" if formatted != other else "_requested_unverified"
        )
        return formatted, mode

    def _complete(self, prompt, max_tokens, temperature, seed, *, force_length=False):
        payload = {
            "prompt": prompt, "n_predict": max_tokens, "temperature": temperature, "seed": seed,
            "stream": True, "cache_prompt": False, "ignore_eos": force_length,
        }
        started = perf_counter()
        with _local_response(
            self._port, self._key, "POST", "/completion", body=payload, timeout=self.config.request_timeout,
        ) as response:
            if response.status != 200:
                if response.status == 400:
                    raise EngineError("generation_rejected", "The profile or prompt was not accepted by the engine.")
                raise EngineError("generation_failed", "The owned engine returned a generation error.")
            final, answer, ttft = _decode_sse(response, started)
        return final, answer, ttft, perf_counter() - started

    def measure(
        self, *, case_id: str, prompt: str, repetition: int, max_tokens: int = 128,
        temperature: float = 0.0, seed: int = 42, chat_template: bool = True, reasoning: bool = False,
    ):
        if not (
            isinstance(case_id, str) and _ID.fullmatch(case_id)
            and isinstance(prompt, str) and prompt.strip() and len(prompt.encode("utf-8")) <= _PROMPT_MAX
            and _range_int(repetition, 1, 1000) and _range_int(max_tokens, 1, self.config.context - 1)
            and _bounded_float(temperature, 0, 5) and _range_int(seed, 0, 4294967294)
            and type(chat_template) is bool and type(reasoning) is bool
        ):
            raise EngineError("invalid_request", "Invalid benchmark case, prompt, repetition, or sampling settings.")
        if not self._running.acquire(blocking=False):
            raise EngineError("busy", "Cases must run sequentially within each warm engine.")
        try:
            if not self._warmed or self._process.poll() is not None:
                raise EngineError("not_warm", "Open the warm engine context before measuring.")
            prompt_mode, reasoning_mode = "raw_reconstruction", "not_set_raw_prompt"
            if chat_template:
                prompt, reasoning_mode = self._format_chat(prompt, reasoning)
                prompt_mode = "model_chat_template"
            final, answer, ttft, elapsed = self._complete(prompt, max_tokens, temperature, seed)
            timings = _validated_timings(final, max_tokens, self.config.mtp)
            count, total, backend = self._placement
            stop_type = final.get("stop_type")
            return {
                "schema": "silicon-handoff.warm-engine.v1", "status": "ok",
                "case_id": case_id, "model_id": self.config.model_id, "repetition": repetition,
                "device_requested": self.config.device, "device_verified": True,
                "gpu_layers_offloaded": count, "gpu_layers_total": total, "gpu_backend": backend,
                "context": self.config.context, "threads": self.config.threads,
                "threads_batch": self.config.threads_batch or self.config.threads,
                "max_tokens": max_tokens, "temperature": temperature, "seed": seed,
                "mtp_requested": self.config.mtp, "mtp_verified": self.config.mtp,
                "mtp_draft_max": self.config.mtp_draft_max if self.config.mtp else None,
                "warm_state": "model_loaded_and_warmed", "cache_policy": "fresh_prompt",
                "prompt_mode": prompt_mode, "reasoning_mode": reasoning_mode,
                "wall_seconds": elapsed, "ttft_seconds": ttft, "timings": timings,
                "engine_build": self._engine_build, "engine_sha256": self._engine_hash,
                "model_bytes": self._model_size,
                "stop_type": stop_type if stop_type in ("eos", "limit", "word") else "other",
            }, answer
        finally:
            self._running.release()

    def close(self):
        self._warmed = False
        process, self._process = self._process, None
        reader, self._reader = self._reader, None
        scratch, self._scratch = self._scratch, None
        owner, self._owner = self._owner, None
        self._key = ""
        self._log_file = None
        try:
            if process is not None:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except OSError:
                        if process.poll() is None:
                            process.kill()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                if reader is not None:
                    reader.join(timeout=2)
                elif process.stdout is not None:
                    process.stdout.close()
        except (OSError, subprocess.TimeoutExpired):
            raise EngineError("cleanup_failed", "Could not confirm that the owned engine stopped. Stop the benchmark suite.") from None
        finally:
            try:
                if scratch is not None:
                    scratch.cleanup()
            except OSError:
                raise EngineError("cleanup_failed", "The private benchmark scratch directory could not be removed.") from None
            finally:
                if owner is not None:
                    owner.__exit__(None, None, None)

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def append_result(path: Path, row: Mapping) -> None:
    """Append an already sanitised row to a private JSONL checkpoint."""
    with Path(path).open("a", encoding="utf-8", newline="\n") as handle:
        line = json.dumps(dict(row), ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
