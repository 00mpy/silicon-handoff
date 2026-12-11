"""Check linked review evidence without starting any model."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "package/ReviewBridge/jobs-v2"))
import benchmark_warm_bridge as bench
import benchmark_warm_bridge_variation as variation
from review_evidence import linked_python_windows


class LinkTests(unittest.TestCase):
    def test_links_only_from_visible_calls(self):
        files = {
            "qa/test_totals.py": "from billing.rules import total as actual\n\ndef test_t():\n    assert actual(-1) == 0\n",
            "src/billing/rules.py": "def total(value):\n    return value\n",
            "examples/test_fake.py": "from os import getcwd\ngetcwd()\n",
        }
        self.assertEqual(list(linked_python_windows(files, [("qa/test_totals.py", 1, 4)])),
                         [("qa/test_totals.py", 4, "src/billing/rules.py", 1)])
        self.assertEqual(list(linked_python_windows(files, [("qa/test_totals.py", 1, 3)])), [])
        self.assertEqual(list(linked_python_windows(files, [("examples/test_fake.py", 1, 2)])), [])
        files["billing/rules.py"] = files["src/billing/rules.py"]
        self.assertEqual(list(linked_python_windows(files, [("qa/test_totals.py", 1, 4)])), [])

    def test_qualified_import_does_not_execute_contents(self):
        files = {"tests/test_math.py":"import maths.rules as r\nassert r.adjust(1) == 1\n",
                 "maths/rules.py":"raise RuntimeError('do not execute this file')\ndef adjust(x):\n    return x\n"}
        self.assertEqual(list(linked_python_windows(files, [("tests/test_math.py", 1, 2)])),
                         [("tests/test_math.py", 2, "maths/rules.py", 2)])


@unittest.skipUnless(sys.platform == "win32", "Uses frozen Windows review entry point")
class PacketTests(unittest.TestCase):
    def test_link_cannot_displace_the_test_that_explained_it(self):
        job = bench._bridge()
        files = {"examples/demo.py": "# "+("noise " * 45)+"\n",
                 "tests/test_value.py": "from core.value import calculate\nassert calculate(-3) == 0\n",
                 "core/value.py": "def calculate(x):\n    return abs(x)\n"}
        candidates = [("examples/demo.py", 1, None), ("tests/test_value.py", 1, None)]
        ctx, seen = [], set()
        links, pinned = job.linked_review_pieces(files, candidates, ctx, seen, 430)
        job.support_windows(files, pinned + candidates, ctx, seen, 430, numbered=True)
        packet = "\n".join(ctx)
        self.assertEqual(links, 1)
        self.assertIn("2 |     return abs(x)", packet)
        self.assertIn("2 | assert calculate(-3) == 0", packet)
        self.assertNotIn("examples/demo.py", packet)
        self.assertLessEqual(len(packet), 430)

    def test_more_room_cannot_restore_missing_candidate_but_link_does(self):
        job = bench._bridge()
        with bench.ReviewFixture(case="head") as fixture:
            def trace(**kw):
                return bench.run_review(fixture, variation.stub, **kw)
            with patch.object(job.review_evidence, "linked_python_windows", return_value=()):
                original = trace()
                with patch.object(job, "SUPPORT_CONTEXT_CHARS", 8100):
                    bigger = trace()
            repaired = trace()
        self.assertTrue(original["test_cue"] and bigger["test_cue"])
        self.assertFalse(original["source_cue"])
        self.assertFalse(bigger["source_cue"])
        self.assertTrue(repaired["source_cue"] and repaired["test_cue"])
        self.assertGreater(repaired["linked_source_excerpts"], 0)
        self.assertLessEqual(repaired["support_context_chars"], 2700)
