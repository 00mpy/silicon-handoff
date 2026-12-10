"""Synthetic bridge benchmark tests; never runs a model or any device backend."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_warm_bridge as bridge


_PASS = json.dumps({"findings": (
    "core/rules.py:3 uses abs on negative input. qa/test_rules.py:4 specifies zero. "
    "observed(-3)=3; expected(-3)=0."), "edits": []})


def fake_rank(_focus, docs, *, project_root, telemetry):
    if project_root.name != "review-project":
        raise AssertionError("Ranking touched a non-benchmark project")
    telemetry.update(semantic_query_on_npu=True, semantic_candidates=len(docs),
                     semantic_cache="disabled", semantic_cache_hits=0,
                     semantic_cache_misses=len(docs))
    return [(path, line, None) for path, line, _ in docs[:8]]


class PureTests(unittest.TestCase):
    def test_scoring_requires_grounded_citations_and_numeric_behavior(self):
        self.assertTrue(bridge._score(json.loads(_PASS)["findings"])["passed"])
        self.assertFalse(bridge._score("core/rules.py:2. qa/test_rules.py:3 has a test.")["passed"])
        self.assertFalse(bridge._score("core/rules.py:2. qa/test_rules.py:3. observed(-3)=0; expected(-3)=0")["passed"])

    def test_numeric_timing_only(self):
        self.assertEqual(bridge._safe_metrics({"prompt_n": 12, "prompt_ms": "invalid",
                                              "predicted_ms": float("inf"), "ttft_ms": True,
                                              "private": "not published"}), {"prompt_n": 12})


@unittest.skipUnless(os.name == "nt" and bridge._git_path(), "Requires Windows and Git")
class BridgeTests(unittest.TestCase):
    def test_all_four_arms_and_candidate_narrowing(self):
        with bridge.ReviewFixture(case="head") as fixture:
            initialized = bridge._bridge()
            with patch.object(initialized.routing, "record",
                              side_effect=AssertionError("No production history writes are permitted.")):
                rows = [bridge.run_review(
                    fixture, lambda packet: {
                        "text": _PASS, "timings": {"prompt_n": 120, "local_path": "not published"}},
                    npu=npu, knowledge=knowledge, ranker=fake_rank,
                ) for npu in (False, True) for knowledge in (False, True)]
            for row in rows:
                self.assertEqual(row["status"], "complete")
                self.assertTrue(row["quality"]["passed"])
                self.assertEqual(row["engine_timing"], {"prompt_n": 120})
                self.assertEqual(row["rank_device"], "npu" if row["npu"] else "cpu")
                self.assertEqual(bool(row.get("semantic_query_on_npu")), row["npu"])
                self.assertEqual(row.get("knowledge_search_narrowed", False), row["knowledge"])
                if row["knowledge"]:
                    self.assertLess(row["knowledge_candidates_after"], row["knowledge_candidates_before"])
                    self.assertTrue(row["source_cue"] and row["test_cue"])
                self.assertFalse(row["cold_load_included"])
                self.assertNotIn("core/rules.py", json.dumps(row))
                self.assertGreaterEqual(row["timings_ms"]["total_ms"], row["timings_ms"]["model_ms"])
            self.assertEqual(fixture.git("status", "--porcelain=v1"), fixture.baseline)

    def test_changed_and_stale_controls_never_narrow(self):
        for case in ("working", "stale"):
            with self.subTest(case=case), bridge.ReviewFixture(case=case) as fixture:
                row = bridge.run_review(fixture, lambda _packet: _PASS, npu=True,
                                        knowledge=True, ranker=fake_rank, schedule="parallel")
                self.assertEqual(row["status"], "complete")
                self.assertFalse(row["knowledge_search_narrowed"])
                self.assertEqual(row["knowledge_candidates_before"], row["knowledge_candidates_after"])
                self.assertEqual(row["rank_device"], "npu")
                if case == "stale":
                    self.assertGreater(row["knowledge_stale"], 0)
                self.assertEqual(row["changed_files"], int(case == "working"))

    def test_npu_fail_closed_without_generator_or_undisclosed_cpu(self):
        def must_not_generate(_packet):
            self.fail("A failed explicit NPU arm must never reach generation")

        def unverified(_focus, _docs, **_kwargs):
            return []

        with bridge.ReviewFixture(case="head") as fixture:
            none = bridge.run_review(fixture, must_not_generate, npu=True)
            self.assertEqual(none["reason"], "npu_ranker_not_configured")
            bad = bridge.run_review(fixture, must_not_generate, npu=True, ranker=unverified)
            self.assertEqual(bad["status"], "unavailable")
            self.assertEqual(bad["reason"], "requested_npu_not_verified")
            self.assertEqual(bad["rank_attempted"], "npu")
            self.assertNotEqual(bad["rank_device"], "cpu")

    def test_warmed_ranker_reuses_the_native_hook_in_a_private_cache(self):
        ranker = bridge.NpuRanker.__new__(bridge.NpuRanker)
        runtime = bridge._bridge()
        ranker.job = runtime
        ranker.module = object()
        ranker.snippet_cache = True
        ranker.warm_verified = True
        before = os.environ.get("LOCALAPPDATA")

        def native(focus, docs, *, project_root, telemetry):
            actual_cache = Path(os.environ["LOCALAPPDATA"])
            self.assertEqual(actual_cache, project_root.parent / "npu-cache")
            self.assertIs(runtime.backends._npu_module(), ranker.module)
            self.assertTrue(actual_cache.is_dir())
            return fake_rank(focus, docs, project_root=project_root, telemetry=telemetry)

        ranker._native_rank = native
        with bridge.ReviewFixture(case="head") as fixture:
            row = bridge.run_review(fixture, lambda _packet: _PASS, npu=True, ranker=ranker)
            self.assertEqual(row["status"], "complete")
            self.assertTrue(row["semantic_query_on_npu"])
        self.assertEqual(os.environ.get("LOCALAPPDATA"), before)
    def test_invalid_or_edit_response_is_not_executed(self):
        proposed_edit = json.dumps({"findings": "_", "edits": [{
            "path": "core/rules.py", "old": "abs(balance)", "new": "print(17)"}]})
        with bridge.ReviewFixture(case="head") as fixture:
            row = bridge.run_review(fixture, lambda _packet: proposed_edit)
            self.assertEqual(row["status"], "invalid_review")
            self.assertFalse(row["quality"]["passed"])
            self.assertEqual(fixture.git("status", "--porcelain=v1"), fixture.baseline)


if __name__ == "__main__":
    unittest.main()
