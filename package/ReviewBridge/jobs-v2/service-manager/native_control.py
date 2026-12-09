"""Fixed commands for the optional WPF shell. The Python broker remains authoritative."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import subprocess
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control

_FIELDS = (
    "broker_pid", "model_state", "opencode", "active", "available_gib",
    "idle_mode", "requested_seconds", "cap_minutes", "idle_seconds", "idle_for_seconds",
)
_COMMANDS = ("status", "start", "stop", "restart", "open", "release", "save")


def read_status():
    # Do not create a token or start anything for a passive status request.
    if not control.C.listen(control.C.PORT):
        return {}
    try:
        with (control.C.HOME / "broker-token.txt").open("r", encoding="ascii") as stream:
            key = stream.read(128).strip()
    except (OSError, UnicodeError):
        raise control.ServiceError("Could not verify the local service. No existing control key.") from None
    if re.fullmatch(r"[A-Za-z0-9_-]{48}", key) is None:
        raise control.ServiceError("The existing local control key was invalid.")
    code, status = control.C.local_request(control.C.PORT, "/_local/status", key=key)
    if (code != 200 or not isinstance(status, dict) or
            status.get("service") != control.C.MARKER or status.get("api") != 1 or
            type(status.get("broker_pid")) is not int or status["broker_pid"] <= 0):
        raise control.ServiceError("Could not verify the local service identity.")
    return {k: status[k] for k in _FIELDS if k in status}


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
    elif command == "stop":
        control.stop_all()
    elif command == "restart":
        control.stop_all()
        control.start_all()
    elif command == "open":
        control.open_terminal()
    elif command == "release":
        if read_status():
            control.require("/_local/model/unload")
    elif command == "save":
        settings = parse_settings(raw)
        if read_status().get("broker_pid") != settings["expected_broker_pid"]:
            raise control.ServiceError("The local service changed before saving. Review the settings and try again.")
        # The broker checks expected_broker_pid again as part of the write.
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
    if sys.argv[1:] != ["--stdio"]:
        return 2
    serve(sys.stdin.buffer, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
