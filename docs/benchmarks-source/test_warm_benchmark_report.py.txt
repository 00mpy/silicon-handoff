"""Defensive contract coverage for publishing only measured, scrubbed aggregates."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
MOD = runpy.run_path(str(ROOT / "scripts" / "build_warm_benchmark_report.py"))
report = MOD["build_report"]
SIG = "a" * 64
MODEL = "bonsai-ptq1"


def trial(repetition=1, *, suite="reference", case="short-1", device="cpu", npu=None, knowledge=None,
          spec="off", score=True, wall=2.0):
    total = 65
    actual = {"cpu": 0, "arc": total, "mixed": 32}[device]
    timing = dict(cache_n=0, prompt_n=24, prompt_ms=500, prompt_per_second=48,
                  predicted_n=64, predicted_ms=1250, predicted_per_second=51.2)
    if spec == "mtp":
        timing.update(draft_n=10, draft_n_accepted=7)
    model = MODEL if spec == "off" else "bonsai-ptq1-mtp"
    engine = dict(schema="silicon-handoff.warm-engine.v1", status="ok", case_id=case, model_id=model,
                  repetition=repetition, device_requested=device, device_verified=True,
                  gpu_layers_offloaded=actual, gpu_layers_total=total if device != "cpu" else None,
                  gpu_backend="SYCL0" if device != "cpu" else None, context=4096, threads=8,
                  threads_batch=8, max_tokens=128 if suite == "reference" else 256, temperature=0.0,
                  seed=17, mtp_requested=spec == "mtp", mtp_verified=spec == "mtp",
                  mtp_draft_max=2 if spec == "mtp" else None, warm_state="model_loaded_and_warmed",
                  cache_policy="fresh_prompt", prompt_mode="model_chat_template",
                  reasoning_mode="off_template_switch_observed", wall_seconds=wall, ttft_seconds=0.7,
                  timings=timing, quality_pass=score)
    if suite == "review":
        config_rank = "npu" if npu else "cpu"
        obs = dict(schema=1, status="complete", case=case, scope="working" if case == "working" else "head",
                   model_state="caller-verified-warm", cold_load_included=False, generation_device=device,
                   npu=npu, knowledge=knowledge, generation=engine, schedule="serial",
                   bridge_packet_policy="production-auto-context",
                   rank_requested=config_rank, rank_attempted=config_rank, rank_device=config_rank,
                   semantic_query_on_npu=npu, quality=dict(source_citation=True, test_citation=score,
                                                          behavior_correct=score, passed=score),
                   timings_ms=dict(until_model_ms=119, model_ms=2015, total_ms=2200, snapshot_ms=9))
        if knowledge:
            obs.update(knowledge_status="matched", knowledge_references=2, knowledge_excerpts=2,
                       knowledge_matched=1, knowledge_stale=0)
        if knowledge and case == "stale":
            obs.update(knowledge_status="no-match", knowledge_references=0, knowledge_excerpts=0,
                       knowledge_matched=0, knowledge_stale=1)
    else:
        obs = engine
    return dict(schema_version=1, run_id=f"{suite}-{case}-{model}-{device}-{npu}-{knowledge}-{repetition}",
                session_signature=SIG, suite=suite, case_id=case, model_id=model, repetition=repetition,
                config=dict(device=device, gpu_layers=32 if device == "mixed" else None, context=4096,
                            threads=8, spec=spec, npu=npu, knowledge=knowledge),
                state="measured", reason=None, observation=obs)


class WarmBenchmarkReport(unittest.TestCase):
    def test_finite_raw_medians_repetition_counts_and_independent_quality(self):
        data = [trial(1, wall=2.4, score=False), trial(2, wall=2.9), trial(3, wall=2.2)]
        measured = report(data)["rows"][0]
        self.assertEqual(measured["state"], "measured")
        self.assertEqual(measured["repetitions"], dict(expected=3, total=3, measured=3, unsupported=0,
                                                       failed=0, invalid=0))
        self.assertEqual(measured["timings"]["wall_seconds"], {"min": 2.2, "max": 2.9, "median": 2.4, "n": 3})
        self.assertEqual(measured["quality"]["score"], {"min": 0, "max": 1, "median": 1, "n": 3})
        self.assertEqual(measured["actual"]["device"], "cpu")
        self.assertTrue(measured["actual"]["fresh_prompt"])
        self.assertEqual(report(reversed(data)), report(data))

    def test_unmeasured_or_bad_values_never_pollute_performance(self):
        timeout = trial(2, wall=60)
        timeout.update(state="failed", reason="a local diagnostic that must never be published")
        unsupported = trial(3, wall=70)
        unsupported.update(state="unsupported", reason="npu_runtime_not_verified")
        cold = trial(4, wall=75)
        cold["observation"]["warm_state"] = "model-loaded-not-warmed"
        spoof = trial(5)
        spoof["observation"]["timings"]["predicted_ms"] = float("inf")
        measured = report([trial(1, wall=2.0), timeout, unsupported, cold, spoof])["rows"][0]
        self.assertEqual(measured["timings"]["wall_seconds"]["n"], 1)
        self.assertEqual(measured["timings"]["wall_seconds"]["median"], 2.0)
        self.assertEqual(measured["state"], "partial")
        self.assertEqual(measured["repetitions"]["invalid"], 2)
        self.assertIn("npu_runtime_not_verified", measured["reasons"])
        self.assertNotIn("a local diagnostic", json.dumps(measured))

    def test_actual_arc_full_mixed_partial_and_false_device_claims(self):
        data = [trial(device="arc"), trial(device="mixed"), trial()]
        measured = report(data, 1)["rows"]
        self.assertEqual({row["actual"]["device"] for row in measured}, {"cpu", "arc", "mixed"})
        bogus = trial(device="arc")
        bogus["observation"]["gpu_layers_offloaded"] = 32
        result = report([bogus])["rows"][0]
        self.assertEqual(result["state"], "invalid")
        self.assertEqual(result["reasons"], ["hardware-mismatch"])
        self.assertEqual(result["timings"], {})

    def test_fresh_prompt_and_active_speculation_proof(self):
        bogus = trial(spec="mtp")
        bogus["observation"]["timings"]["cache_n"] = 1
        self.assertEqual(report([bogus])["rows"][0]["reasons"], ["fresh-prompt-not-verified"])
        invalid = trial(spec="mtp")
        invalid["observation"]["mtp_verified"] = False
        self.assertEqual(report([invalid])["rows"][0]["reasons"], ["speculation-not-verified"])
        valid = trial(spec="mtp")
        result = report([valid], 1)["rows"][0]
        self.assertEqual(result["timings"]["draft_acceptance_pct"]["median"], 70)
        valid["observation"]["timings"].update(draft_n=0, draft_n_accepted=0)
        result = report([valid], 1)["rows"][0]
        self.assertEqual(result["state"], "invalid")
        self.assertEqual(result["reasons"], ["speculation-not-verified"])
        self.assertNotIn("draft_acceptance_pct", result["timings"])
        del valid["observation"]["timings"]["draft_n"]
        self.assertEqual(report([valid])["rows"][0]["state"], "invalid")

    def test_review_hardware_and_actual_graph_evidence_do_not_infer_from_request(self):
        def review(**kwargs):
            return report([trial(suite="review", **kwargs)], 1)["rows"][0]
        used = review(case="head", device="arc", npu=True, knowledge=True)
        self.assertEqual((used["actual"]["npu"], used["actual"]["knowledge"]), ("verified", "used"))
        off = review(case="head", npu=False, knowledge=False)
        self.assertEqual((off["actual"]["npu"], off["actual"]["knowledge"]), ("off", "off"))
        stale = review(case="stale", npu=False, knowledge=True)
        self.assertEqual(stale["actual"]["knowledge"], "stale")
        optional = trial(suite="review", case="head", npu=True, knowledge=True)
        optional["observation"]["knowledge_excerpts"] = 0
        self.assertEqual(report([optional], 1)["rows"][0]["actual"]["knowledge"], "available-not-used")
        optional["observation"]["rank_device"] = "cpu"
        denied = report([optional], 1)["rows"][0]
        self.assertEqual(denied["reasons"], ["npu-fallback-or-unverified"])
        self.assertEqual(denied["timings"], {})
        self.assertIsNone(denied["actual"])

    def test_contract_failure_is_independent_quality_failure_when_timed(self):
        row = trial(suite="review", case="head", device="arc", npu=False, knowledge=False)
        row["observation"]["status"] = "invalid_review"
        row["observation"]["quality"] = {"passed": False}
        finished = report([row], 1)["rows"][0]
        self.assertIn("review-contract-failed", finished["reasons"])
        self.assertEqual(finished["quality"]["score"]["median"], 0)
        self.assertEqual(finished["timings"]["total_ms"]["median"], 2200)
        self.assertEqual(finished["timings"]["snapshot_ms"]["median"], 9)
        row["observation"]["generation"]["device_verified"] = False
        failed = report([row], 1)["rows"][0]
        self.assertEqual(failed["timings"], {})
        self.assertEqual(failed["quality"], {})

    def test_copied_trials_once_conflicts_invalid_cohorts_kept_separate(self):
        first, second = trial(1), trial(2)
        copy = deepcopy(second)
        copy["session_signature"] = "b" * 64
        prepared = report([first, second, copy], 2)
        self.assertEqual(prepared["coverage"]["duplicate_records"], 1)
        self.assertEqual(prepared["coverage"]["measured"], 2)
        self.assertEqual(prepared["cohorts"], 1)
        self.assertEqual(prepared["rows"][0]["timings"]["wall_seconds"]["n"], 2)
        copy["observation"]["wall_seconds"] = 62
        conflicted = report([first, second, copy], 2)
        self.assertEqual(conflicted["coverage"]["conflicting_trials"], 1)
        self.assertEqual(conflicted["coverage"]["invalid"], 1)
        self.assertEqual(conflicted["rows"][0]["reasons"], ["conflicting-trial", "incomplete-repetitions"])
        self.assertEqual(conflicted["rows"][0]["timings"]["wall_seconds"]["median"], 2.0)
        selected = report([first, second, copy], 2, SIG)
        self.assertEqual(selected["unselected_rows"], 1)
        self.assertEqual(selected["rows"][0]["state"], "measured")
        second["session_signature"] = "b" * 64
        split = report([first, second], 2)
        self.assertEqual(split["cohorts"], 2)
        self.assertEqual([row["timings"]["wall_seconds"]["n"] for row in split["rows"]], [1, 1])
        second["session_signature"] = SIG
        second["observation"]["threads_batch"] = 9
        protocol = report([first, second], 2)["rows"][0]
        self.assertIn("inconsistent-observations", protocol["reasons"])
        self.assertEqual(protocol["timings"], {})

    def test_planned_only_cases_and_simulated_rows_are_not_measurements(self):
        real = trial()
        fake = trial(2)
        fake["synthetic"] = True
        observed_plan, future_plan = [{k: v for k, v in item.items()
                                      if k not in ("state", "observation", "reason", "session_signature")}
                                     for item in (real, fake)]
        data = report([real, fake], planned=[observed_plan, future_plan, future_plan])
        cover = data["coverage"]
        self.assertEqual(cover["synthetic_records_excluded"], 1)
        self.assertEqual(cover["measured"], 1)
        self.assertEqual(cover["planned_trials"], {"planned": 2, "plan_records_observed": 1,
                                                  "planned_without_record": 1, "outside_plan": 0})
        self.assertEqual(data["models"][0]["planned_without_record"], 1)
        self.assertEqual(data["rows"][0]["repetitions"]["expected"], 2)
        self.assertEqual(report([], planned=[future_plan])["coverage"]["measured"], 0)
        with self.assertRaises(ValueError):
            report([], planned=[real])

    def test_secondary_sycl_adapter_is_reportable_and_engine_drift_is_not_pooled(self):
        first, second = trial(device="arc"), trial(2, device="arc")
        for item in (first, second):
            item["observation"]["gpu_backend"] = "SYCL1"
            item["observation"]["engine_sha256"] = "a" * 64
        self.assertEqual(report([first, second], 2)["rows"][0]["actual"]["gpu_backend"], "SYCL1")
        second["observation"]["engine_sha256"] = "b" * 64
        self.assertEqual(report([first, second], 2)["rows"][0]["state"], "invalid")

    def test_same_nominal_trial_with_different_identifier_is_conflicting(self):
        original = trial()
        disagree = deepcopy(original)
        disagree["run_id"] = "edited-identifier"
        flagged = report([original, disagree], 1)
        self.assertEqual(flagged["coverage"]["conflicting_trials"], 1)
        self.assertEqual(flagged["rows"][0]["timings"], {})
        self.assertEqual(flagged["rows"][0]["quality"], {})

    def test_review_fixture_reported_and_mtp_ranking_fields_are_actual(self):
        reviewed = trial(suite="review", case="head", device="arc", npu=True, knowledge=True, spec="mtp")
        data = report([reviewed], 1)
        self.assertEqual(data["coverage"]["measured_synthetic_review_trials"], 1)
        row = data["rows"][0]
        self.assertEqual(row["test_kind"], "synthetic-review-fixture")
        self.assertEqual(row["actual"]["ranking_device"], "npu")
        self.assertTrue(row["actual"]["mtp"])

    def test_public_projection_never_publishes_paths_ids_raw_strings_or_finite_impostors(self):
        private = trial()
        marker = "private model answer and checkout location"
        private.update(raw_answer=marker, uid=marker)
        private["observation"].update(raw_path=marker, engine_build=marker, engine_sha256=marker)
        private["observation"]["timings"]["unknown_private_metric"] = 986
        invalid = trial(2)
        invalid["config"]["unknown_switch"] = marker
        bogus_table = trial(3)
        bogus_table["model_id"] = marker
        response = report([private, invalid, bogus_table], 1)
        text = json.dumps(response, allow_nan=False)
        for erased in (marker, private["run_id"], private["session_signature"], "unknown_private_metric"):
            self.assertNotIn(erased, text)
        self.assertEqual(response["rejected_rows"], 2)

    def test_html_embeds_only_the_sanitised_snapshot_and_escapes_script_end(self):
        private = trial()
        private["raw_answer"] = "do not export my answer"
        data = report([private])
        data["fixture"] = "</script><script>test_marker</script>"
        page = MOD["render_html"](data)
        embedded = page.split('id="snapshot">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(embedded), data)
        self.assertNotIn("<", embedded)
        self.assertNotIn(private["raw_answer"], page)

    def test_cli_public_output_and_bounded_jsonl_read(self):
        with TemporaryDirectory() as location:
            src = Path(location) / "private.jsonl"
            dst = Path(location) / "public.json"
            src.write_text(json.dumps(trial()) + "\n" + "Z" * (MOD["MAX_LINE"] + 3) + "\n"
                           + '{"schema_version":1,"schema_version":1}\n'
                           + '{"payload":NaN}\n' + json.dumps(trial(2)) + "\n", encoding="utf-8")
            self.assertEqual(MOD["main"](["--input", str(src), "--output", str(dst),
                                          "--expected-repetitions", "2"]), 0)
            payload = json.loads(dst.read_text(encoding="utf-8"))
            self.assertEqual(payload["input_rows"], 5)
            self.assertEqual(payload["rejected_rows"], 3)
            self.assertEqual(payload["rows"][0]["state"], "measured")
            self.assertEqual(payload["rows"][0]["timings"]["wall_seconds"]["n"], 2)

    def test_cli_combines_distinct_files_plan_and_markdown_without_input_changes(self):
        with TemporaryDirectory() as location:
            d = Path(location)
            main_in, copied_in, planned = (d / name for name in ("combined.jsonl", "model.jsonl", "plan.txt"))
            report_file, notes, dashboard = d / "snapshot.json", d / "report.md", d / "comparison.html"
            first, second = trial(), trial(2)
            first["raw_answer"] = "sk-secret-test-private"
            payload = json.dumps(first) + "\n"
            main_in.write_text(payload, encoding="utf-8")
            copied_in.write_text(payload + json.dumps(second) + "\n", encoding="utf-8")
            envelopes = [{k: v for k, v in item.items()
                          if k not in ("state", "observation", "reason", "session_signature")}
                         for item in (first, second, trial(3))]
            planned.write_text(json.dumps({"model_files": {}, "engine_configurations": 1}, indent=2)
                               + "\n" + "\n".join(map(json.dumps, envelopes)) + "\n", encoding="utf-8-sig")
            self.assertEqual(MOD["main"](["--input", str(main_in), "--input", str(copied_in),
                                         "--plan", str(planned), "--output", str(report_file),
                                         "--markdown", str(notes), "--html", str(dashboard)]), 0)
            data = json.loads(report_file.read_text(encoding="utf-8"))
            page = notes.read_text(encoding="utf-8")
            self.assertIn("2 / 3", page)
            self.assertNotIn("sk-secret-test-private", page + json.dumps(data))
            self.assertEqual(data["coverage"]["duplicate_records"], 1)
            view = dashboard.read_text(encoding="utf-8")
            self.assertIn("Warm benchmark comparison", view)
            embedded = view.split('id="snapshot">', 1)[1].split("</script>", 1)[0]
            self.assertEqual(json.loads(embedded), data)
            self.assertNotIn("sk-secret-test-private", view)
            self.assertEqual(main_in.read_text(encoding="utf-8"), payload)
            lone = d / "not-complete.jsonl"
            lone.write_text(json.dumps(first), encoding="utf-8")
            self.assertEqual(list(MOD["read_jsonl"](lone)), [None])
            self.assertEqual(MOD["main"](["--input", str(main_in), "--output", str(report_file),
                                         "--markdown", str(main_in)]), 1)
            self.assertEqual(main_in.read_text(encoding="utf-8"), payload)


if __name__ == "__main__":
    unittest.main()
