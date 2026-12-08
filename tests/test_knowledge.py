"""Contract tests for the optional, snapshot-only decision references."""
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "silicon_handoff_knowledge", ROOT / "package/ReviewBridge/jobs-v2/knowledge.py"
)
kg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kg)

SOURCE = "src/service.py"
TEST = "tests/test_service.py"
IMPLEMENTATION = "def release_idle("
ASSERTION = "def test_protects_active_stream("


def decision(ident="idle-release", keyword="idle model", source=SOURCE, test=TEST):
    return {
        "id": ident,
        "title": "Documented decision description",
        "keywords": [keyword],
        "source": [{"path": source, "anchor": IMPLEMENTATION}],
        "tests": [{"path": test, "anchor": ASSERTION}],
    }


def payload(*decisions):
    return json.dumps({"version": 1, "decisions": list(decisions)})


def source_map(source=SOURCE, test=TEST):
    return {source: "# preliminary line\n" + IMPLEMENTATION + "):\n",
            test: ASSERTION + "):\n"}


def result(status, *, hits=None, matched=0, stale=0):
    return {"status": status, "hits": [] if hits is None else hits,
            "matched": matched, "stale": stale}


class DecisionReferences(unittest.TestCase):
    def test_optional_states(self):
        self.assertEqual(kg.select(None, {}, "", ()), result("missing"))
        self.assertEqual(kg.select("", {}, "", ()), result("invalid"))
        self.assertEqual(kg.select(payload(), {}, "idle model", ()), result("no-match"))

    def test_strong_bounded_phrase_not_a_single_word_or_substring(self):
        text = payload(decision())
        sources = source_map()
        for focus in ("idle", "model", "idleness models", "idle GPU model", "idlex model"):
            with self.subTest(focus=focus):
                self.assertEqual(kg.select(text, sources, focus, ()), result("no-match"))
        for focus in ("Check IDLE-model behaviour", "investigate ＩＤＬＥ   model"):
            with self.subTest(focus=focus):
                self.assertEqual(kg.select(text, sources, focus, ()), result(
                    "matched", hits=[(SOURCE, 2, None), (TEST, 1, None)], matched=1
                ))

    def test_exact_changed_reference_works_without_a_phrase(self):
        text = payload(decision())
        for paths in ([SOURCE], [TEST]):
            with self.subTest(paths=paths):
                self.assertEqual(kg.select(text, source_map(), "", paths)["matched"], 1)
        for paths in ([SOURCE.upper()], ["other/service.py"], [SOURCE + ".md"], [kg.MANIFEST]):
            with self.subTest(paths=paths):
                self.assertEqual(kg.select(text, source_map(), "", paths), result("no-match"))

    def test_anchors_follow_lines_not_historical_line_numbers(self):
        text = payload(decision())
        sources = source_map()
        sources[SOURCE] = "\n\n\n" + sources[SOURCE].replace("\n", "\r\n")
        self.assertEqual(kg.select(text, sources, "idle model", ())["hits"],
                         [(SOURCE, 5, None), (TEST, 1, None)])

    def test_absent_moved_outside_snapshot_or_ambiguous_anchors_fail_closed(self):
        text = payload(decision())
        for bad_test in ("unrelated change", ASSERTION + "\n" + ASSERTION, None):
            with self.subTest(bad_test=bad_test):
                sources = source_map()
                if bad_test is None:
                    del sources[TEST]
                else:
                    sources[TEST] = bad_test
                self.assertEqual(kg.select(text, sources, "idle model", ()),
                                 result("no-match", stale=1))
                self.assertEqual(kg.select(text, sources, "not related", ()), result("no-match"))

    def test_manifest_cannot_make_excluded_content_eligible_or_reference_itself(self):
        tracked = source_map()
        outside_scope = decision(test="private/test_unused.py")
        self.assertEqual(kg.select(payload(outside_scope), tracked, "", [SOURCE]),
                         result("no-match", stale=1))
        self.assertEqual(kg.select(payload(decision(source=kg.MANIFEST)), tracked, "", ()),
                         result("invalid"))
        for path in ("./a.py", "../a.py", "/a.py", "src//a.py", "src\\a.py", "x:/src/a.py"):
            with self.subTest(path=path):
                self.assertEqual(kg.select(payload(decision(source=path)), tracked, "", ()),
                                 result("invalid"))

    def test_stale_decisions_do_not_crowd_out_valid_ones(self):
        missing = decision("unavailable", test="tests/test_excluded.py")
        text = payload(missing, decision())
        self.assertEqual(kg.select(text, source_map(), "idle model", ()), result(
            "matched", hits=[(SOURCE, 2, None), (TEST, 1, None)], matched=1, stale=1
        ))

    def test_rank_exact_change_first_and_bound_deduplicate_and_stabilise_output(self):
        entries = [decision(letter, "idle model", f"src/{letter}.py", f"tests/test_{letter}.py")
                   for letter in "cba"]
        sources = {}
        for entry in entries:
            sources.update(source_map(entry["source"][0]["path"], entry["tests"][0]["path"]))
        # Change "c" to outrank "a", even though the ID would sort last.
        changed = ["src/c.py"]
        expected = result("matched", matched=3,
                          hits=[("src/c.py", 2, None), ("tests/test_c.py", 1, None),
                                ("src/a.py", 2, None), ("tests/test_a.py", 1, None)])
        self.assertEqual(kg.select(payload(*entries), sources, "idle model", changed), expected)
        self.assertEqual(kg.select(payload(*reversed(entries)), sources, "idle model", changed),
                         expected)
        same_ref = payload(decision("a"), decision("b"))
        self.assertEqual(kg.select(same_ref, source_map(), "idle model", ())["hits"],
                         [(SOURCE, 2, None), (TEST, 1, None)])

    def test_rejects_malformed_duplicate_unknown_and_overlarge_inputs(self):
        good = payload(decision())
        duplicate_nested = good.replace('"path": "src/service.py"',
                                        '"path": "src/service.py", "path": "src/second.py"')
        root_extra = good.replace('"version": 1', '"version": 1, "extra": 1')
        distinct = [decision(f"d{i}") for i in range(kg.MAX_DECISIONS + 1)]
        samples = (
            good.replace('"version": 1', '"version": true'),
            good.replace('"version": 1', '"version": 2'),
            good.replace('"version": 1', '"version": 1, "version": 1'),
            good.replace('"version": 1', '"version": NaN'),
            good.replace(IMPLEMENTATION, ""),
            good.replace(IMPLEMENTATION, "blank\\nline"),
            duplicate_nested, root_extra, payload(decision(), decision()), payload(*distinct),
            payload(decision(keyword="model")), payload(decision(keyword="the model")),
            payload(dict(decision(), keywords=["Idle Model", "idle-model"])),
            payload(dict(decision(), source=[])), payload(dict(decision(), tests=[])),
            good + (" " * kg.MAX_MANIFEST), "\U0001f332" * (kg.MAX_MANIFEST // 4 + 1),
            "[" * 1_100 + "]" * 1_100,
        )
        for i, value in enumerate(samples):
            with self.subTest(case=i):
                self.assertEqual(kg.select(value, source_map(), "idle model", ()), result("invalid"))

    def test_result_contains_only_locations_and_counters(self):
        marker = "example sensitive prose not for prompts"
        custom = dict(decision(), title=marker)
        custom["keywords"] = [marker]
        self.assertEqual(kg.select(payload(custom), source_map(), marker, ()), result(
            "matched", hits=[(SOURCE, 2, None), (TEST, 1, None)], matched=1
        ))
        native = json.dumps({"version": 1, "decisions": [{"private_text": marker}]})
        self.assertEqual(kg.select(native, {}, marker, ()), result("invalid"))

    def test_bundled_examples_resolve_against_actual_repository_sources(self):
        manifest = (ROOT / kg.MANIFEST).read_text(encoding="utf-8")
        expected = {
            "broker ownership": (
                "package/ReviewBridge/jobs-v2/service-manager/common.py",
                "package/ReviewBridge/jobs-v2/service-manager/test_service.py",
            ),
            "idle release": (
                "package/ReviewBridge/jobs-v2/service-manager/service.py",
                "package/ReviewBridge/jobs-v2/service-manager/test_service.py",
            ),
            "activity privacy": ("scripts/build_repo_activity.py", "tests/test_build_repo_activity.py"),
        }
        sources = {path: (ROOT / path).read_text(encoding="utf-8")
                   for paths in expected.values() for path in paths}
        for focus, paths in expected.items():
            with self.subTest(focus=focus):
                found = kg.select(manifest, sources, focus, ())
                self.assertEqual((found["status"], found["matched"], found["stale"]),
                                 ("matched", 1, 0))
                self.assertEqual(tuple(path for path, _, _ in found["hits"]), paths)
                self.assertTrue(all(line > 0 and hint is None for _, line, hint in found["hits"]))
                if focus == "idle release":
                    path, line, _ = found["hits"][0]
                    self.assertIn("not self.active", sources[path].splitlines()[line - 1])


if __name__ == "__main__":
    unittest.main()
