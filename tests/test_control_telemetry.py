import json
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package" / "ReviewBridge" / "jobs-v2"))
import ai_telemetry as T


class TelemetryTests(unittest.TestCase):
    def test_rates_are_engine_supplied_and_never_default_to_zero(self):
        entry = {"timings": {"prompt_n": 51, "prompt_per_second": 351.35,
                            "predicted_n": 26, "predicted_per_second": 31.2}}
        self.assertEqual(T.rates_from(entry), {"prompt_per_second": 351.35, "predicted_per_second": 31.2})
        entry["timings"].update(predicted_n=0, prompt_per_second=float("nan"))
        self.assertEqual(T.rates_from(entry), {})
        entry.update(error="server error", timings={"predicted_n": 1, "predicted_per_second": 22})
        self.assertEqual(T.decode_metrics(json.dumps(entry)), {})

    def test_fragmented_sse_keeps_metrics_and_receipt_marker(self):
        class Observer:
            rows = []
            def observe(self, value): self.rows.append(T.rates_from(value))
        ob = Observer()
        p = T.StreamMetrics(ob)
        wire = (b'data: {"choices":[{"finish_reason":null}],"timings":{"prompt_n":5,'
                b'"prompt_per_second":200,"predicted_n":4,"predicted_per_second":20}}\r\n\r\n'
                b'data: {"choices":[{"finish_reason":"stop"}]}\r\n\r\ndata: [DONE]\r\n\r\n')
        for index in range(0, len(wire), 7):
            p.feed(wire[index:index + 7])
        self.assertEqual(ob.rows[0], {"prompt_per_second": 200, "predicted_per_second": 20})
        self.assertTrue(p.final and p.done and not p.failed)
        p.feed(b'data: {"error":"irrelevant"}\n\n')
        self.assertTrue(p.failed)

    def test_file_is_sanitised_and_removed_after_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            note = T.Observation("broker", "C:\\secret\\private.gguf", directory=path)
            note.phase("ingest", engine_pid=25)
            note.observe({"prompt": "private", "content": "private", "Authorization": "secret",
                          "timings": {"prompt_n": 21, "prompt_per_second": 120,
                                      "predicted_n": 4, "predicted_per_second": 23}})
            active = next(path.glob("broker-*.json"))
            row = json.loads(active.read_text())
            self.assertIsNone(row["model"])
            self.assertEqual(row["state"], "generating")
            self.assertNotRegex(active.read_text(), "private|Authorization|secret")
            note.finish()
            note.close()
            self.assertFalse(active.exists())
            self.assertEqual(json.loads((path / "last-broker.json").read_text())["state"], "complete")

    def test_no_final_timings_does_not_create_generation_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            note = T.Observation("broker", directory=path)
            note.phase("loading")
            note.finish()
            note.close()
            self.assertEqual(list(path.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
