"""Project private benchmark JSONL onto a bounded, public, evidence-checked report."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import NamedTemporaryFile


MODELS = frozenset((
    "bonsai-ptq1", "bonsai-ptq1-mtp", "bonsai-q2", "bonsai-q2-mtp",
    "qwen-iq2-s", "qwen-iq2-xs", "qwen-iq2-xxs",
))
CASES = {"reference": frozenset(("short-1", "short-2", "short-3", "code-1", "code-2", "math-1")),
         "review": frozenset(("head", "working", "stale"))}
CONFIG = ("device", "gpu_layers", "context", "threads", "spec", "npu", "knowledge")
DEVICES = {"cpu", "arc", "mixed"}
BACKEND = re.compile(r"^(?:SYCL|Vulkan)[0-9]{1,2}$")
PROMPT_MODES = {"model_chat_template", "raw_reconstruction"}
REASONING = {
    "off_template_switch_observed", "off_requested_unverified",
    "on_template_switch_observed", "on_requested_unverified", "not_set_raw_prompt",
}
SOURCE_STATES = ("measured", "failed", "unsupported")
PUBLIC_REASONS = frozenset((
    "unsupported_model", "unsupported_backend", "unsupported_device", "unsupported_mtp",
    "artifact_missing", "context_limit", "engine_start_failed", "engine_error", "timeout",
    "request_failed", "runner_unavailable", "backend_unavailable", "device_unavailable",
    "mtp_unavailable", "model_unavailable", "not_supported", "unavailable",
    "warmup_failed", "failed", "invalid_review", "fixture_unavailable", "calibration_failed",
    "incompatible_engine", "no_engine_support", "oom", "out_of_memory",
    "model_file_unverified", "npu_model_not_supplied", "npu_runtime_not_verified",
    "review_not_verified", "engine_or_device_not_verified", "requested_npu_not_verified",
    "model_contract_failed", "review_or_model_error", "fixture_changed",
    "context_truncated", "cache_unverified", "timing_unverified", "mtp_unverified",
    "npu_ranker_not_configured",
))
ACTIONS = {"matched", "no-match", "missing", "invalid", "disabled", "off"}
ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$")
SHA = re.compile(r"^[a-f0-9]{64}$")
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_LINE = 64 * 1024
MAX_ROWS = 30_000
MAX_REPORT_ROWS = 5_000


class InvalidObservation(ValueError):
    """Only fixed allowlisted diagnostics travel to the report."""


def _choice(value, choices):
    return isinstance(value, str) and value in choices


def _int(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def _num(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def _match(value, pattern):
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def _canonical_config(row, suite):
    if not isinstance(row, dict) or set(row) != set(CONFIG):
        return None
    if (not _choice(row["device"], DEVICES) or not _choice(row["spec"], ("off", "mtp"))
            or not _int(row["context"], 128, 262144) or not _int(row["threads"], 1, 256)):
        return None
    layers = row["gpu_layers"]
    if layers is not None and not _int(layers, 0, 2000):
        return None
    if (row["device"] == "cpu" and layers not in (None, 0)
            or row["device"] != "cpu" and layers == 0):
        return None
    options = (row["npu"], row["knowledge"])
    if (suite == "reference" and options != (None, None)
            or suite == "review" and any(type(item) is not bool for item in options)):
        return None
    return {key: row[key] for key in CONFIG}


def _envelope(row):
    if not isinstance(row, dict) or not _int(row.get("schema_version"), 1, 1):
        return None
    suite = row.get("suite")
    if (not _choice(suite, CASES) or not _choice(row.get("case_id"), CASES[suite])
            or not _choice(row.get("model_id"), MODELS)
            or not _choice(row.get("state"), SOURCE_STATES)
            or not _int(row.get("repetition"), 0, 99)
            or not _match(row.get("run_id"), ID)
            or not _match(row.get("session_signature"), SHA)):
        return None
    config = _canonical_config(row.get("config"), suite)
    if config is None:
        return None
    return (suite, row["model_id"], row["case_id"], tuple(config.values())), config


def _quality(observation, suite):
    if not isinstance(observation, dict):
        return None
    # A rejected review is still a timed attempt if its independent evidence
    # checks pass; a response that misses the contract receives score zero.
    if suite == "review" and observation.get("status") == "invalid_review":
        return 0
    quality = observation.get("quality")
    if suite == "review" and isinstance(quality, dict):
        flags = [quality.get(key) for key in ("source_citation", "test_citation", "behavior_correct")]
        if all(type(flag) is bool for flag in flags):
            return sum(flags) / len(flags)
    if isinstance(quality, dict) and _num(quality.get("score"), 0, 1):
        return quality["score"]
    if suite == "reference" and type(observation.get("quality_pass")) is bool:
        return int(observation["quality_pass"])
    score = observation.get("quality_score")
    return score if _num(score, 0, 1) else None


def _engine_observation(observation, config, model, repetition):
    if (not isinstance(observation, dict) or observation.get("schema") != "silicon-handoff.warm-engine.v1"
            or observation.get("status") != "ok" or observation.get("model_id") != model
            or not _int(observation.get("repetition"), repetition, repetition)
            or observation.get("context") != config["context"] or observation.get("threads") != config["threads"]
            or observation.get("device_requested") != config["device"]):
        raise InvalidObservation("measurement-mismatch")
    if observation.get("warm_state") != "model_loaded_and_warmed":
        raise InvalidObservation("not-warmed")
    if observation.get("cache_policy") != "fresh_prompt":
        raise InvalidObservation("fresh-prompt-not-verified")
    if observation.get("device_verified") is not True:
        raise InvalidObservation("hardware-not-verified")
    total, layers, backend = (observation.get(k) for k in ("gpu_layers_total", "gpu_layers_offloaded", "gpu_backend"))
    if not _int(layers, 0, 2000) or (total is not None and not _int(total, 1, 2000)):
        raise InvalidObservation("hardware-not-verified")
    if layers == 0 and backend is None:
        device = "cpu"
    elif _int(total, 1, 2000) and 0 < layers <= total and _match(backend, BACKEND):
        device = "arc" if layers == total else "mixed"
    else:
        raise InvalidObservation("hardware-not-verified")
    if (device != config["device"] or config["gpu_layers"] is not None and total is not None
            and layers != min(config["gpu_layers"], total)):
        raise InvalidObservation("hardware-mismatch")

    spec_on = config["spec"] == "mtp"
    if observation.get("mtp_requested") is not spec_on or (
        spec_on and observation.get("mtp_verified") is not True
    ) or (not spec_on and observation.get("mtp_verified") is not False):
        raise InvalidObservation("speculation-not-verified")
    draft_limit = observation.get("mtp_draft_max")
    if spec_on and not _int(draft_limit, 1, 256) or not spec_on and draft_limit is not None:
        raise InvalidObservation("invalid-protocol")
    protocol = {key: observation.get(key) for key in (
        "threads_batch", "max_tokens", "temperature", "seed", "prompt_mode", "reasoning_mode", "mtp_draft_max")}
    if (not _int(protocol["threads_batch"], 1, 256) or not _int(protocol["max_tokens"], 1, 262144)
            or not _num(protocol["temperature"], 0, 2) or not _int(protocol["seed"], 0, 4294967295)
            or not _choice(protocol["prompt_mode"], PROMPT_MODES)
            or not _choice(protocol["reasoning_mode"], REASONING)):
        raise InvalidObservation("invalid-protocol")

    timings = observation.get("timings")
    if not isinstance(timings, dict) or not _int(timings.get("cache_n"), 0, 0):
        raise InvalidObservation("fresh-prompt-not-verified")
    measurement = {}
    for key, public in (("prompt_n", "prompt_tokens"), ("predicted_n", "decode_tokens")):
        count = timings.get(key)
        if not _int(count, 1, 262144):
            raise InvalidObservation("invalid-timing")
        measurement[public] = count
    for key, public in (("prompt_ms", "prompt_ms"), ("prompt_per_second", "prompt_tokens_per_second"),
                        ("predicted_ms", "decode_ms"), ("predicted_per_second", "decode_tokens_per_second")):
        timing = timings.get(key)
        if not _num(timing, 0.000001, 60_000_000):
            raise InvalidObservation("invalid-timing")
        measurement[public] = timing
    wall = observation.get("wall_seconds")
    ttft = observation.get("ttft_seconds")
    if not _num(wall, 0.000001, 60_000) or ttft is not None and not _num(ttft, 0, wall):
        raise InvalidObservation("invalid-timing")
    measurement["wall_seconds"] = wall
    if ttft is not None:
        measurement["ttft_seconds"] = ttft
    drafted, accepted = timings.get("draft_n"), timings.get("draft_n_accepted")
    if spec_on:
        if not _int(drafted, 0, min(1_000_000, protocol["max_tokens"] * 32)) or not _int(accepted, 0, drafted):
            raise InvalidObservation("invalid-timing")
        if drafted == 0:
            raise InvalidObservation("speculation-not-verified")
        measurement.update(draft_tokens=drafted, accepted_draft_tokens=accepted,
                           draft_acceptance_pct=100 * accepted / drafted)
    if not spec_on and any(value not in (None, 0) for value in (drafted, accepted)):
        raise InvalidObservation("speculation-not-verified")
    actual = dict(device=device, gpu_backend=backend, gpu_layers_offloaded=layers,
                  gpu_layers_total=total, warm_model=True, fresh_prompt=True, mtp=spec_on,
                  ranking_device=None, npu=None, knowledge=None)
    return measurement, protocol, actual


def _bridge_observation(observation, config, case, model, repetition):
    if (not isinstance(observation, dict) or not _int(observation.get("schema"), 1, 1)
            or observation.get("case") != case or observation.get("status") not in ("complete", "invalid_review")
            or observation.get("model_state") != "caller-verified-warm"
            or observation.get("cold_load_included") is not False
            or observation.get("npu") is not config["npu"] or observation.get("knowledge") is not config["knowledge"]):
        raise InvalidObservation("bridge-observation-not-verified")
    generation, protocol, actual = _engine_observation(observation.get("generation"), config, model, repetition)
    model_device = observation.get("generation_device")
    if model_device == "gpu":
        model_device = "arc"
    elif model_device == "hybrid":
        model_device = "mixed"
    if model_device != actual["device"]:
        raise InvalidObservation("hardware-mismatch")

    requested = "npu" if config["npu"] else "cpu"
    attempted = observation.get("rank_attempted")
    rank = observation.get("rank_device")
    queried = observation.get("semantic_query_on_npu")
    if (observation.get("rank_requested") != requested
            or config["npu"] and (attempted != "npu" or rank != "npu" or queried is not True)
            or not config["npu"] and (not _choice(rank, ("cpu", "none")) or queried is True)):
        raise InvalidObservation("npu-fallback-or-unverified")
    status = observation.get("knowledge_status")
    excerpts = observation.get("knowledge_excerpts")
    stale = observation.get("knowledge_stale")
    if not config["knowledge"]:
        # The bridge does not run the lookup at all in off mode.
        if (excerpts not in (None, 0) or stale not in (None, 0)
                or status not in (None, "disabled", "off")):
            raise InvalidObservation("knowledge-mismatch")
        applied = "off"
    else:
        if not _choice(status, ACTIONS) or not _int(excerpts, 0, 32) or not _int(stale, 0, 24):
            raise InvalidObservation("knowledge-not-verified")
        if status == "matched" and excerpts:
            applied = "used"
        elif status == "no-match" and stale and not excerpts:
            applied = "stale"
        elif status in ("matched", "no-match") and not excerpts:
            applied = "available-not-used"
        elif status == "missing" and not excerpts:
            applied = "unavailable"
        else:
            raise InvalidObservation("knowledge-not-verified")
        if case == "stale" and applied != "stale":
            raise InvalidObservation("knowledge-mismatch")

    phase = observation.get("timings_ms")
    schedule = observation.get("schedule")
    if not isinstance(phase, dict) or not _choice(schedule, ("serial", "parallel")):
        raise InvalidObservation("invalid-protocol")
    for key in ("until_model_ms", "model_ms", "total_ms", "rank_ms",
                "candidate_inventory_ms", "code_map_ms", "knowledge_lookup_ms", "snapshot_ms"):
        value = phase.get(key)
        if key not in ("until_model_ms", "model_ms", "total_ms") and value is None:
            continue
        smallest = 0.000001 if key in ("model_ms", "total_ms") else 0
        if not _num(value, smallest, 60_000_000):
            raise InvalidObservation("invalid-timing")
        generation[key] = value
    if max(phase["until_model_ms"], phase["model_ms"]) > phase["total_ms"]:
        raise InvalidObservation("invalid-timing")

    actual.update(ranking_device=rank, npu="verified" if config["npu"] else "off", knowledge=applied)
    protocol["schedule"] = schedule
    return generation, protocol, actual


def _attempt(row, config):
    state = row["state"]
    raw_reason = row.get("reason")
    observation = row.get("observation")
    if state != "measured":
        return state, raw_reason if _choice(raw_reason, PUBLIC_REASONS) else "unclassified", {}, None, None, None
    score = _quality(observation, row["suite"])
    try:
        if row["suite"] == "reference":
            if not isinstance(observation, dict) or observation.get("case_id") != row["case_id"]:
                raise InvalidObservation("measurement-mismatch")
            metrics, protocol, actual = _engine_observation(
                observation, config, row["model_id"], row["repetition"])
        else:
            metrics, protocol, actual = _bridge_observation(
                observation, config, row["case_id"], row["model_id"], row["repetition"])
    except InvalidObservation as error:
        return "invalid", str(error), {}, None, None, None
    reason = ("review-contract-failed" if row["suite"] == "review"
              and observation.get("status") == "invalid_review" else None)
    return "measured", reason, metrics, score, protocol, actual


def _stats(values):
    return {"median": median(values), "min": min(values), "max": max(values), "n": len(values)}


def _aggregate(key, config, samples, expected):
    counts = Counter()
    reasons = set()
    measurements = defaultdict(list)
    scores = []
    clean = []
    repetitions = Counter(row["repetition"] for row in samples)
    for row in samples:
        if row["_report_conflict"] or repetitions[row["repetition"]] != 1:
            outcome, reason, metrics, score, protocol, actual = "invalid", "conflicting-trial", {}, None, None, None
        else:
            outcome, reason, metrics, score, protocol, actual = _attempt(row, config)
        counts[outcome] += 1
        if reason:
            reasons.add(reason)
        if score is not None:
            scores.append(score)
        if outcome == "measured":
            clean.append((metrics, protocol, actual, _artifact_fingerprints(row)))
    # It is unsafe to pool the same nominal arm across different protocol/evidence.
    if clean and any(item[1:] != clean[0][1:] for item in clean[1:]):
        counts["invalid"] += counts.pop("measured")
        reasons.add("inconsistent-observations")
        clean.clear()
        scores.clear()
    for metrics, _protocol, _actual, _artifacts in clean:
        for name, value in metrics.items():
            measurements[name].append(value)
    good = counts["measured"]
    if good:
        state = "measured" if good >= expected and good == len(samples) else "partial"
    elif counts["invalid"]:
        state = "invalid"
    elif counts["failed"]:
        state = "failed"
    else:
        state = "unsupported"
    if good < expected and good:
        reasons.add("incomplete-repetitions")
    return {
        "suite": key[0], "model_id": key[1], "case_id": key[2], "config": config,
        "state": state,
        "repetitions": {"expected": expected, "total": len(samples),
                        **{name: counts[name] for name in ("measured", "failed", "unsupported", "invalid")}},
        "actual": clean[0][2] if clean else None,
        "protocol": clean[0][1] if clean else None,
        "timings": {name: _stats(values) for name, values in sorted(measurements.items())},
        "quality": {"score": _stats(scores)} if scores else {},
        "reasons": sorted(reasons),
    }


def _trial_key(row, envelope):
    return (*envelope[0], row["repetition"])


def _artifact_fingerprints(row):
    """Validated provenance markers for duplicate detection, not public metadata."""
    observation = row.get("observation")
    if row["suite"] == "review" and isinstance(observation, dict):
        observation = observation.get("generation")
    artifacts = []
    for name in ("model_sha256", "engine_sha256", "engine_binary_sha256"):
        value = observation.get(name) if isinstance(observation, dict) else None
        artifacts.append(value if _match(value, SHA) else None)
    return tuple(artifacts)


def _evidence_fingerprint(row, config):
    return json.dumps((_attempt(row, config), _artifact_fingerprints(row)),
                      sort_keys=True, allow_nan=False)


def build_report(rows, expected_repetitions=3, session_signature=None, planned=()):
    """Report distinct cohorts; never time a plan, a test double or conflicting evidence."""
    if not _int(expected_repetitions, 1, 100) or (
        session_signature is not None and not _match(session_signature, SHA)
    ):
        raise ValueError("Invalid repetition count or session selector.")

    expected_trials = set()
    seen = rejected = skipped = synthetic = plan_rows = 0

    def accept_plan(row):
        nonlocal plan_rows
        plan_rows += 1
        if plan_rows > MAX_ROWS:
            raise ValueError("The benchmark plan exceeded its row limit.")
        if not isinstance(row, dict) or row.get("state", "planned") != "planned" or row.get("observation") is not None:
            raise ValueError("The supplied plan contains invalid trial envelopes.")
        probe = {**row, "state": "unsupported", "session_signature": "0" * 64}
        envelope = _envelope(probe)
        if not envelope:
            raise ValueError("The supplied plan contains invalid trial envelopes.")
        expected_trials.add(_trial_key(row, envelope))

    for row in planned:
        accept_plan(row)

    # A trial ID identifies a nominal configuration and repetition; it does not
    # identify an execution. If overlapping files disagree, do not pick a winner.
    # An explicit session selection can isolate alternate executions.
    candidates = defaultdict(dict)
    id_keys = defaultdict(set)
    for row in rows:
        seen += 1
        if seen > MAX_ROWS:
            raise ValueError("The benchmark input exceeded its row limit.")
        if isinstance(row, dict) and (row.get("state") == "synthetic" or row.get("synthetic") is True
                                     or row.get("evidence_kind") in ("synthetic", "simulated", "test-double")):
            synthetic += 1
            continue
        envelope = _envelope(row)
        if envelope is None:
            rejected += 1
            continue
        if session_signature is not None and row["session_signature"] != session_signature:
            skipped += 1
            continue
        key, config = envelope
        trial_key = _trial_key(row, envelope)
        id_keys[row["run_id"]].add(trial_key)
        fingerprints = candidates[trial_key]
        proof = (row["run_id"], _evidence_fingerprint(row, config))
        current = fingerprints.get(proof)
        if current is None:
            fingerprints[proof] = (row["session_signature"], 1, row, key, config)
        else:
            # Deterministic even if copied inputs are supplied in a different order.
            chosen = row if row["session_signature"] < current[0] else current[2]
            fingerprints[proof] = (chosen["session_signature"], current[1] + 1, chosen, key, config)

    groups = {}
    _observed = Counter()
    expected_by_case = Counter(trial[:4] for trial in expected_trials)
    overlap = conflicts = 0
    for trial_key, fingerprints in candidates.items():
        entries = list(fingerprints.values())
        overlap += sum(entry[1] - 1 for entry in entries)
        conflict = len(entries) != 1 or any(len(id_keys[e[2]["run_id"]]) != 1 for e in entries)
        sig, _, row, key, config = min(entries, key=lambda e: (e[0], e[2]["run_id"]))
        if conflict:
            conflicts += 1
        row = {**row, "_report_conflict": conflict}
        groups.setdefault((sig, key), (config, []))[1].append(row)
        _observed[key[1]] += 1

    # Keep unrelated configurations and sessions separate even when nominal settings match.
    cohorts = {sig: n for n, sig in enumerate(sorted({key[0] for key in groups}), 1)}
    sorted_keys = sorted(groups, key=lambda value: json.dumps(value, separators=(",", ":")))
    if len(sorted_keys) > MAX_REPORT_ROWS:
        raise ValueError("Select a smaller set of sessions for a website-sized report.")
    result = []
    for sig, key in sorted_keys:
        config, samples = groups[(sig, key)]
        planned_count = expected_by_case[key]
        built = _aggregate(key, config, samples, planned_count or expected_repetitions)
        result.append({**built, "cohort": cohorts[sig],
                       "test_kind": "synthetic-review-fixture" if key[0] == "review" else "reference-prompts"})

    def totals(subset):
        return {state: sum(row["repetitions"][state] for row in subset)
                for state in ("measured", "failed", "unsupported", "invalid")}

    def plan_coverage(plan, observed):
        return {"planned": len(plan), "plan_records_observed": len(plan & observed),
                "planned_without_record": len(plan - observed), "outside_plan": len(observed - plan)}
    coverage = dict(totals(result), unique_trials=len(candidates), duplicate_records=overlap,
                    conflicting_trials=conflicts, synthetic_records_excluded=synthetic,
                    measured_synthetic_review_trials=sum(r["repetitions"]["measured"] for r in result
                                                         if r["suite"] == "review"),
                    planned_trials=plan_coverage(expected_trials, set(candidates)) if plan_rows else None)
    model_ids = _observed.keys() | {trial[1] for trial in expected_trials}
    models = []
    for model in sorted(model_ids):
        row = dict(model_id=model, unique_trials=_observed[model],
                   **totals([r for r in result if r["model_id"] == model]))
        if plan_rows:
            row.update(plan_coverage({trial for trial in expected_trials if trial[1] == model},
                                     {trial for trial in candidates if trial[1] == model}))
        models.append(row)
    return {"schema_version": 1, "report_type": "warm-benchmark", "input_rows": seen,
            "rejected_rows": rejected, "unselected_rows": skipped, "cohorts": len(cohorts),
            "coverage": coverage, "models": models, "rows": result}


def _unique_pairs(pairs):
    output = dict(pairs)
    if len(output) != len(pairs):
        raise ValueError("Duplicate input key.")
    return output


def _invalid_constant(_):
    raise ValueError("Nonfinite JSON constant.")


def read_jsonl(path):
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > MAX_INPUT_BYTES:
            raise ValueError("The benchmark JSONL exceeded its size limit.")
        received = 0
        while (line := stream.readline(MAX_LINE + 1)):
            received += len(line)
            if received > MAX_INPUT_BYTES:
                raise ValueError("The benchmark JSONL exceeded its size limit.")
            if len(line) > MAX_LINE:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_LINE + 1)
                    received += len(line)
                    if received > MAX_INPUT_BYTES:
                        raise ValueError("The benchmark JSONL exceeded its size limit.")
                yield None
                continue
            if not line.strip():
                continue
            if not line.endswith(b"\n"):
                # The runner treats an unterminated final record as incomplete.
                yield None
                continue
            try:
                yield json.loads(line.decode("utf-8"), object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
            except (ValueError, RecursionError):
                yield None


def read_plan(path):
    """Accept an envelope JSONL or the runner's pretty summary followed by that JSONL."""
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > MAX_INPUT_BYTES:
            raise ValueError("The benchmark plan exceeded its size limit.")
        prefix = bytearray()
        while True:
            line = stream.readline(MAX_LINE + 1).removeprefix(b"\xef\xbb\xbf")
            if not line or len(line) > MAX_LINE:
                break
            if not prefix and not line.strip():
                continue
            if not prefix and line.strip() != b"{":
                yield _parse_json(line)
                break
            prefix.extend(line)
            if len(prefix) > MAX_LINE:
                raise ValueError("The benchmark plan header exceeded its size limit.")
            if line.strip() == b"}" and line.startswith(b"}"):
                summary = _parse_json(prefix)
                if (not isinstance(summary, dict) or "model_files" not in summary
                        or not _int(summary.get("engine_configurations"), 0, MAX_ROWS)):
                    raise ValueError("The benchmark plan header is not the runner summary.")
                break
        if not line or len(line) > MAX_LINE:
            raise ValueError("The benchmark plan is empty or incomplete.")
        for line in iter(lambda: stream.readline(MAX_LINE + 1), b""):
            if len(line) > MAX_LINE:
                raise ValueError("A benchmark plan row exceeded its size limit.")
            if line.strip():
                yield _parse_json(line)


