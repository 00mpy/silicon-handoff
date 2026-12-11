
"""No model launches: prove both reservation owners exclude each other."""
from pathlib import Path
import sys
import tempfile
from contextlib import nullcontext
from types import SimpleNamespace
import threading
import unittest
import uuid
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"package/ReviewBridge/jobs-v2"))
sys.path.insert(0,str(ROOT/"scripts"))
import residency_gate as gate
import benchmark_warm_engine as benchmark
import review_local_batches as batches

@unittest.skipUnless(sys.platform=="win32","Windows named reservation")
class SharedReservation(unittest.TestCase):
    def test_benchmark_blocks_apex_then_releases(self):
        name=r"Local\SHReviewTest-"+uuid.uuid4().hex
        with patch.object(benchmark,"_ENGINE_MUTEX_NAME",name):
            with benchmark._single_engine():
                with self.assertRaises(gate.SlotUnavailable):
                    gate.Reservation(name)
            with gate.Reservation(name):
                pass

    def test_apex_blocks_benchmark_and_another_thread_releases(self):
        name=r"Local\SHReviewTest-"+uuid.uuid4().hex
        with patch.object(benchmark,"_ENGINE_MUTEX_NAME",name):
            with gate.Reservation(name) as guard:
                with self.assertRaises(benchmark.EngineError):
                    with benchmark._single_engine():
                        self.fail("a second engine slot was granted")
                idle_thread=threading.Thread(target=guard.close)
                idle_thread.start()
                idle_thread.join(8)
                self.assertFalse(idle_thread.is_alive())
                with benchmark._single_engine():
                    pass


class ReviewReceipts(unittest.TestCase):
    def test_refuses_incorrect_receipt_order(self):
        with self.assertRaises(ValueError):
            batches.assert_prefix([{"id":"second","status":"reviewed"}],["first","second"])

    def test_only_reports_evidence_in_a_supplied_slice(self):
        lines=[{"path":"src/main.py","first":10,"last":20}]
        values={"findings":[{"file":"src/main.py","line":12,"issue":"real evidence"},
                            {"file":"src/main.py","line":9,"issue":"out of range"}]}
        self.assertEqual(batches.cleaned_findings(values,lines),values["findings"][:1])

    def test_capped_reply_requires_a_complete_in_range_result(self):
        ranges = [{"path": "src/main.py", "first": 10, "last": 20}]
        def turn(text):
            return {"finish_reason": "length", "message": {"content": text}}
        good = '{"findings":[{"file":"src/main.py","line":12,"issue":"Concrete issue."}]}'
        self.assertEqual(batches.completed_findings(turn(good), ranges)[0]["line"], 12)
        for bad in (good[:-1], good.replace('"line":12', '"line":21'),
                    good.replace('"file":"src/main.py"', '"file":"other.py"'),
                    '{"findings":[{}]}'):
            with self.subTest(bad=bad), self.assertRaises(batches.ReviewOutputError):
                batches.completed_findings(turn(bad), ranges)
        attempted_tool = {"finish_reason": "stop", "message": {"content": good, "tool_calls": [{}]}}
        with self.assertRaises(batches.ReviewOutputError):
            batches.completed_findings(attempted_tool, ranges)

    def test_both_runtime_routes_use_the_installed_local_broker(self):
        from unittest.mock import Mock
        request = Mock(return_value={"choices": [{"finish_reason": "stop",
                                                   "message": {"content": '{"findings":[]}'}}]})
        bridge = SimpleNamespace(MANAGED=12345, ALIAS="bonsai", request=request)
        batch = {"ranges": [{"path": "src/main.py", "first": 1, "last": 1}], "source": "test"}
        for family, effort in (("apex-local-ai", "off"), ("silicon-handoff", "none")):
            self.assertEqual(batches.infer(bridge, "bonsai", {"service": family}, batch, 384), [])
            port, endpoint, payload = request.call_args.args
            self.assertEqual((port, endpoint), (bridge.MANAGED, "/v1/chat/completions"))
            self.assertEqual(payload["reasoning_effort"], effort)
            self.assertEqual(payload["max_tokens"], 384)
            self.assertEqual(payload["response_format"]["type"], "json_schema")
            self.assertNotIn("tools", payload)
        with self.assertRaises(batches.ReviewOutputError):
            batches.infer(bridge, "other", {"service": "silicon-handoff"}, batch, 384)
        self.assertEqual(request.call_count, 2)

    def test_broker_availability_is_distinguishable_from_active_review(self):
        self.assertEqual(batches.wait_reason(None, "bonsai"), "broker_offline")
        self.assertEqual(batches.wait_reason({"model": "other"}, "bonsai"), "different_model_loaded")
        self.assertEqual(batches.wait_reason({"model": "bonsai", "active": 1}, "bonsai"), "broker_busy")
        self.assertEqual(batches.wait_reason({"paused": True}, "bonsai"), "broker_paused")
        self.assertIsNone(batches.wait_reason({"model": "bonsai", "model_state": "loaded"}, "bonsai"))

    def test_progress_write_failure_does_not_repeat_saved_receipt(self):
        from unittest.mock import Mock
        ranges = [{"path": "example.py", "first": 1, "last": 1}]
        packet = {"id": "first", "ranges": ranges, "source": "value = 1"}
        bridge = SimpleNamespace(BackendError=RuntimeError, broker_status=lambda: {"model": "bonsai"})
        job = SimpleNamespace(JobError=RuntimeError, joblock=nullcontext)
        def write_progress(out, state):
            if state["phase"] == "batch_saved":
                raise OSError("synthetic disk write failure")
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(jobs_root=Path(tmp), out=Path(tmp), limit=None,
                                   wait_seconds=1, model="bonsai")
            original_path = sys.path[:]
            try:
                with patch.dict(sys.modules, {"backends": bridge, "job": job}), \
                     patch.object(batches, "infer", Mock(return_value=[])) as infer, \
                     patch.object(batches, "save_progress", side_effect=write_progress):
                    with self.assertRaises(OSError):
                        batches.execute(args, "head", {}, [packet], "plan")
                    self.assertEqual(infer.call_count, 1)
                rows = batches.read_receipts(Path(tmp) / "batches.jsonl")
                self.assertEqual([(row["id"], row["status"]) for row in rows], [("first", "reviewed")])
                with patch.dict(sys.modules, {"backends": bridge, "job": job}), \
                     patch.object(batches, "infer", Mock()) as infer:
                    batches.execute(args, "head", {}, [packet], "plan")
                    infer.assert_not_called()
            finally:
                sys.path[:] = original_path

    def test_data_is_removed_without_dropping_script_code(self):
        source='<script type="application/json">{"key":"huge-value"}</script>\n<script>check();</script>'
        text,ranges=batches.select_lines("docs/benchmark-comparison.html",source)
        self.assertIn("check();",text)
        self.assertNotIn("huge-value",text)
        self.assertEqual(ranges[0]["start_line"],1)

if __name__=="__main__":
    unittest.main()

