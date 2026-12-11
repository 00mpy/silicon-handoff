"""Regression coverage for regenerating benchmark documentation without losing metadata."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
VALIDATE = runpy.run_path(str(ROOT / "scripts" / "validate_site.py"))
REPORT = runpy.run_path(str(ROOT / "scripts" / "build_warm_benchmark_report.py"))
BASE = VALIDATE["BASE"]


class BenchmarkWebsiteMetadataTests(unittest.TestCase):
    def assert_page_metadata(self, html, name):
        page = VALIDATE["Page"]()
        page.feed(html)
        page.close()
        self.assertEqual(page.lang, "en-AU")
        self.assertEqual(len(page.headings), 1)
        self.assertEqual(page.canonical, BASE + name)
        self.assertEqual(page.metas["og:url"], page.canonical)
        self.assertEqual(page.metas["og:title"], page.title)
        self.assertEqual(page.metas["og:description"], page.metas["description"])
        self.assertEqual(len(page.jsonld), 1)
        self.assertEqual(page.jsonld[0]["@type"], "WebPage")
        self.assertEqual(page.jsonld[0]["url"], page.canonical)
        self.assertEqual(page.jsonld[0]["name"], page.title)
        self.assertEqual(page.jsonld[0]["description"], page.metas["description"])

    def test_comparison_renderer_retains_metadata_and_embedded_report(self):
        original = {"coverage": {"verified": 0}, "rows": []}
        html = REPORT["render_html"](original)
        self.assert_page_metadata(html, "benchmark-comparison.html")
        payload = html.split('id="snapshot">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload), original)
        self.assertIn("default-src 'none'", html)
        self.assertIn('id="project-home" href="index.html"', html)
        self.assertIn('window.location.protocol === "file:"', html)
        self.assertNotIn("__BENCHMARK_SNAPSHOT__", html)

    @unittest.skipUnless(shutil.which("pwsh"), "benchmark website generation requires PowerShell 7")
    def test_benchmark_website_builder_retains_metadata(self):
        with tempfile.TemporaryDirectory() as location:
            checkout = Path(location)
            for name in ("docs", "guides", "scripts", "tests"):
                shutil.copytree(ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(ROOT / "LICENSE", checkout / "LICENSE")
            result = subprocess.run(
                ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive",
                 "-File", str(checkout / "scripts" / "Build-BenchmarkWebsite.ps1")],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for name in ("benchmark-method.html", "benchmark-results.html", "benchmark-scripts.html", "benchmark-direct-bridge-method.html"):
                with self.subTest(page=name):
                    self.assert_page_metadata((checkout / "docs" / name).read_text(encoding="utf-8"), name)

            docs = checkout / "docs"
            aggregate = json.loads((docs / "assets" / "benchmark-results.json").read_text(encoding="utf-8"))
            comparison = docs / "benchmark-comparison.html"
            comparison.write_text(REPORT["render_html"](aggregate), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", str(checkout / "scripts" / "validate_site.py")],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
