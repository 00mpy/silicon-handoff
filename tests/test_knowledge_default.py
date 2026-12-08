"""Runtime-scoped knowledge policy with no model or repository access."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if os.name == "nt":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/ReviewBridge/jobs-v2"))
    import job


@unittest.skipUnless(os.name == "nt", "The bridge is Windows-only.")
class KnowledgeDefaultTests(unittest.TestCase):
    def test_marker_disables_default_only_per_runtime(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            params = {"action": "review", "focus": "verify default evidence"}
            with patch.object(job, "HERE", root), patch.object(job, "inner") as inner:
                job.run(params)
                self.assertEqual(inner.call_args.kwargs, {"knowledge_mode": "on"})
                marker = root / "knowledge-default-off"
                marker.write_text("knowledge-default-off v1", encoding="ascii")
                job.run(params)
                self.assertEqual(inner.call_args.kwargs, {})
                job.run({**params, "knowledge": "on"})
                self.assertEqual(inner.call_args.kwargs, {"knowledge_mode": "on"})
                marker.unlink()
                job.run(params)
                self.assertEqual(inner.call_args.kwargs, {"knowledge_mode": "on"})


if __name__ == "__main__":
    unittest.main()
