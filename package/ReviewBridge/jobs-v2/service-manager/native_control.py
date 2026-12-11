"""Fixed commands for the optional WPF shell. The Python broker remains authoritative."""
from __future__ import annotations

from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import subprocess
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control

_FIELDS = (
    "broker_pid", "model_state", "model", "opencode", "active", "available_gib",
    "idle_mode", "requested_seconds", "cap_minutes", "idle_seconds", "idle_for_seconds",
)
_COMMANDS = ("status", "start", "stop", "restart", "open", "web", "release", "save")


_APEX_MARKER = "apex-local-ai"
_expected_service = getattr(control.C, "MARKER", None)


@contextmanager
def idle_bridge():
    """Don't interrupt a local review between model requests."""
    if _expected_service != _APEX_MARKER:
        yield
        return
    import msvcrt
    try:
        # This is the same byte locked by the installed bridge runner.
        stream = (control.C.JOBS / "active.lock").open("r+b")
    except OSError:
        raise control.ServiceError("Could not verify that the local review bridge is idle.") from None
    with stream:
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise control.ServiceError("A local review is running. Wait for it before changing services.") from None
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def existing_control_key():
    # Do not create a key for a passive status request or a browser launch.
    try:
        with (control.C.HOME / "broker-token.txt").open("r", encoding="ascii") as stream:
            key = stream.read(128).strip()
    except (OSError, UnicodeError):
        raise control.ServiceError("Could not verify the local service. No existing control key.") from None
    if re.fullmatch(r"[A-Za-z0-9_-]{48}", key) is None:
        raise control.ServiceError("The existing local control key was invalid.")
    return key


def read_status():
    if not control.C.listen(control.C.PORT):
        return {}
    code, status = control.C.local_request(control.C.PORT, "/_local/status", key=existing_control_key())
    if (code != 200 or not isinstance(status, dict) or
            status.get("service") != _expected_service or status.get("api") != 1 or
            type(status.get("broker_pid")) is not int or status["broker_pid"] <= 0):
        raise control.ServiceError("Could not verify the local service identity.")
    return {k: status[k] for k in _FIELDS if k in status}


def open_web_ui():
    status = read_status()
    if status.get("opencode") != "running":
        raise control.ServiceError("Start the local services to use OpenCode.")
    try:
        # Use the runtime's own listener, process and authentication check.
        # Lazy import keeps status available with older control-helper layouts.
        from service import verified_managed_web
    except ImportError:
        raise control.ServiceError("This runtime does not support verified Web UI launch.") from None
    if verified_managed_web(existing_control_key()) is None:
        raise control.ServiceError("Could not verify the local OpenCode server.")
    # The browser gets only this loopback URL, never authentication material.
    os.startfile(f"http://127.0.0.1:{control.C.WEB}/")
    return status


def parse_settings(raw):
    if len(raw) > 4096:
        raise control.ServiceError("The idle settings request was too large.")
    try:
        settings = json.loads(raw)
    except (ValueError, RecursionError):
        raise control.ServiceError("Invalid idle settings request.") from None
    if (not isinstance(settings, dict) or
            set(settings) != {"mode", "seconds", "minutes_max", "expected_broker_pid"} or
            settings["mode"] not in ("adaptive", "fixed") or
            any(type(settings[key]) is not int for key in ("seconds", "minutes_max", "expected_broker_pid")) or
            not 60 <= settings["seconds"] <= 1800 or not 2 <= settings["minutes_max"] <= 30 or
            settings["expected_broker_pid"] <= 0):
        raise control.ServiceError("Invalid idle settings. Use 60–1800 seconds and 2–30 maximum minutes.")
    return settings


def execute(command, raw=b""):
    if command == "status":
        return read_status()
    if command == "start":
        control.start_all()
    elif command in ("stop", "restart", "release"):
        with idle_bridge():
            before = read_status()
            if before.get("active", 0) or before.get("model_state") == "starting":
                raise control.ServiceError("Bonsai is handling a live request. Wait for it to finish.")
            if command == "release" and before:
                control.require("/_local/model/unload")
                if before.get("model_state") == "borrowed":
                    return dict(read_status(), message="The model belongs to another session and was not stopped.")
            elif command in ("stop", "restart"):
                control.stop_all()
                if command == "restart":
                    control.start_all()
    elif command == "open":
        control.open_terminal()
    elif command == "web":
        return open_web_ui()
    elif command == "save":
        settings = parse_settings(raw)
        owner = settings["expected_broker_pid"]
        if read_status().get("broker_pid") != owner:
            raise control.ServiceError("The local service changed before saving. Review the settings and try again.")
        if _expected_service == _APEX_MARKER:
            # The installed Apex broker predates the atomic owner field. Keep
            # its schema, then verify the authenticated acknowledgement and owner.
            settings.pop("expected_broker_pid")
            saved = control.require("/_local/settings", settings)
            after = read_status()
            if (not isinstance(saved, dict) or saved.get("broker_pid") != owner or
                    after.get("broker_pid") != owner or
                    (after.get("idle_mode"), after.get("requested_seconds"), after.get("cap_minutes")) !=
                    (settings["mode"], settings["seconds"], settings["minutes_max"]) or
                    saved.get("message") == "Could not save timing preferences."):
                raise control.ServiceError("Could not verify the saved settings. Check the panel before retrying.")
            return after
        # Newer brokers check expected_broker_pid atomically as part of the write.
        control.require("/_local/settings", settings)
    else:
        raise control.ServiceError("Unknown control command.")
    return read_status()


def reply(command, settings):
    try:
        if not isinstance(command, str) or command not in _COMMANDS:
            raise control.ServiceError("Unknown control command.")
        if (command == "save") != (settings is not None):
            raise control.ServiceError("Missing or unexpected settings.")
        raw = json.dumps(settings).encode("ascii") if settings is not None else b""
        return execute(command, raw)
    except (control.ServiceError, OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
        return {"error": str(exc) if isinstance(exc, control.ServiceError) else "The local operation failed."}


def serve(input_stream, output_stream):
    """Process one private JSON line per request; keep ownership cache in-process."""
    while True:
        line = input_stream.readline(4097)
        if not line:
            return
        if len(line) > 4096 or not line.endswith(b"\n"):
            print(json.dumps({"error": "Invalid or oversized control request."}), file=output_stream, flush=True)
            return
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            request = None
        response = (reply(request["command"], request["settings"]) if isinstance(request, dict) and
                    set(request) == {"command", "settings"} else {"error": "Invalid control request."})
        print(json.dumps(response), file=output_stream, flush=True)


def main():
    global _expected_service
    if sys.argv[1:] == ["--stdio-apex"]:
        if (getattr(control.C, "MARKER", None) is not None or control.C.PORT != 18082 or
                control.C.HOME.name != "ApexLocalAI"):
            return 2
        _expected_service = _APEX_MARKER
    elif sys.argv[1:] != ["--stdio"] or _expected_service is None:
        return 2
    serve(sys.stdin.buffer, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
