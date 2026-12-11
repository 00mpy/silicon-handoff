from contextlib import redirect_stdout
import io
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import local_model_catalog as catalog
import run_warm_benchmarks as benchmarks


class CatalogueTests(unittest.TestCase):
    def test_public_pins_and_benchmark_identifiers_match(self):
        dependencies = json.loads((ROOT / "dependencies.json").read_text(encoding="utf-8"))
        source = next(item for item in dependencies.values()
                      if isinstance(item, dict) and item.get("file") == catalog.MODELS[0].filename)
        self.assertEqual(source["sha256"], catalog.BASELINE_SHA256)
        published = {
            catalog.canonical_alias(alias): (filename, size, mtp)
            for alias, (filename, size, mtp) in benchmarks.MODELS.items()
        }
        self.assertEqual(
            {m.alias: (m.filename, m.bytes, m.has_mtp_head) for m in catalog.MODELS},
            published,
        )

    def test_reject_override_duplicates_partial_digest_and_arbitrary_paths(self):
        for pins in (
            ["bonsai-ptq1=" + "a" * 64],
            ["bonsai-q2=small"],
            ["bonsai-q2=" + "a" * 64, "Bonsai-Q2=" + "a" * 64],
            ["../../sample.gguf=" + "a" * 64],
            ["https://example.invalid/model.gguf=" + "a" * 64],
        ):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                catalog.parse_checksums(pins)
        self.assertEqual(catalog.parse_checksums([]), {catalog.DEFAULT: catalog.BASELINE_SHA256})

    def test_verify_full_file_with_gguf_header_and_reject_mismatches(self):
        content = catalog.GGUF_V3 + b"fixture"
        digest = hashlib.sha256(content).hexdigest()
        model = catalog.Model("fixture", "fixture.gguf", len(content))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / model.filename
            self.assertEqual(catalog.check_file(root, model, digest), "missing")
            path.write_bytes(content)
            self.assertEqual(catalog.check_file(root, model, None), "checksum-required")
            self.assertEqual(catalog.check_file(root, model, digest), "verified")
            path.write_bytes(catalog.GGUF_V3 + b"other!!")
            self.assertEqual(catalog.check_file(root, model, digest), "checksum-mismatch")
            path.write_bytes(b"bad-----" + b"fixture")
            self.assertEqual(catalog.check_file(root, model, digest), "wrong-gguf-header")
            path.write_bytes(catalog.GGUF_V3)
            self.assertEqual(catalog.check_file(root, model, digest), "wrong-size")

    def test_file_changing_during_hash_is_not_verified(self):
        content = catalog.GGUF_V3 + b"fixture"
        digest = hashlib.sha256(content).hexdigest()
        model = catalog.Model("fixture", "fixture.gguf", len(content))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / model.filename).write_bytes(content)
            real_stamp = catalog._stamp
            stamps = iter(("same", "same", "changed"))
            with patch.object(catalog, "_stamp", side_effect=lambda info: real_stamp(info) + (next(stamps),)):
                self.assertEqual(catalog.check_file(root, model, digest), "changed-during-check")

    def test_hard_links_are_not_read(self):
        content = catalog.GGUF_V3 + b"x"
        digest = hashlib.sha256(content).hexdigest()
        model = catalog.Model("fixture", "fixture.gguf", len(content))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / "original"
            original.write_bytes(content)
            try:
                os.link(original, root / model.filename)
            except OSError:
                self.skipTest("The fixture filesystem did not permit a hard link.")
            with patch.object(Path, "open", side_effect=AssertionError("unlinkable file was opened")):
                self.assertEqual(catalog.check_file(root, model, digest), "linked-or-not-regular")

    def test_root_rejects_linked_and_nonlocal_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            target.mkdir()
            with patch.object(catalog, "_is_linked", return_value=True):
                with self.assertRaisesRegex(ValueError, "link or reparse point"):
                    catalog.check_root(target)
            if os.name == "nt":
                with patch.object(Path, "lstat", side_effect=AssertionError("UNC path was inspected")):
                    with self.assertRaisesRegex(ValueError, "fixed local drive"):
                        catalog.check_root(Path(r"\\.\PIPE"))
            else:
                with self.assertRaisesRegex(ValueError, "local model directory"):
                    catalog.check_root(Path("//model-folder"))

    def test_unverified_warm_hint_cannot_change_baseline(self):
        rows = [{"alias": catalog.DEFAULT, "state": "verified"},
                {"alias": "bonsai-q2", "state": "checksum-required"}]
        self.assertEqual(
            catalog.propose_route(rows, warm="bonsai-q2", workload="generate")["alias"],
            catalog.DEFAULT,
        )
        self.assertEqual(
            catalog.propose_route(rows, model="bonsai-q2")["reason"],
            "file-not-verified",
        )
        self.assertEqual(catalog.propose_route(rows[1:])["state"], "unavailable")

    def test_workload_overrides_cpu_and_warm_advice(self):
        rows = [{"alias": alias, "state": "verified"} for alias in (catalog.DEFAULT, "bonsai-q2")]
        same_warm = {"warm": "bonsai-q2"}
        self.assertEqual(catalog.propose_route(rows, workload="review", **same_warm)["alias"], catalog.DEFAULT)
        self.assertEqual(catalog.propose_route(rows, workload="fix", **same_warm)["effort"], "high")
        self.assertEqual(catalog.propose_route(rows, workload="generate", **same_warm)["alias"], "bonsai-q2")
        self.assertEqual(catalog.propose_route(rows, workload="interactive", **same_warm)["effort"], "medium")
        explicit = catalog.propose_route(rows, model="bonsai-q2", effort="off")
        self.assertEqual(explicit["thinking_budget_hint"], 0)
        self.assertFalse(explicit["runtime_switch"])
        self.assertEqual(catalog.propose_route(rows, model="bonsai-q2", device="cpu")["reason"], "cpu-baseline-only")
        self.assertEqual(catalog.propose_route(rows, device="cpu", **same_warm)["alias"], catalog.DEFAULT)

    def test_invalid_requested_pin_returns_failure_even_with_working_baseline(self):
        rows = [{"alias": catalog.DEFAULT, "state": "verified"},
                {"alias": "bonsai-q2", "state": "checksum-mismatch"}]
        out = io.StringIO()
        with redirect_stdout(out), patch.object(catalog, "inventory", return_value=rows):
            self.assertEqual(catalog.main(["--root", ".", "--sha256", "bonsai-q2=" + "a" * 64]), 2)
        self.assertEqual(json.loads(out.getvalue())["unverified_requested_pins"], ["bonsai-q2"])

    def test_cli_output_has_inventory_without_local_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hidden_name = "arbitrary-unprofiled.gguf"
            (root / hidden_name).write_text("not a known model")
            result = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "local_model_catalog.py"), "--root", str(root)],
                text=True, capture_output=True, timeout=10, check=False,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertNotIn(str(root), result.stdout)
            self.assertNotIn(hidden_name, result.stdout)
            parsed = json.loads(result.stdout)
            self.assertEqual(len(parsed["models"]), 7)
            self.assertTrue(all(item["state"] == "missing" for item in parsed["models"]))
            self.assertEqual(parsed["proposal"]["state"], "unavailable")


if __name__ == "__main__":
    unittest.main()
