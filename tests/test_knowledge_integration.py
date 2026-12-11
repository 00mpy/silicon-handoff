"""Exercise Knowledge Graph wiring with a disposable Git repo and no model services.

Windows: python -B -m unittest discover -s tests -p test_knowledge_integration.py -v
The fixture never relies on a real project registry, model, or user files.
"""
from contextlib import ExitStack, contextmanager, redirect_stdout
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


BRIDGE = Path(__file__).resolve().parents[1] / "package" / "ReviewBridge" / "jobs-v2"
if os.name == "nt":
    sys.path.insert(0, str(BRIDGE))
    import job
    import knowledge

ENTRY = "app/cli.py"
POLICY = "core/rules.py"
REGRESSION = "qa/test_rules.py"
MANIFEST = "guides/knowledge-graph.json"
FOCUS = "Compare ledger reconciliation behavior."
TAIL_MARKER = "Optional tail context remained available."
TITLE = "Discard this non-evidence title"
KEYWORD = "Deliberately unrelated wording"
POLICY_LINE = "def settle_credit(balance):"
REGRESSION_LINE = "def test_credit_clamps_negative_balances():"
# The code and assertion are the evidence, not just file names or manifest metadata.
EVIDENCE = {
    POLICY: (2, POLICY_LINE, "return max(0, balance)"),
    REGRESSION: (3, REGRESSION_LINE, "assert settle_credit(-3) == 0"),
}


def _git_path():
    return shutil.which("git") or (
        str(path) if (path := Path(os.environ.get("ProgramFiles", ".")) / "Git/cmd/git.exe").is_file()
        else None
    )


def manifest(test_path=REGRESSION, source_anchor=POLICY_LINE, title=TITLE, keyword=KEYWORD):
    return json.dumps({"version": 1, "decisions": [{
        "id": "rules-evidence", "title": title, "keywords": ["ledger reconciliation", keyword],
        "source": [{"path": POLICY, "anchor": source_anchor}],
        "tests": [{"path": test_path, "anchor": REGRESSION_LINE}],
    }]})


def write(root, name, source):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8", newline="\n")


class Fixture:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.repo = self.root / "synthetic-review"
        self.runtime = self.root / "bridge-scratch"
        self.repo.mkdir()
        self.runtime.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic Fixture")
        self.git("config", "user.email", "fixture@users.noreply.github.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.autocrlf", "false")
        write(self.repo, ENTRY, "def run():\n    return 7\n")
        write(self.repo, POLICY, "# Local policy.\n" + POLICY_LINE + "\n    return max(0, balance)\n")
        write(self.repo, REGRESSION, "from core.rules import settle_credit\n\n"
              + REGRESSION_LINE + "\n    assert settle_credit(-3) == 0\n")
        write(self.repo, MANIFEST, manifest())
        # Repeated search terms make lexical retrieval spend its support budget on
        # plausible distractions, none of which implement or test the policy.
        for i in range(6):
            write(self.repo, f"examples/demo_{i}.py",
                  ("# compare ledger reconciliation dashboard statistics examples extra\n" * 300))
        # Ranks beyond the first eight windows, but is short enough for the
        # broad packet's remaining budget. Its presence tests actual selection.
        write(self.repo, "examples/demo_00_tail.py",
              "# compare ledger reconciliation. " + TAIL_MARKER + "\n")
        self.git("add", "--", ".")
        self.git("commit", "-qm", "Create the synthetic baseline")
        write(self.repo, ENTRY, "def run():\n    return 9\n")

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
        return subprocess.run([_git_path(), "-C", str(self.repo), "-c", "core.hooksPath=NUL",
                               "-c", "core.fsmonitor=false", *args], env=env, check=True,
                              capture_output=True, timeout=20).stdout

    @contextmanager
    def bridge(self, model=True, npu_runner=None):
        packets, mapped, persisted = [], [], []

        def unavailable(*_args, **_kwargs):
            raise AssertionError("A CPU metadata request reached a model or GPU/NPU backend.")

        def fake_headless(_port, packet, _runtime):
            packets.append(packet)
            return json.dumps({"findings": "Synthetic review only.", "edits": []})

        def graph_build(workspace, sources, env):
            mapped.append(tuple(sources))
            # The real code map uses source metadata, with its built-in fallback
            # if no optional tool is installed.
            return real_graph(workspace, sources, env)

        def record(*args):
            persisted.append(args)

        def repo_for(project):
            if project != "synthetic-review":
                raise job.ss.old.UserError("Fixture project was not registered.")
            return self.repo

        @contextmanager
        def fake_server(_device, _scratch):
            yield 1

        real_graph = job.graph.build
        with ExitStack() as stack:
            for target, attribute, value in (
                (job, "HERE", self.runtime),
                (job, "REPORTS", self.runtime / "results"),
                (job.ss.old, "repo_for", repo_for),
                (job.graph, "build", graph_build if model else unavailable),
                (job.backends, "warm_hint", (lambda _device: True) if model else unavailable),
                (job.backends, "server", fake_server if model else unavailable),
                (job.backends, "headless", fake_headless if model else unavailable),
                (job.backends, "npu", npu_runner if model and npu_runner else unavailable),
                (job.backends, "raw", unavailable),
                (job.routing, "record", record),
                (job.routing, "history", lambda _bucket: []),
            ):
                stack.enter_context(patch.object(target, attribute, value))
            yield packets, mapped, persisted

    @staticmethod
    def request(**kwargs):
        return {"action": "review", "project": "synthetic-review", "scope": "working",
                "hardware": "cpu", "focus": FOCUS, **kwargs}


