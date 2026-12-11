"""Verify direct OpenCode project lookup and its isolated managed profile."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import opencode_knowledge as graph


class DirectGraph(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="opencode knowledge ")
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.exe = graph.git_binary()
        if not self.exe:
            self.skipTest("Git unavailable.")
        self.git("init", "-q")
        self.put("src/worker.py", "def idle_timeout():\n    return 300\n")
        self.put("tests/test_worker.py", "def test_idle():\n    assert True\n")
        self.manifest()
        self.commit()

    def put(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(
            [self.exe, "-C", str(self.repo), "-c", "user.name=Test",
             "-c", "user.email=test@example.invalid", "-c", "core.hooksPath=" + os.devnull,
             *args],
            capture_output=True, check=True, timeout=12,
        ).stdout

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Synthetic source")

    def manifest(self, path="src/worker.py", anchor="def idle_timeout("):
        self.put("guides/knowledge-graph.json", json.dumps({"version": 1, "decisions": [{
            "id": "test", "title": "PRIVATE_TEXT_MUST_NOT_BE_INCLUDED", "keywords": ["idle timeout"],
            "source": [{"path": path, "anchor": anchor}],
            "tests": [{"path": "tests/test_worker.py", "anchor": "def test_idle("}],
        }]}))

    def test_direct_head_paths_only_and_no_writes(self):
        self.put("src/worker.py", "# work in progress\n\n")
        state = self.git("status", "--porcelain")
        result = graph.lookup("Where is the idle timeout implemented?", self.repo / "src")
        self.assertEqual((result["scope"], result["engine"], result["status"]), ("head", "cpu", "matched"))
        self.assertEqual(result["hits"], [{"path": "src/worker.py", "line": 1},
                                         {"path": "tests/test_worker.py", "line": 1}])
        self.assertEqual(self.git("status", "--porcelain"), state)
        self.assertNotIn("PRIVATE_TEXT", json.dumps(result))
        self.assertNotIn(str(self.repo), json.dumps(result))

    def test_no_false_matches_or_unsafe_references(self):
        self.assertEqual(graph.lookup("unknown behavior", self.repo)["status"], "no-match")
        self.put("src/credential.py", "def idle_timeout():\n    return 300\n")
        self.manifest("src/credential.py")
        self.commit()
        result = graph.lookup("idle timeout", self.repo)
        self.assertEqual(result["hits"], [])
        self.assertEqual(result["stale"], 1)
        self.assertNotIn("credential.py", json.dumps(result))
        self.manifest("../outsider.py")
        self.commit()
        self.assertEqual(graph.lookup("idle timeout", self.repo)["status"], "invalid")

    def test_untracked_graph_and_nongit_directory(self):
        self.git("rm", "guides/knowledge-graph.json")
        self.commit()
        self.manifest()
        self.assertEqual(graph.lookup("idle timeout", self.repo)["status"], "missing")
        with tempfile.TemporaryDirectory() as outside:
            self.assertEqual(graph.lookup("idle timeout", Path(outside))["status"], "unavailable")

    def test_mcp_rejects_path_and_advertises_one_read_only_tool(self):
        rows = [
            {"id":1, "method":"initialize", "params":{"protocolVersion":"2025-11-25"}},
            {"id":2, "method":"tools/list"},
            {"id":3, "method":"tools/call", "params":{"name":"lookup", "arguments":{
                "query":"idle timeout", "path":"elsewhere"}}},
            {"id":4, "method":"tools/call", "params":{"name":"lookup", "arguments":{
                "query":"idle timeout"}}},
        ]
        reply = io.StringIO()
        with patch.object(graph.Path, "cwd", return_value=self.repo):
            graph.serve(io.BytesIO(("".join(json.dumps(x) + "\n" for x in rows)).encode()), reply)
        init, listed, denied, result = map(json.loads, reply.getvalue().splitlines())
        self.assertIn("use knowledge_lookup once", init["result"]["instructions"])
        tools = listed["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], ["lookup"])
        self.assertTrue(tools[0]["annotations"]["readOnlyHint"])
        self.assertFalse(tools[0]["inputSchema"]["additionalProperties"])
        self.assertEqual(set(tools[0]["inputSchema"]["properties"]), {"query"})
        self.assertEqual(denied["error"]["code"], -32602)
        self.assertEqual(json.loads(result["result"]["content"][0]["text"])["matched"], 1)


@unittest.skipUnless(os.name == "nt", "the managed OpenCode profile targets Windows")
class Profile(unittest.TestCase):
    def test_profile_adds_only_lookup_without_changing_other_policies(self):
        sys.path.insert(0, str(HERE / "service-manager"))
        try:
            import common as settings
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as location:
            home = Path(location)
            jobs = home / "jobs-v2"
            jobs.mkdir()
            lookup = jobs / "opencode_knowledge.py"
            lookup.write_text("# test placeholder", encoding="utf-8")
            with patch.object(settings, "HOME", home), patch.object(settings, "JOBS", jobs):
                def profile():
                    env = settings.web_environment("fixture-only")
                    path = Path(env["XDG_CONFIG_HOME"]) / "opencode" / "opencode.json"
                    return env, json.loads(path.read_text(encoding="utf-8"))

                enabled_env, enabled = profile()
                disabled_profiles = {}
                for name in ("knowledge-default-off", "opencode-knowledge-off"):
                    marker = jobs / name
                    marker.touch()
                    disabled_profiles[name] = profile()
                    marker.unlink()

            self.assertEqual(enabled_env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
            self.assertEqual(enabled_env["OPENCODE_DISABLE_MODELS_FETCH"], "1")
            server = enabled["mcp"]["servers"].pop("knowledge")
            self.assertEqual(server["command"], [str(settings.PYTHON), "-I", "-B", str(lookup)])
            self.assertEqual((server["protocol"], server["cwd"], server["codemode"]), ("legacy", ".", False))
            enabled["policies"].remove({"action":"mcp.use", "effect":"allow", "resource":"knowledge"})
            enabled["permissions"].remove({"action":"knowledge_lookup", "resource":"*", "effect":"allow"})
            for name, (disabled_env, disabled) in disabled_profiles.items():
                with self.subTest(marker=name):
                    self.assertEqual(enabled_env, disabled_env)
                    self.assertEqual(enabled, disabled)
                    self.assertEqual(set(disabled["mcp"]["servers"]), {"npu"})
                    self.assertIn({"action":"mcp.use", "effect":"deny", "resource":"*"}, disabled["policies"])


if __name__ == "__main__":
    unittest.main()
