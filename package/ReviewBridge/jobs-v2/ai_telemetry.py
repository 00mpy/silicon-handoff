"""Best-effort, local-only inference telemetry. Never persist payloads, paths or credentials."""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import time
import uuid

MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
SOURCES = {"broker", "benchmark", "bridge", "npu"}
RATES = ("prompt_per_second", "predicted_per_second")


def telemetry_dir():
    local = os.environ.get("LOCALAPPDATA")
    if os.name != "nt" or not local or not re.match(r"^[A-Za-z]:[\\/]", local):
        return None
    root = Path(local) / "SiliconHandoff" / "control-telemetry"
    try:
        # Don't direct observations to tunnels, junctions or alternate roots.
        if root.resolve() != root:
            return None
    except (OSError, RuntimeError):
        return None
    return root


def rates_from(value):
    if not isinstance(value, dict) or not isinstance(value.get("timings"), dict):
        return {}
    out = {}
    for key, count_key in zip(RATES, ("prompt_n", "predicted_n")):
        count = value["timings"].get(count_key)
        rate = value["timings"].get(key)
        if (type(count) is int and 0 < count <= 10_000_000 and
                type(rate) in (int, float) and 0 < rate <= 1_000_000 and math.isfinite(rate)):
            out[key] = round(rate, 2)
    return out


def decode_metrics(data):
    try:
        value = json.loads(data)
        return (rates_from(value) if isinstance(value, dict) and
                "error" not in value and value.get("truncated") is not True else {})
    except (ValueError, UnicodeError, RecursionError):
        return {}


class StreamMetrics:
    """Bounded observer; the proxy still writes every upstream byte unchanged."""
    MAX_LINE = 64 * 1024

    def __init__(self, track):
        self.track = track
        self.partial = b""
        self.skip = False
        self.done = False
        self.final = False
        self.failed = False

    def feed(self, chunk):
        for index, part in enumerate(chunk.split(b"\n")):
            if index and not self.skip and self.partial.startswith(b"data:"):
                data = self.partial[5:].strip()
                if data == b"[DONE]":
                    self.done = True
                elif data.startswith(b"{"):
                    try:
                        value = json.loads(data)
                    except (ValueError, UnicodeError, RecursionError):
                        value = None
                    if isinstance(value, dict):
                        if "error" in value:
                            self.failed = True
                        if value.get("truncated") is True:
                            self.failed = True
                        choices = value.get("choices")
                        self.final |= value.get("stop") is True or (
                            isinstance(choices, list) and any(
                                isinstance(c, dict) and isinstance(c.get("finish_reason"), str)
                                for c in choices))
                        self.track.observe(value)
            if index:
                self.partial, self.skip = b"", False
            if not self.skip:
                if len(self.partial) + len(part) <= self.MAX_LINE:
                    self.partial += part
                else:
                    self.partial, self.skip = b"", True


class Observation:
    def __init__(self, source, model=None, *, directory=None):
        self.root = telemetry_dir() if directory is None else directory
        self.stem = f"{source}-{os.getpid()}-{uuid.uuid4().hex}"
        self.row = {"schema": 1, "source": source, "pid": os.getpid(), "engine_pid": None,
                    "model": model if isinstance(model, str) and MODEL_ID.fullmatch(model) else None,
                    "state": "ingest", "device": None, "rates": {}, "started": time.time()}
        self.last_write = -float("inf")

    def _write(self, filename):
        if self.root is None:
            return
        try:
            self.root.mkdir(exist_ok=True, parents=True)
            if self.root.resolve() != self.root:
                return
            path = self.root / filename
            tmp = self.root / (self.stem + ".tmp")
            try:
                with tmp.open("w", encoding="ascii") as stream:
                    json.dump(self.row | {"updated": time.time()}, stream, allow_nan=False)
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        except (OSError, RuntimeError):
            pass

    def phase(self, state, *, engine_pid=None, device=None):
        assert state in {"loading", "ingest", "generating", "ranking"}
        self.row["state"] = state
        if type(engine_pid) is int and engine_pid > 0:
            self.row["engine_pid"] = engine_pid
        if device in {"cpu", "gpu", "mixed", "npu"}:
            self.row["device"] = device
        self._write(self.stem + ".json")

    def observe(self, value):
        self.record(rates_from(value))

    def record(self, rates):
        if not rates:
            return
        self.row["rates"].update(rates)
        if "predicted_per_second" in rates:
            self.row["state"] = "generating"
        now = time.monotonic()
        if now - self.last_write >= .75:
            self._write(self.stem + ".json")
            self.last_write = now

    def finish(self):
        if self.row["rates"] or self.row["device"] == "npu":
            self.row["state"] = "complete"
            self._write("last-" + self.row["source"] + ".json")

    def close(self):
        if self.root is not None:
            try:
                if self.root.resolve() == self.root:
                    (self.root / (self.stem + ".json")).unlink(missing_ok=True)
            except (OSError, RuntimeError):
                pass


@contextmanager
def observe(source, model=None, *, phase="ingest", engine_pid=None, device=None):
    assert source in SOURCES
    item = Observation(source, model)
    item.phase(phase, engine_pid=engine_pid, device=device)
    try:
        yield item
    finally:
        item.close()