def fake_lexical_npu(_focus, windows, *, telemetry, **_cache_options):
    """Simulate a verified backend with deterministic ordering; no hardware is used."""
    telemetry["semantic_query_on_npu"] = True
    return [(path, line, None) for path, line, _ in windows[:8]]


def supporting(packet):
    return packet.split("\n--- supporting excerpts ---\n", 1)[1].removesuffix("\n</SOURCE>")


def found_evidence(packet):
    context = supporting(packet)
    headings = list(re.finditer(r"^([^:\n]+):([1-9]\d*)(?: \(excerpt starts at ([1-9]\d*)\))?\n",
                                context, re.MULTILINE))
    seen = set()
    for i, heading in enumerate(headings):
        path, line, start = heading.groups()
        if path not in EVIDENCE:
            continue
        expected, anchor, body = EVIDENCE[path]
        end = headings[i + 1].start() if i + 1 < len(headings) else len(context)
        lines = context[heading.end():end].splitlines()
        first = int(start or line)
        numbered = list(re.finditer(r"^([1-9]\d*) \| ([^\n]*)$", "\n".join(lines), re.MULTILINE))
        if len(numbered) != len(lines) or any(
            int(entry[1]) != first + i for i, entry in enumerate(numbered)
        ):
            continue
        by_line = {int(entry[1]): entry[2] for entry in numbered}
        if by_line.get(expected) == anchor and any(
            pos > expected and src.strip() == body for pos, src in by_line.items()
        ):
            seen.add(path)
    return [f"{path}:{gold[0]}" for path, gold in EVIDENCE.items() if path in seen]


