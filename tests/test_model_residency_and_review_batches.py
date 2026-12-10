
"""No model launches: prove both reservation owners exclude each other."""
from pathlib import Path
import sys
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

    def test_data_is_removed_without_dropping_script_code(self):
        source='<script type="application/json">{"key":"huge-value"}</script>\n<script>check();</script>'
        text,ranges=batches.select_lines("docs/benchmark-comparison.html",source)
        self.assertIn("check();",text)
        self.assertNotIn("huge-value",text)
        self.assertEqual(ranges[0]["start_line"],1)

if __name__=="__main__":
    unittest.main()

