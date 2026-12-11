"""Inventory a trusted local GGUF directory and explain a proposed route.

No launch, download, provider configuration, request, or runtime change.
A matching checksum establishes file identity, not inference compatibility.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat


DEFAULT = "bonsai-2.5-27b"
BASELINE_SHA256 = "929560ec9d37cf3cadd4b00cc87b51c570082a628dd830b4692dc0b2ed18dbbe"
GGUF_V3 = b"GGUF\x03\x00\x00\x00"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
EFFORTS = ("auto", "off", "low", "medium", "high")
WORKLOAD_EFFORT = {"generate": "low", "interactive": "medium", "review": "medium", "fix": "high"}
THINKING_BUDGET = {"off": 0, "low": 128, "medium": 256, "high": 512}


@dataclass(frozen=True)
class Model:
    alias: str
    filename: str
    bytes: int
    has_mtp_head: bool = False


MODELS = (
    Model(DEFAULT, "Ternary-Bonsai-2.5-27B-PTQ1_0.gguf", 5_993_834_848),
    Model("bonsai-ptq1-mtp", "Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf", 6_232_818_944, True),
    Model("bonsai-q2", "Ternary-Bonsai-2.5-27B-Q2_0.gguf", 7_673_194_848),
    Model("bonsai-q2-mtp", "Ternary-Bonsai-2.5-27B-Q2_0-mtp.gguf", 7_912_178_944, True),
    Model("qwen-iq2-s", "Qwen3.8-27B-UD-IQ2_S.gguf", 8_422_719_488),
    Model("qwen-iq2-xs", "Qwen3.8-27B-UD-IQ2_XS.gguf", 7_625_883_648),
    Model("qwen-iq2-xxs", "Qwen3.8-27B-UD-IQ2_XXS.gguf", 7_206_043_648),
)
BY_ALIAS = {model.alias: model for model in MODELS}
_ALIASES = {"bonsai-ptq1": DEFAULT}
_CHECKSUM = re.compile(r"[0-9a-f]{64}\Z")


def canonical_alias(value):
    """Accept documented aliases only, never a path, filename or URL."""
    if not isinstance(value, str):
        raise ValueError("Use a model alias from the published catalogue.")
    value = value.strip().lower()
    alias = _ALIASES.get(value, value)
    if alias not in BY_ALIAS:
        raise ValueError("Unknown model alias. Use an alias from the published catalogue.")
    return alias


def parse_checksums(entries):
    """A supplied pin is explicit approval to inspect one file, never to load it."""
    pins = {DEFAULT: BASELINE_SHA256}
    supplied = set()
    for entry in entries:
        alias, separator, digest = entry.partition("=")
        if not separator:
            raise ValueError("Use --sha256 alias=64-hex-characters for each optional file.")
        alias = canonical_alias(alias)
        digest = digest.strip().lower()
        if not _CHECKSUM.fullmatch(digest):
            raise ValueError("Supply a complete SHA-256 pin for each optional file.")
        if alias in supplied:
            raise ValueError("Supply only one SHA-256 pin per model alias.")
        if alias == DEFAULT and digest != BASELINE_SHA256:
            raise ValueError("The pinned public Bonsai baseline cannot be overridden.")
        supplied.add(alias)
        pins[alias] = digest
    return pins


def _is_linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def _fixed_windows_drive(root):
    import ctypes

    drive = ctypes.windll.kernel32.GetDriveTypeW
    drive.argtypes = (ctypes.c_wchar_p,)
    drive.restype = ctypes.c_uint
    return bool(re.fullmatch(r"[A-Za-z]:\\", root.anchor) and drive(root.anchor) == 3)


def check_root(root):
    # No resolving link targets: walk the caller-selected location as supplied.
    root = root.absolute()
    if ".." in root.parts:
        raise ValueError("Select a direct model directory without parent traversal.")
    if os.name == "nt" and not _fixed_windows_drive(root):
        raise ValueError("Select a model directory on a fixed local drive.")
    if os.name != "nt" and root.anchor == "//":
        raise ValueError("Select a local model directory.")
    for component in (*reversed(root.parents), root):
        try:
            info = component.lstat()
        except OSError as exc:
            raise ValueError("The local model directory is not available.") from exc
        if _is_linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("The model directory must not pass through a link or reparse point.")
    return root


def _stamp(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_nlink,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _same_path_and_handle(path_stamp, handle_stamp):
    # On supported Windows Python, the final metadata value (st_ctime_ns)
    # can differ between a path lookup and a descriptor for the same file.
    # Compare it within each API, not across APIs.
    return path_stamp[:-1] == handle_stamp[:-1]


def check_file(root, model, expected):
    path = root / model.filename
    try:
        before = path.lstat()
        if _is_linked(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            return "linked-or-not-regular"
        if before.st_size != model.bytes:
            return "wrong-size"
        if expected is None:
            return "checksum-required"
        path_stamp = _stamp(before)
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            handle_stamp = _stamp(opened)
            if not stat.S_ISREG(opened.st_mode) or not _same_path_and_handle(path_stamp, handle_stamp):
                return "changed-during-check"
            if stream.read(len(GGUF_V3)) != GGUF_V3:
                return "wrong-gguf-header"
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if _stamp(os.fstat(stream.fileno())) != handle_stamp:
                return "changed-during-check"
        after = path.lstat()
        if _is_linked(after) or _stamp(after) != path_stamp:
            return "changed-during-check"
        return "verified" if digest == expected else "checksum-mismatch"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"


def inventory(root, pins):
    root = check_root(root)
    return [
        {
            "alias": model.alias,
            "file": model.filename,
            "expected_bytes": model.bytes,
            "state": check_file(root, model, pins.get(model.alias)),
            "has_mtp_head": model.has_mtp_head,
        }
        for model in MODELS
    ]


def propose_route(rows, *, model="auto", workload="review", device="gpu", warm=None, effort="auto"):
    """Propose a route without touching the runtime or discovering its state."""
    if workload not in WORKLOAD_EFFORT or device not in {"gpu", "cpu"} or effort not in EFFORTS:
        raise ValueError("Choose a documented workload, device and reasoning effort.")
    wanted = "auto" if model == "auto" else canonical_alias(model)
    warm = canonical_alias(warm) if warm is not None else None
    verified = {row["alias"] for row in rows if row["state"] == "verified"}
    eligible = verified if device == "gpu" else verified & {DEFAULT}
    if wanted != "auto":
        chosen = wanted
        reason = "explicit-model"
    elif workload in {"generate", "interactive"} and warm in eligible:
        chosen = warm
        reason = "verified-warm-hint"
    else:
        chosen = DEFAULT
        reason = "public-baseline"
    if chosen not in eligible:
        return {
            "state": "unavailable",
            "alias": chosen,
            "reason": "cpu-baseline-only" if device == "cpu" and chosen != DEFAULT else "file-not-verified",
        }
    resolved_effort = WORKLOAD_EFFORT[workload] if effort == "auto" else effort
    return {
        "state": "proposed",
        "alias": chosen,
        "reason": reason,
        "device": device,
        "effort": resolved_effort,
        "thinking_budget_hint": THINKING_BUDGET[resolved_effort],
        "runtime_switch": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="trusted directory containing local GGUF files")
    parser.add_argument("--sha256", action="append", default=[], metavar="ALIAS=HASH")
    parser.add_argument("--model", default="auto", help="model alias or auto")
    parser.add_argument("--workload", choices=tuple(WORKLOAD_EFFORT), default="review")
    parser.add_argument("--device", choices=("gpu", "cpu"), default="gpu")
    parser.add_argument("--warm-model", help="optional alias hint you observed; no service discovery")
    parser.add_argument("--effort", choices=EFFORTS, default="auto")
    args = parser.parse_args(argv)
    try:
        pins = parse_checksums(args.sha256)
        requested = {canonical_alias(entry.partition("=")[0]) for entry in args.sha256}
        if args.model != "auto":
            canonical_alias(args.model)
        if args.warm_model is not None:
            canonical_alias(args.warm_model)
        rows = inventory(args.root, pins)
        proposed = propose_route(rows, model=args.model, workload=args.workload, device=args.device,
                                 warm=args.warm_model, effort=args.effort)
    except ValueError as exc:
        parser.error(str(exc))
    unverified = sorted(row["alias"] for row in rows
                        if row["alias"] in requested and row["state"] != "verified")
    print(json.dumps({
        "default_model": DEFAULT,
        "meaning": "read-only file evidence; no engine or routing change",
        "models": rows,
        "proposal": proposed,
        "unverified_requested_pins": unverified,
    }, indent=2))
    return 0 if proposed["state"] == "proposed" and not unverified else 2


if __name__ == "__main__":
    raise SystemExit(main())