@unittest.skipUnless(os.name == "nt" and _git_path(), "requires Windows and Git")
class KnowledgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="silicon-knowledge-test-")
        self.addCleanup(temp.cleanup)
        self.fixture = Fixture(temp.name)

    def inspect(self, scope="working", **kwargs):
        with self.fixture.bridge(model=False):
            return job.run(self.fixture.request(action="knowledge", scope=scope, **kwargs), show=True)

    def test_default_review_matches_explicit_on_and_off_ignores_manifest_changes(self):
        baseline_tree = self.fixture.git("status", "--porcelain=v1")
        with self.fixture.bridge() as (packets, mapped, _):
            default = job.run(self.fixture.request())
            explicit_on = job.run(self.fixture.request(knowledge="on"))
            explicit_off = job.run(self.fixture.request(knowledge="off"))
        self.assertEqual(len(packets), 3)
        self.assertEqual(packets[0], packets[1])
        self.assertEqual(default["snapshot"], explicit_on["snapshot"])
        self.assertEqual(default["knowledge_status"], "matched")
        self.assertEqual(default["changed_files"], explicit_off["changed_files"])
        self.assertNotIn("knowledge_status", explicit_off)
        self.assertEqual(found_evidence(packets[0]), [f"{POLICY}:2", f"{REGRESSION}:3"])
        self.assertEqual(found_evidence(packets[2]), [])
        self.assertTrue(all(MANIFEST not in files for files in mapped))
        self.assertEqual(self.fixture.git("status", "--porcelain=v1"), baseline_tree)

        write(self.fixture.repo, MANIFEST, manifest(title="A different ordinary title"))
        with self.fixture.bridge() as (after, _, _):
            ignored = job.run(self.fixture.request(knowledge="off"))
        self.assertEqual(after, packets[2:3])
        self.assertEqual(ignored["snapshot"], explicit_off["snapshot"])

    def test_on_keeps_diff_separate_and_cites_bounded_source_and_test_without_prose(self):
        before_tree = self.fixture.git("status", "--porcelain=v1")
        fake_rank = Mock(side_effect=fake_lexical_npu)
        with self.fixture.bridge(npu_runner=fake_rank) as (packets, mapped, _):
            off = job.run(self.fixture.request(hardware="auto", knowledge="off"))
            on = job.run(self.fixture.request(hardware="auto", knowledge="on"))
        self.assertEqual(len(packets), 2)
        baseline, assisted = packets
        self.assertEqual(baseline.split("\n--- supporting excerpts ---\n", 1)[0],
                         assisted.split("\n--- supporting excerpts ---\n", 1)[0])
        self.assertEqual(off["changed_files"], on["changed_files"])
        self.assertEqual(off["omitted_from_packet"], on["omitted_from_packet"])
        self.assertFalse(on["knowledge_search_narrowed"])
        self.assertEqual(on["knowledge_candidates_before"], on["knowledge_candidates_after"])
        self.assertEqual(fake_rank.call_count, 2)
        self.assertEqual(fake_rank.call_args_list[0].args, fake_rank.call_args_list[1].args)
        self.assert_npu_route(on)
        self.assert_npu_route(off)
        self.assertIn(TAIL_MARKER, supporting(assisted))
        self.assertEqual(on["knowledge_excerpts"], 2)
        self.assertLessEqual(on["knowledge_context_chars"], 900)
        self.assertIn("+    return 9", assisted)
        self.assertIn("-    return 7", assisted)
        self.assertTrue(all(MANIFEST not in files for files in mapped))
        for marker in (TITLE, KEYWORD, MANIFEST, "rules-evidence"):
            self.assertNotIn(marker, assisted)
        self.assertLessEqual(len(supporting(assisted)), 2700)
        self.assertEqual(found_evidence(baseline), [])
        self.assertEqual(found_evidence(assisted), [f"{POLICY}:2", f"{REGRESSION}:3"])
        self.assertEqual(self.fixture.git("status", "--porcelain=v1"), before_tree)

    def test_strong_head_match_narrows_only_optional_windows_under_auto_routing(self):
        fake_rank = Mock(side_effect=fake_lexical_npu)
        args = self.fixture.request(scope="head", hardware="auto")
        with self.fixture.bridge(npu_runner=fake_rank) as (packets, mapped, history):
            default = job.run(args)
            broad = job.run(dict(args, knowledge="off"))
            narrow = job.run(dict(args, knowledge="on"))
        self.assertEqual(len(packets), 3)
        self.assertEqual(packets[0], packets[2])
        self.assertEqual(default["knowledge_search_narrowed"], narrow["knowledge_search_narrowed"])
        self.assertEqual(default["rank_device"], narrow["rank_device"])
        self.assertEqual(fake_rank.call_count, 3)
        default_call, broad_call, narrow_call = fake_rank.call_args_list
        self.assertEqual(default_call.args[1], narrow_call.args[1])
        broad_windows = broad_call.args[1]
        narrow_windows = narrow_call.args[1]
        self.assertEqual(len(broad_windows), narrow["knowledge_candidates_before"])
        self.assertEqual(len(narrow_windows), narrow["knowledge_candidates_after"])
        self.assertTrue(narrow["knowledge_search_narrowed"])
        self.assertLess(narrow["knowledge_candidates_after"], len(broad_windows))
        self.assertLessEqual(narrow["knowledge_candidates_after"], 12)
        self.assert_npu_route(broad)
        self.assert_npu_route(narrow)
        self.assertEqual(narrow["engine"], broad["engine"])  # generation unchanged
        self.assertEqual(narrow["changed_files"], 0)
        self.assertEqual(broad["omitted_from_packet"], narrow["omitted_from_packet"])
        self.assertEqual(broad["graph_nodes"], narrow["graph_nodes"])
        self.assertEqual(broad["graph_edges"], narrow["graph_edges"])
        self.assertEqual(mapped[0], mapped[1])
        self.assertEqual(mapped[1], mapped[2])
        self.assertTrue(all(path in mapped[2] for path in (POLICY, REGRESSION, "examples/demo_00_tail.py")))
        self.assertTrue(history[-1][0].endswith("/knowledge-v1"))
        split = "\n--- supporting excerpts ---\n"
        self.assertEqual(packets[1].split(split, 1)[0], packets[2].split(split, 1)[0])
        self.assertIn(TAIL_MARKER, supporting(packets[1]))
        self.assertNotIn(TAIL_MARKER, supporting(packets[2]))
        self.assertEqual(found_evidence(packets[2]), [f"{POLICY}:2", f"{REGRESSION}:3"])

    def test_head_no_match_stale_and_multiple_matches_keep_full_candidates(self):
        fixture = self.fixture
        args = fixture.request(scope="head", hardware="auto")
        for state, matched, stale in (
            ("unmatched", 0, 0), ("stale", 0, 1), ("multiple", 2, 0), ("mixed", 1, 1)
        ):
            with self.subTest(state=state):
                decision = json.loads(manifest())["decisions"][0]
                second = json.loads(manifest())["decisions"][0]
                second["id"] = "second-rules-evidence"
                if state == "unmatched":
                    decision["keywords"] = ["different department"]
                if state == "stale":
                    decision["source"][0]["anchor"] = "Moved policy anchor"
                if state == "mixed":
                    second["source"][0]["anchor"] = "Moved policy anchor"
                rows = [decision, second] if state in ("multiple", "mixed") else [decision]
                write(fixture.repo, MANIFEST, json.dumps({"version": 1, "decisions": rows}))
                fixture.git("add", "--", MANIFEST)
                fixture.git("commit", "-qm", "Change synthetic decision coverage")
                fake_rank = Mock(side_effect=fake_lexical_npu)
                with fixture.bridge(npu_runner=fake_rank) as (packets, mapped, _):
                    job.run(dict(args, knowledge="off"))
                    on = job.run(dict(args, knowledge="on"))
                self.assertEqual(on["knowledge_matched"], matched)
                self.assertEqual(on["knowledge_stale"], stale)
                self.assertIs(on["knowledge_search_narrowed"], False)
                self.assertEqual(fake_rank.call_count, 2)
                self.assertEqual(fake_rank.call_args_list[0].args, fake_rank.call_args_list[1].args)
                broad_windows = fake_rank.call_args.args[1]
                self.assertEqual(len(broad_windows), on["knowledge_candidates_before"])
                self.assertEqual(len(broad_windows), on["knowledge_candidates_after"])
                self.assertEqual(mapped[0], mapped[1])
                if matched == 0:
                    self.assertEqual(packets[0], packets[1])

    def test_explicit_npu_rank_and_cpu_hardware_keep_unrestricted_search(self):
        fixture = self.fixture
        base = fixture.request(scope="head")
        direct = dict(base, hardware="mixed", rank="npu", engine="cpu", schedule="serial")
        fake_rank = Mock(side_effect=fake_lexical_npu)
        with fixture.bridge(npu_runner=fake_rank) as (packets, _, _):
            baseline = job.run(dict(direct, knowledge="off"))
            forced = job.run(dict(direct, knowledge="on"))
            explicit_cpu = job.run(dict(base, hardware="cpu", knowledge="on"))
        self.assertEqual(fake_rank.call_count, 2)
        self.assertEqual(fake_rank.call_args_list[0].args, fake_rank.call_args_list[1].args)
        self.assertEqual(baseline["rank_device"], "npu")
        self.assertEqual(forced["rank_device"], "npu")
        self.assertEqual(explicit_cpu["rank_device"], "cpu")
        self.assertEqual(explicit_cpu["rank_requested"], "cpu")
        self.assertEqual(explicit_cpu["rank_attempted"], "cpu")
        self.assert_npu_route(forced)
        for result in (forced, explicit_cpu):
            self.assertFalse(result["knowledge_search_narrowed"])
            self.assertEqual(result["knowledge_candidates_before"], len(fake_rank.call_args.args[1]))
            self.assertEqual(result["knowledge_candidates_after"], result["knowledge_candidates_before"])
        self.assertTrue(all(TAIL_MARKER in supporting(packet) for packet in packets))

    def assert_npu_route(self, result):
        self.assertEqual(result["rank_requested"], "npu")
        self.assertEqual(result["rank_attempted"], "npu")
        self.assertEqual(result["rank_device"], "npu")
        self.assertNotIn("rank_fallback", result)

    def test_auto_attempts_npu_for_tiny_rank_review_and_mixed_auto(self):
        fixture = self.fixture
        fixture.git("rm", "-qr", "--", "examples")
        fixture.git("commit", "-qm", "Limit candidate set to a tiny project")
        fake_rank = Mock(side_effect=fake_lexical_npu)
        with fixture.bridge(npu_runner=fake_rank) as (packets, _, _):
            ranked = job.run(fixture.request(action="rank", scope="head", hardware="auto"))
            reviewed = job.run(fixture.request(scope="head", hardware="auto", knowledge="on"))
            mixed = job.run(fixture.request(scope="head", hardware="mixed",
                                            engine="cpu", rank="auto", schedule="serial"))
        self.assertEqual(len(packets), 2)
        self.assertEqual(fake_rank.call_count, 3)
        self.assertTrue(all(0 < len(call.args[1]) < 12 for call in fake_rank.call_args_list))
        for result in (ranked, reviewed, mixed):
            self.assert_npu_route(result)
        self.assertFalse(reviewed["knowledge_search_narrowed"])  # Nothing sizeable to remove.
        self.assertTrue(found_evidence(packets[0]))

    def test_unavailable_auto_npu_falls_back_with_separate_requested_attempted_actual(self):
        fixture = self.fixture
        failure = job.BackendError("Synthetic unavailable NPU marker")
        unavailable = Mock(side_effect=failure)
        with fixture.bridge(npu_runner=unavailable) as (packets, _, recorded):
            ranked = job.run(fixture.request(action="rank", scope="head", hardware="auto"))
            narrow = job.run(fixture.request(scope="head", hardware="auto", knowledge="on"))
            mixed = job.run(fixture.request(scope="working", hardware="mixed",
                                            engine="cpu", rank="auto", schedule="serial"))
            with self.assertRaises(job.JobError):
                job.run(fixture.request(action="rank", scope="head", hardware="npu"))
        self.assertEqual(len(packets), 2)
        self.assertEqual(unavailable.call_count, 4)
        self.assertEqual(len(unavailable.call_args_list[1].args[1]), narrow["knowledge_candidates_after"])
        self.assertTrue(narrow["knowledge_search_narrowed"])
        self.assertEqual(found_evidence(packets[0]), [f"{POLICY}:2", f"{REGRESSION}:3"])
        self.assertNotIn(TAIL_MARKER, supporting(packets[0]))
        self.assertIn(TAIL_MARKER, supporting(packets[1]))
        self.assertIn("+    return 9", packets[1])
        for result in (ranked, narrow, mixed):
            self.assertEqual(result["rank_requested"], "npu")
            self.assertEqual(result["rank_attempted"], "npu")
            self.assertEqual(result["rank_device"], "cpu")
            self.assertIn("lexical", result["rank_fallback"])
            self.assertNotIn(str(failure), json.dumps(result))
        self.assertTrue(all(not row[3] for row in recorded))

    def test_returning_hits_is_not_proof_of_npu_execution(self):
        fixture = self.fixture

        def unverified(_focus, windows, **_options):
            return [(path, line, None) for path, line, _ in windows[:1]]

        with fixture.bridge(npu_runner=unverified) as (_, _, _):
            auto = job.run(fixture.request(action="rank", scope="head", hardware="auto"))
            with self.assertRaises(job.JobError):
                job.run(fixture.request(action="rank", scope="head", hardware="npu"))
        self.assertEqual(auto["rank_attempted"], "npu")
        self.assertEqual(auto["rank_device"], "cpu")
        self.assertIn("lexical", auto["rank_fallback"])
        self.assertNotIn("semantic_query_on_npu", auto)

    def test_repeated_snapshot_reuses_only_unchanged_semantic_windows(self):
        import semantic_cache

        fixture = self.fixture
        fixture.git("rm", "-qr", "--", "examples")
        fixture.git("commit", "-qm", "Keep three source files for cache validation")
        requests = []

        def embed(text):
            requests.append(text)
            return [1.0, float(len(text) % 13)]

        def cached_rank(query, docs, *, project_root, telemetry):
            hits, evidence = semantic_cache.rank(
                query, docs, embed, cache_dir=fixture.runtime / "semantic-cache",
                project_root=project_root, runtime_key="synthetic-integration-model",
            )
            telemetry.update(evidence, semantic_query_on_npu=True)
            return hits

        args = fixture.request(hardware="auto", scope="working", knowledge="on")
        with fixture.bridge(npu_runner=cached_rank) as (packets, _, _):
            cold = job.run(args)
            self.assertEqual(len(requests), 4)
            requests.clear()
            warm = job.run(args)
            self.assertEqual(len(requests), 1)
            self.assertIn(FOCUS, requests[0])
            requests.clear()
            write(fixture.repo, ENTRY, "def run():\n    return 11\n")
            changed = job.run(args)
        self.assertEqual(len(requests), 2)
        self.assertTrue(any("return 11" in request for request in requests))
        self.assertEqual(cold["snapshot"], warm["snapshot"])
        self.assertNotEqual(warm["snapshot"], changed["snapshot"])
        self.assertEqual(cold["semantic_cache_misses"], 3)
        self.assertEqual(warm["semantic_cache_hits"], 3)
        self.assertEqual(changed["semantic_cache_hits"], 2)
        self.assertEqual(changed["semantic_cache_misses"], 1)
        for result in (cold, warm, changed):
            self.assert_npu_route(result)
            self.assertIs(result["semantic_query_on_npu"], True)
        self.assertIn("+    return 11", packets[-1])
        self.assertNotIn("+    return 9", packets[-1])

    def test_explicit_cpu_and_gpu_bypass_npu_and_preserve_device_override(self):
        fixture = self.fixture
        with fixture.bridge() as (packets, _, _):
            choices = [
                fixture.request(action="rank", scope="head", hardware="cpu"),
                fixture.request(scope="head", hardware="gpu"),
                fixture.request(scope="head", hardware="mixed", engine="gpu", rank="cpu"),
            ]
            results = [job.run(cfg) for cfg in choices]
        self.assertEqual(len(packets), 2)
        for result in results:
            self.assertEqual(result["rank_device"], "cpu")
            self.assertEqual(result["rank_requested"], "cpu")
            self.assertEqual(result["rank_attempted"], "cpu")
            self.assertNotIn("rank_fallback", result)

    def test_scope_tracks_frozen_head_index_and_working_manifest_versions(self):
        f = self.fixture
        write(f.repo, MANIFEST, manifest(title="Different staged title"))
        f.git("add", "--", MANIFEST)
        write(f.repo, MANIFEST, manifest(source_anchor="not in the current source"))
        head = self.inspect("head")
        staged = self.inspect("staged")
        working = self.inspect("working")
        self.assertIn([POLICY, 2], self.private_hits(head))
        self.assertEqual(self.private_hits(staged), self.private_hits(head))
        self.assertEqual(self.private_hits(working), [])
        self.assertEqual(working["knowledge_status"], "no-match")
        self.assertEqual(working["knowledge_stale"], 1)

        # Same manifest, but each action must resolve source text from its own scope.
        write(f.repo, MANIFEST, manifest())
        write(f.repo, POLICY, POLICY_LINE + "\n    return 1\n\n" + POLICY_LINE + "\n    return 2\n")
        self.assertTrue(self.private_hits(self.inspect("head")))
        self.assertTrue(self.private_hits(self.inspect("staged")))
        self.assertEqual(self.private_hits(self.inspect("working")), [])

        # Last-commit uses the committed after-image, not the current working copy.
        f.git("commit", "-qm", "Change only the committed manifest")
        self.assertTrue(self.private_hits(self.inspect("last-commit")))

    def test_untracked_manifest_and_out_of_scope_or_ambiguous_refs_are_not_used(self):
        f = self.fixture
        f.git("rm", "--cached", "--", MANIFEST)
        no_manifest = self.inspect()
        self.assertEqual(self.private_hits(no_manifest), [])
        self.assertEqual(no_manifest["knowledge_status"], "missing")
        for path in ("obj/test_rules.py", "untracked/test_rules.py"):
            with self.subTest(path=path):
                write(f.repo, path, REGRESSION_LINE + "\n    return None\n")
                if path.startswith("obj/"):
                    f.git("add", "--", path)
                write(f.repo, MANIFEST, manifest(test_path=path))
                f.git("add", "--", MANIFEST)
                excluded = self.inspect()
                self.assertEqual(self.private_hits(excluded), [])
                self.assertEqual(excluded["knowledge_stale"], 1)

    def test_default_review_with_invalid_or_missing_graph_preserves_baseline_packet(self):
        fixture = self.fixture
        write(fixture.repo, MANIFEST, "Not valid JSON. Do not quote this.")
        for state in ("invalid", "missing"):
            with self.subTest(state=state):
                if state == "missing":
                    fixture.git("rm", "--cached", "--", MANIFEST)
                with fixture.bridge() as (packets, _, _):
                    job.run(fixture.request(knowledge="off"))
                    default = job.run(fixture.request())
                self.assertEqual(len(packets), 2)
                self.assertEqual(default["knowledge_status"], state)
                self.assertFalse(default["knowledge_search_narrowed"])
                self.assertEqual(default["knowledge_excerpts"], 0)
                self.assertEqual(packets[0], packets[1])

    def test_nonreview_jobs_never_get_review_default_or_accept_explicit_on(self):
        with patch.object(knowledge, "select", side_effect=AssertionError("Non-review consulted manifest")):
            with self.fixture.bridge() as (packets, _, _):
                fix = self.fixture.request(action="fix", acceptance="Return 9.")
                default_fix = job.run(fix)
                job.run(dict(fix, knowledge="off"))
                ranked = job.run(self.fixture.request(action="rank"))
                self.assertEqual(len(packets), 2)
                self.assertEqual(packets[0], packets[1])
                for result in (default_fix, ranked):
                    self.assertNotIn("knowledge_status", result)
            with self.fixture.bridge(model=False):
                for action in ("fix", "rank", "graph"):
                    with self.subTest(action=action):
                        with self.assertRaises(job.JobError):
                            job.run(self.fixture.request(knowledge="on", action=action,
                                                         acceptance="Return 9."))

    def test_mcp_review_defaults_to_graph_and_allows_explicit_off(self):
        args = self.fixture.request()
        requests = [
            {"jsonrpc": "2.0", "id": i, "method": "tools/call",
             "params": {"name": "run_local_ai_job", "arguments": row}}
            for i, row in enumerate((args, dict(args, knowledge="off")), 1)
        ]
        stdin = io.StringIO("".join(json.dumps(row) + "\n" for row in requests))
        stdout = io.StringIO()
        with self.fixture.bridge() as (packets, _, _):
            with patch.object(sys, "stdin", stdin), redirect_stdout(stdout):
                job.serve()
        wrappers = [json.loads(line)["result"] for line in stdout.getvalue().splitlines()]
        self.assertEqual(len(wrappers), 2)
        self.assertTrue(all(not row.get("isError") for row in wrappers))
        default, off = [json.loads(row["content"][0]["text"]) for row in wrappers]
        self.assertEqual(default["knowledge_status"], "matched")
        self.assertNotIn("knowledge_status", off)
        self.assertEqual(found_evidence(packets[0]), [f"{POLICY}:2", f"{REGRESSION}:3"])
        self.assertEqual(found_evidence(packets[1]), [])

    def test_cpu_inspect_hides_prose_and_locations_in_mcp_response(self):
        with self.fixture.bridge(model=False) as (_, _, history):
            args = self.fixture.request(action="knowledge")
            local = job.run(args, show=True)
            self.assertIn(POLICY, str(self.private_hits(local)))
            self.assertIn(REGRESSION, str(self.private_hits(local)))
            payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "run_local_ai_job", "arguments": args}}
            stdin = io.StringIO(json.dumps(payload) + "\n")
            stdout = io.StringIO()
            with patch.object(sys, "stdin", stdin), redirect_stdout(stdout):
                job.serve()
            wrapper = json.loads(stdout.getvalue())["result"]
            self.assertFalse(wrapper.get("isError"))
            public = json.loads(wrapper["content"][0]["text"])
            self.assertEqual(public.get("engine"), "cpu")
            self.assertEqual(public.get("knowledge_status"), "matched")
            self.assertTrue(all(type(v) in (bool, int, float, str, type(None))
                                for key, v in public.items() if key.startswith("knowledge_")))
            for marker in (TITLE, KEYWORD, MANIFEST, POLICY, REGRESSION, "rules-evidence",
                           self.fixture.runtime.name):
                self.assertNotIn(marker, json.dumps(public))
            self.assertEqual(history, [])
            for hardware in ("gpu", "npu", "mixed"):
                with self.subTest(device=hardware):
                    with self.assertRaises(job.JobError):
                        job.run(dict(args, hardware=hardware))

    @staticmethod
    def private_hits(result):
        return [list(hit) for hit in result.get("hits", [])]


if __name__ == "__main__":
    unittest.main()
