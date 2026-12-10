import contextlib
import io
import itertools
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_warm_benchmarks as suite
import benchmark_reference
import benchmark_warm_engine


class MatrixTests(unittest.TestCase):
    def default_trials(self):
        a = suite.parse_args([])
        return list(suite.build_matrix(a.models, a.devices, a.suites, set(a.cases), a.contexts,
                                       a.threads, a.specs, a.mixed_layers, a.repeats))

    def test_actual_matrix_counts_and_distinct_trial_ids(self):
        rows = self.default_trials()
        stats = suite.plan_details(rows, {})
        self.assertEqual(stats["engine_configurations"], 18)
        self.assertEqual(stats["reference_trials"], 324)
        self.assertEqual(stats["review_trials"], 486)
        self.assertEqual(len({r.envelope()["run_id"] for r in rows}), len(rows))

    def test_reference_cannot_claim_npu_or_graph(self):
        for row in self.default_trials():
            if row.suite == "reference":
                self.assertIsNone(row.npu)
                self.assertIsNone(row.knowledge)

    def test_hardware_first_across_models_and_kg_pairing(self):
        rows = self.default_trials()
        stages = [stage for stage, _ in itertools.groupby(rows, key=lambda t: t.hardware_stage)]
        self.assertEqual(stages, [("mixed", True), ("arc", True), ("arc", False)])
        self.assertTrue(rows[0].npu)
        self.assertEqual(rows[0].suite, "review")
        self.assertTrue(all(t.arm.device != "cpu" for t in rows))
        for (stage, _), group in itertools.groupby(rows, key=lambda t: (t.hardware_stage, t.arm)):
            block = [t for t in group if t.suite == "review"]
            for case in suite.REVIEW_CASES:
                for rep in (1, 2, 3):
                    self.assertEqual({(t.npu, t.knowledge) for t in block
                                      if t.case_id == case and t.repetition == rep},
                                     {(stage[1], False), (stage[1], True)})
        self.assertTrue(all(t.suite == "review" and t.npu for t in rows
                            if t.hardware_stage == ("arc", True)))

    def test_explicit_cpu_only_and_ineligible_mixed_review_are_blocked(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            suite.parse_args(["--devices", "cpu"])
        a = suite.parse_args(["--devices", "mixed", "--suites", "review"])
        args = (a.models, a.devices, a.suites, a.cases, a.contexts, a.threads, a.specs,
                a.mixed_layers, a.repeats)
        self.assertEqual(list(suite.build_matrix(*args, npu_options=(False,))), [])

    def test_arc_only_batch_never_initializes_npu(self):
        import benchmark_warm_bridge as bridge
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            model = root / "model"
            engine.write_bytes(b"engine")
            model.write_bytes(b"model")
            args = suite.parse_args(["--stage", "run", "--models", "bonsai-ptq1", "--devices", "arc",
                "--suites", "review", "--npu", "off", "--batch-size", "1",
                "--npu-model-dir", str(root), "--engine", str(engine), "--output", str(root / "runs.jsonl")])
            trials = list(suite.build_matrix(args.models, args.devices, args.suites, args.cases,
                args.contexts, args.threads, args.specs, args.mixed_layers, args.repeats,
                npu_options=(False,)))
            class Warm:
                def __init__(self, _): pass
                def __enter__(self): return self
                def __exit__(self, *_): pass
            with patch.dict(os.environ, {"LOCALAPPDATA": str(root)}),                  patch.object(suite, "guard_no_running_model"),                  patch.object(suite, "guard_inference_ports"),                  patch.object(suite, "dependency_fingerprints", return_value=({"engine_binary": "fixture"}, root)),                  patch.object(suite, "npu_fingerprints", return_value={}),                  patch.object(suite.sys, "getwindowsversion", return_value="fixture", create=True),                  patch.object(benchmark_warm_engine, "WarmEngine", Warm),                  patch.object(bridge, "make_npu_ranker", side_effect=AssertionError("Arc-only touched NPU")),                  patch.object(bridge, "ReviewFixture", return_value=contextlib.nullcontext(SimpleNamespace())),                  patch.object(bridge, "run_review", return_value={"status": "not-run"}),                  contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(suite.run(args, trials, {"bonsai-ptq1":model}, {"bonsai-ptq1":"ready"}), 0)

    def test_only_verified_mtp_artifacts_get_mtp_arms(self):
        spec_files = {t.arm.model_id for t in self.default_trials() if t.arm.spec == "mtp"}
        self.assertEqual(spec_files, {"bonsai-ptq1-mtp", "bonsai-q2-mtp"})

    def test_resume_refuses_changed_identity_and_keeps_quality_failure(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.jsonl"
            suite.write_trial(path, {"run_id": "a", "state": "measured", "observed": {"quality_pass": False},
                                     "session_signature": "pinned"})
            suite.write_trial(path, {"run_id": "b", "state": "failed", "session_signature": "pinned"})
            self.assertEqual(suite.load_completed(path, "pinned"), {"a", "b"})
            with self.assertRaises(SystemExit):
                suite.load_completed(path, "new-build")


    def test_resume_preserves_exact_legacy_signature_only_for_reviewed_runner_bytes(self):
        current = "4462777a586b257d068c997e07ad742e84367f0caaaa5ecb6542851910a2bab2"
        key = "scripts/run_warm_benchmarks.py"
        updated = suite.compatible_source_fingerprints({key: current, "scripts/benchmark_warm_engine.py": "unchanged"})
        self.assertEqual(updated[key], "f8861dae2da67e571b4eca324f75133d3f04451239d45c4069cc30abfdd1bb58")
        self.assertEqual(updated["scripts/benchmark_warm_engine.py"], "unchanged")
        self.assertEqual(suite.compatible_source_fingerprints({key: "other-runner"}), {key: "other-runner"})
        active_hash = suite.measure_file_sha(Path(suite.__file__))
        prior_gpu_first = "6235a3f10643b57da7199b162d762b909dc3be58ce21555fb8a96cdabb7ff9f5"
        self.assertEqual(suite.compatible_source_fingerprints({key: active_hash}), {key: prior_gpu_first})
        self.assertEqual(suite.compatible_source_fingerprints({key: prior_gpu_first}), {key: prior_gpu_first})

    def test_stage_dispatch_cannot_cross_or_skip_the_next_hardware_stage(self):
        rows = [row for row in self.default_trials() if row.arm.model_id == "bonsai-ptq1"]
        mixed = [row for row in rows if row.hardware_stage == ("mixed", True)]
        done = {row.envelope()["run_id"] for row in mixed[:-1]}
        self.assertEqual(suite.next_stage_batch(rows, done, 10, "mixed-npu"), mixed[-1:])
        with self.assertRaisesRegex(SystemExit, "wrong hardware stage"):
            suite.next_stage_batch(rows, done, 10, "arc-npu")
        done.add(mixed[-1].envelope()["run_id"])
        following = suite.next_stage_batch(rows, done, 10, "arc-npu")
        self.assertEqual(len(following), 10)
        self.assertTrue(all(t.hardware_stage == ("arc", True) for t in following))
        with self.assertRaisesRegex(SystemExit, "checkpoint advanced"):
            suite.next_stage_batch(rows, done, 10, "mixed-npu")

    def test_torn_and_duplicate_checkpoints_fail_closed(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.jsonl"
            entry = {"run_id": "a", "state": "measured", "session_signature": "pinned"}
            path.write_text(json.dumps(entry), encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "incomplete or invalid"):
                suite.load_completed(path, "pinned")
            self.assertEqual(json.loads(path.read_text()), entry)
            path.unlink()
            suite.write_trial(path, entry)
            suite.write_trial(path, entry)
            with self.assertRaisesRegex(SystemExit, "repeats or lacks"):
                suite.load_completed(path, "pinned")

    def fixture_batch(self, folder, *, pause_on=None, fail=False):
        root = Path(folder)
        (root / "SiliconHandoffBench").mkdir()
        output = root / "runs.jsonl"
        marker = root / "runs.pause"
        engine = root / "fixture-bin"
        model = root / "fixture-model"
        engine.write_bytes(b"synthetic engine")
        model.write_bytes(b"synthetic weights")
        existing = set()
        invoked = []

        class Warm:
            def __init__(self, _):
                pass

            def __enter__(self):
                if fail:
                    raise benchmark_warm_engine.EngineError("unsupported", "fixture failure")
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                pass

            def measure(self, *, case_id, repetition, **others):
                key = (case_id, repetition)
                if key in existing:
                    raise AssertionError("A completed trial was measured again.")
                existing.add(key)
                invoked.append(key)
                if pause_on == len(invoked):
                    marker.touch()
                return {"synthetic": True}, "abc"

        args = suite.parse_args(["--stage", "run", "--models", "bonsai-ptq1", "--devices", "arc",
                                 "--suites", "reference", "--repeats", "2", "--batch-size", "10",
                                 "--engine", str(engine), "--reference-prompts", str(root / "synthetic"),
                                 "--pause-file", str(marker), "--output", str(output)])
        trials = list(suite.build_matrix(args.models, args.devices, args.suites, set(args.cases), args.contexts,
                                         args.threads, args.specs, args.mixed_layers, args.repeats))
        models = {"bonsai-ptq1": model}
        status = {"bonsai-ptq1": "ready"}

        @contextlib.contextmanager
        def setup():
            with patch.dict(os.environ, {"LOCALAPPDATA": str(root)}), \
                    patch.object(suite, "run_lock", return_value=contextlib.nullcontext()), \
                    patch.object(suite, "guard_no_running_model"), \
                    patch.object(suite, "guard_inference_ports"), \
                    patch.object(suite, "dependency_fingerprints", return_value=({"engine_binary": "fixture"}, root)), \
                    patch.object(suite.sys, "getwindowsversion", return_value="fixture", create=True), \
                    patch.object(benchmark_reference, "load_reference_prompts",
                                 return_value={case: case for case in suite.RAW_CASES}), \
                    patch.object(benchmark_warm_engine, "WarmEngine", Warm), contextlib.redirect_stdout(io.StringIO()):
                yield

        def run():
            self.assertEqual(suite.run(args, trials, models, status), 0)
            return [json.loads(line) for line in output.read_text().splitlines()] if output.exists() else []

        return setup, run, marker, invoked, [trial.envelope()["run_id"] for trial in trials]

    def test_batch_resumes_next_ten_and_never_replays_completed(self):
        with TemporaryDirectory() as tmp:
            setup, run, _, invoked, expected = self.fixture_batch(tmp)
            with setup():
                self.assertEqual([x["run_id"] for x in run()], expected[:10])
                self.assertEqual(len(invoked), 10)
                self.assertEqual([x["run_id"] for x in run()], expected)
                self.assertEqual(len(invoked), 12)
                self.assertEqual([x["run_id"] for x in run()], expected)
                self.assertEqual(len(invoked), 12)

    def test_pause_after_active_trial_flushes_row_then_resumes_from_next(self):
        with TemporaryDirectory() as tmp:
            setup, run, marker, invoked, expected = self.fixture_batch(tmp, pause_on=1)
            with setup():
                self.assertEqual([x["run_id"] for x in run()], expected[:1])
                self.assertEqual([x["run_id"] for x in run()], expected[:1])
                self.assertEqual(len(invoked), 1)
                marker.unlink()
                self.assertEqual([x["run_id"] for x in run()], expected[:11])
                self.assertEqual([x["run_id"] for x in run()], expected)
                self.assertEqual(len(invoked), 12)

    def test_failed_profile_cannot_write_beyond_batch_and_next_batch_advances(self):
        with TemporaryDirectory() as tmp:
            setup, run, _, invoked, expected = self.fixture_batch(tmp, fail=True)
            with setup():
                first = run()
                self.assertEqual([x["run_id"] for x in first], expected[:10])
                self.assertEqual({x["state"] for x in first}, {"unsupported"})
                self.assertEqual([x["run_id"] for x in run()], expected)
                self.assertFalse(invoked)


if __name__ == "__main__":
    unittest.main()
