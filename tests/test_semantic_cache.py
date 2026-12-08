"""Verify the project-local semantic cache without OpenVINO or a model."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                      "package" / "ReviewBridge" / "jobs-v2"))
import semantic_cache


DOCS = [("src/alpha.py", 1, "Fixture content identifier alpha"),
        ("src/beta.py", 4, "Fixture content identifier beta")]
QUERY = "Fixture question about beta"


class RecordingEmbedder:
    def __init__(self):
        self.calls = []

    def __call__(self, text):
        self.calls.append(text)
        return [0.0, 1.0] if "beta" in text.lower() else [1.0, 0.0]


class SemanticCacheTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="silicon-semantic-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "local-cache"
        self.project = self.root / "project-one"
        self.project.mkdir()
        self.embed = RecordingEmbedder()

    def rank(self, docs=DOCS, *, project=None, runtime="synthetic-model-one", query=QUERY):
        return semantic_cache.rank(query, docs, self.embed, cache_dir=self.cache,
                                   project_root=project or self.project, runtime_key=runtime)

    def test_caches_unchanged_candidates_but_reembeds_query_and_changed_window(self):
        initial, cold = self.rank()
        self.assertEqual(initial[0][0:2], ("src/beta.py", 4))
        self.assertEqual(len(self.embed.calls), 3)
        self.assertEqual(cold["semantic_cache_hits"], 0)
        self.assertEqual(cold["semantic_cache_misses"], 2)

        self.embed.calls.clear()
        warm_hits, warm = self.rank()
        self.assertEqual(warm_hits, initial)
        self.assertEqual(len(self.embed.calls), 1)
        self.assertIn(QUERY, self.embed.calls[0])
        self.assertEqual(warm["semantic_cache_hits"], 2)
        self.assertEqual(warm["semantic_cache_misses"], 0)

        self.embed.calls.clear()
        updated = [(DOCS[0][0], DOCS[0][1], "Revised synthetic alpha contents"), DOCS[1]]
        _, changed = self.rank(updated, query="Different fixture question about beta")
        self.assertEqual(changed["semantic_cache_hits"], 1)
        self.assertEqual(changed["semantic_cache_misses"], 1)
        self.assertEqual(len(self.embed.calls), 2)
        self.assertIn("Revised synthetic alpha contents", self.embed.calls[1])

    def test_cached_candidate_never_appears_outside_scope(self):
        self.rank()
        self.embed.calls.clear()
        hits, restricted = self.rank(DOCS[:1])
        self.assertEqual(len(self.embed.calls), 1)
        self.assertEqual(restricted["semantic_candidates"], 1)
        self.assertEqual(restricted["semantic_cache_hits"], 1)
        self.assertEqual([(path, line) for path, line, _ in hits], [("src/alpha.py", 1)])

    def test_cache_is_isolated_by_project_and_runtime(self):
        self.rank()
        other_project = self.root / "project-two"
        other_project.mkdir()
        for options in ({"project": other_project}, {"runtime": "synthetic-model-two"}):
            with self.subTest(options=list(options)):
                self.embed.calls.clear()
                _, separate = self.rank(**options)
                self.assertEqual(separate["semantic_cache_hits"], 0)
                self.assertEqual(separate["semantic_cache_misses"], 2)
                self.assertEqual(len(self.embed.calls), 3)

        db_files = [p for p in self.cache.rglob("*") if p.is_file()]
        self.assertTrue(db_files)
        cache_bytes = b"".join(f.read_bytes() for f in db_files)
        for marker in [QUERY, str(self.project), *[item for path, _, text in DOCS for item in (path, text)]]:
            self.assertNotIn(marker.encode("utf-8"), cache_bytes)

    def test_cache_io_unavailable_does_not_prevent_ranking(self):
        self.cache.write_text("A regular file cannot be a cache directory.", encoding="utf-8")
        hits, stats = self.rank()
        self.assertEqual(hits[0][0:2], ("src/beta.py", 4))
        self.assertEqual(len(self.embed.calls), 3)
        self.assertEqual(stats["semantic_cache"], "unavailable")
        self.assertEqual(stats["semantic_cache_hits"], 0)


if __name__ == "__main__":
    unittest.main()