def _parse_json(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)


def render_markdown(report):
    counts = report["coverage"]
    plan = counts["planned_trials"]
    lines = [
        "# Silicon Handoff warm benchmark report", "",
        f"Snapshot generated: {report['updated_utc']} (not the trial date).",
        f"Verified warmed samples: **{counts['measured']}**. Failed: **{counts['failed']}**. "
        f"Unsupported: **{counts['unsupported']}**. Invalid: **{counts['invalid']}**.",
        f"Excluded: {report['rejected_rows']} malformed/non-result records, "
        f"{report['unselected_rows']} outside the selected cohort, "
        f"{counts['duplicate_records']} copy duplicates, {counts['synthetic_records_excluded']} simulated records.",
        f"Conflicting trials: {counts['conflicting_trials']} (included in invalid, never in timings).",
        f"Review results use an owned synthetic repository; {counts['measured_synthetic_review_trials']} "
        "review samples are real warm measurements of that fixture, not client-work results.",
        "A blank timing means no valid evidence. Cohorts and scenarios are shown separately and not pooled.", "",
    ]
    if plan is None:
        lines.extend(["Overall plan coverage is not reported without a supplied matrix.", ""])
    else:
        lines.extend([f"Plan: **{plan['plan_records_observed']} / {plan['planned']}** have records, "
                      f"**{plan['planned_without_record']}** are missing, and **{plan['outside_plan']}** "
                      "were not planned. Recorded does not mean measured.", ""])
    lines.extend(["## Coverage by model", "",
                  "| Model | Recorded | Measured | Failed | Unsupported | Invalid | Planned | Missing |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for row in report["models"]:
        cells = [row["model_id"], row["unique_trials"], row["measured"], row["failed"], row["unsupported"],
                 row["invalid"], row.get("planned", "—"), row.get("planned_without_record", "—")]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    lines.extend(["", "## Cases", "",
                  "Requested route: generation / ranking / graph / MTP. Actual route reports observations, not guesses. "
                  "Median times show min–max and valid sample size.", "",
                  "| Cohort | Model | Suite / case | Context / threads | Requested route | Observed route "
                  "| Warm | Result | Valid / target | Total seconds | First token seconds | Prefill tok/s "
                  "| Decode tok/s | Quality % | Draft acceptance % |",
                  "|---:|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"])

    def option(value):
        return "—" if value is None else ("on" if value else "off")

    def timing(row, metric, scale=1):
        if not (n := row.get(metric)):
            return "—"
        fmt = lambda x: f"{x * scale:.3g}"
        spread = (f", {fmt(n['min'])}–{fmt(n['max'])}" if n["min"] != n["max"] else "")
        return f"{fmt(n['median'])} (n={n['n']}{spread})"

    for row in report["rows"]:
        cfg, timings = row["config"], row["timings"]
        requested_rank = "—" if cfg["npu"] is None else ("npu" if cfg["npu"] else "cpu")
        condition = "/".join((cfg["device"], requested_rank, option(cfg["knowledge"]), cfg["spec"]))
        actual = row["actual"]
        observed = ("—" if not actual else "/".join((actual["device"], actual["ranking_device"] or "—",
                                                      actual["knowledge"] or "—", option(actual["mtp"]))))
        counts = row["repetitions"]
        status = row["state"]
        if row["reasons"]:
            status += " (" + ", ".join(row["reasons"]) + ")"
        elapsed = (timing(timings, "total_ms", .001) if row["suite"] == "review"
                   else timing(timings, "wall_seconds"))
        cells = [row["cohort"], row["model_id"], f"{row['suite']}/{row['case_id']}",
                 f"{cfg['context']}/{cfg['threads']}", condition, observed, "yes" if actual else "—",
                 status, f"{counts['measured']}/{counts['expected']}", elapsed, timing(timings, "ttft_seconds"),
                 timing(timings, "prompt_tokens_per_second"), timing(timings, "decode_tokens_per_second"),
                 timing(row["quality"], "score", 100), timing(timings, "draft_acceptance_pct")]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    lines.extend(["", "Counts and settings only; raw prompts, answers, machine paths, IDs and logs are omitted.", ""])
    return "\n".join(lines)


def render_html(report):
    """Embed only the sanitised aggregate so the report works offline."""
    template = Path(__file__).with_name("warm_benchmark_comparison.html").read_text(encoding="utf-8")
    placeholder = "__BENCHMARK_SNAPSHOT__"
    if template.count(placeholder) != 1:
        raise ValueError("The dashboard template must contain exactly one snapshot marker.")
    payload = json.dumps(report, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    # HTML parses script closing tags even when the script type is application/json.
    return template.replace(placeholder, payload.replace("<", r"\u003c"))


def _distinct_paths(out, inputs):
    resolved = out.resolve()
    if any(resolved == path.resolve() or (out.exists() and path.exists() and out.samefile(path)) for path in inputs):
        raise ValueError("Inputs and outputs must be different files.")


def _atomic_write(path, write):
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                newline="\n", suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            write(handle)
        temp.replace(path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build path-free reports from warm benchmark JSONL ledgers.")
    parser.add_argument("--input", type=Path, action="append", default=[],
                        help="terminal ledger; repeat for legacy and/or per-model results")
    parser.add_argument("--plan", type=Path, action="append", default=[],
                        help="optional runner --print-matrix output; repeat for multiple plans")
    parser.add_argument("--output", type=Path, required=True, help="website-compatible JSON snapshot")
    parser.add_argument("--markdown", type=Path, help="optional human-readable companion report")
    parser.add_argument("--html", type=Path, help="optional self-contained interactive comparison")
    parser.add_argument("--expected-repetitions", type=int, default=3,
                        help="case target for rows not listed in a supplied plan")
    parser.add_argument("--session-signature", help="isolate one execution if overlapping evidence disagrees")
    args = parser.parse_args(argv)
    inputs = args.input + args.plan
    if not inputs or len(inputs) > 128:
        parser.error("Provide 1 to 128 input ledgers and/or plans.")
    try:
        if sum(path.stat().st_size for path in inputs) > MAX_INPUT_BYTES:
            raise ValueError("The combined input exceeds the report size limit.")
        _distinct_paths(args.output, inputs)
        if args.markdown is not None:
            _distinct_paths(args.markdown, [*inputs, args.output])
        if args.html is not None:
            template = Path(__file__).with_name("warm_benchmark_comparison.html")
            _distinct_paths(args.html, [*inputs, args.output, template] + ([args.markdown] if args.markdown else []))
        report = build_report((row for path in args.input for row in read_jsonl(path)),
                              args.expected_repetitions, args.session_signature,
                              (row for path in args.plan for row in read_plan(path)))
        report["updated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        _atomic_write(args.output, lambda stream: (
            json.dump(report, stream, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False), stream.write("\n")
        ))
        if args.markdown:
            _atomic_write(args.markdown, lambda stream: stream.write(render_markdown(report)))
        if args.html:
            dashboard = render_html(report)
            _atomic_write(args.html, lambda stream: stream.write(dashboard))
    except (OSError, ValueError, RecursionError, OverflowError):
        print("Could not build the benchmark report. Check the input, output, plan, and repetition settings.",
              file=sys.stderr)
        return 1
    count = report["coverage"]
    print(f"Wrote {len(report['rows'])} public case rows: {count['measured']} verified warm samples; "
          f"{count['failed']} failed; {count['unsupported']} unsupported; {count['invalid']} invalid; "
          f"{count['duplicate_records']} duplicate records, {report['rejected_rows']} rejected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
