"""Build a shareable, static code-map dataset from a local Git snapshot."""
from argparse import ArgumentParser
import ast
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
from urllib.parse import urlsplit

CODE_EXT = {".py", ".ps1", ".cmd", ".cs", ".csproj", ".html", ".css", ".js", ".svg", ".cjs"}
SITE_TOOLS = {"build_repo_activity", "build_site_navigation", "validate_site", "update_component_maps", "build_code_graph"}
ROOTS = {"docs", "package", "scripts", "tests", "model-check"}
BLOCK = re.compile(r"(?:^|/)(?:cache|profile|runtime|logs|results|downloads|node_modules|__pycache__)(?:$|/)", re.I)
SCRIPT_JOIN = re.compile(r"""Join-Path\s+\$PSScriptRoot\s+['"]([\w./\\-]+\.ps1)['"]""", re.I)
BATCH = re.compile(r"%~dp0([\w./\\-]+\.(?:py|ps1|cmd))", re.I)
JS_IMPORT = re.compile(r"""(?:\bfrom\s+|\bimport\s*)['"](\.\.?/[\w./-]+)['"]""")


def files(snapshot):
    raw = subprocess.check_output(["git", "-C", str(snapshot), "ls-files", "--stage", "-z"])
    records = {}
    for entry in filter(None, raw.split(b"\0")):
        spec, name = entry.split(b"\t", 1)
        mode, oid, stage = spec.decode("ascii").split()
        name = name.decode("utf-8")
        path = PurePosixPath(name)
        if (mode not in {"100644", "100755"} or stage != "0"
                or path.parts[0] not in ROOTS or path.suffix.lower() not in CODE_EXT
                or not re.fullmatch(r"[A-Za-z0-9_./-]{1,220}", name)
                or any(p.startswith(".") for p in path.parts) or BLOCK.search(name)
                or path.name in {"test_jobs.py", "code-graph-data.js"}
                or not re.fullmatch(r"[0-9a-f]{40,64}", oid)):
            continue
        if path.parts[0] == "docs" and path.suffix == ".html" and name not in {
            "docs/index.html", "docs/activity.html", "docs/workflow.html", "docs/learn.html"
        }:
            continue
        data = subprocess.check_output(["git", "-C", str(snapshot), "cat-file", "blob", oid])
        if len(data) <= 300_000 and not b"\0" in data:
            records[name] = data.decode("utf-8-sig")
    return records


def area(path):
    p = PurePosixPath(path)
    if "/service-manager/" in path:
        return "Service controls"
    if path.startswith("package/"):
        return "Review bridge"
    if p.stem.startswith("test_") or p.name.startswith("Test-"):
        return "Verification"
    if p.stem in SITE_TOOLS:
        return "Site tooling"
    if path.startswith("docs/"):
        return "Website"
    if path.startswith("model-check/") or p.name.startswith("Model-"):
        return "Model checks"
    return "Windows setup"


def relative(parent, value, known):
    url = urlsplit(value.replace("\\", "/"))
    if url.scheme or url.netloc or url.path.startswith("/") or not url.path:
        return None
    target = posixpath.normpath(posixpath.join(posixpath.dirname(parent), url.path))
    return target if target in known and target != parent else None


def python_links(path, code, known):
    for term in ast.walk(ast.parse(code, filename=path)):
        names = []
        if isinstance(term, ast.Import):
            names = [m.name for m in term.names]
        elif isinstance(term, ast.ImportFrom) and term.module:
            names = [term.module]
        for module in names:
            # Do not assume an ambiguous import points at one of several local modules.
            suffix = module.replace(".", "/") + ".py"
            relative_path = relative(path, suffix, known)
            targets = [candidate for candidate in known if candidate.endswith("/" + suffix)]
            if relative_path or len(targets) == 1:
                yield relative_path or targets[0], "import", term.lineno


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attributes):
        fields = dict(attributes)
        value = fields.get("src") if tag in {"script", "img"} else None
        if tag == "link" and fields.get("rel") in {"stylesheet", "icon"}:
            value = fields.get("href")
        if value:
            self.refs.append((value, self.getpos()[0]))


def native_links(path, code, known):
    ext = PurePosixPath(path).suffix.lower()
    if ext == ".py":
        yield from python_links(path, code, known)
    elif ext == ".html":
        parser = Assets()
        parser.feed(code)
        for value, line in parser.refs:
            target = relative(path, value, known)
            if target:
                yield target, "asset", line
    else:
        for pattern, kind in ((SCRIPT_JOIN, "script"), (BATCH, "script"), (JS_IMPORT, "import")):
            for match in pattern.finditer(code):
                target = relative(path, match[1], known)
                if target:
                    yield target, kind, code.count("\n", 0, match.start()) + 1


def observed(path):
    if not path:
        return {"nodes": [], "edges": []}
    html = path.read_text(encoding="utf-8")
    start = html.index("const graph=") + len("const graph=")
    data, _ = json.JSONDecoder().raw_decode(html[start:])
    return data


def build(source, bridge_graph=None, ranking=None):
    known = files(source)
    graph = observed(bridge_graph)
    indexed = {item["id"]: item["path"] for item in graph["nodes"] if item.get("path") in known}
    symbols = Counter(indexed.values())
    links = {(path, to, kind, line) for path, code in known.items()
             for to, kind, line in native_links(path, code, known)}
    for edge in graph["edges"]:
        left, right = indexed.get(edge.get("from")), indexed.get(edge.get("to"))
        line = edge.get("line")
        if left and right and left != right and isinstance(line, int) and (1 <= line <= len(known[left].splitlines())):
            links.add((left, right, "call", line))
    entries = []
    if ranking:
        for record in json.loads(ranking.read_text(encoding="utf-8")):
            if isinstance(record, list) and record and record[0] in known and record[0] not in entries:
                entries.append(record[0])
    for candidate in ("package/ReviewBridge/jobs-v2/job.py", "scripts/Install.ps1", "docs/activity.html"):
        if candidate in known and candidate not in entries:
            entries.append(candidate)
    return {
        "schema": 1,
        "label": "Silicon Handoff",
        "summary": "A static map of a reviewed local source snapshot. Lines indicate imports, direct script references, site assets, or compiler-resolved cross-file calls where available.",
        "nodes": [{"id": name, "path": name, "area": area(name), "label": PurePosixPath(name).name,
                   "symbols": symbols[name]} for name in sorted(known)],
        "edges": [{"from": a, "to": b, "kind": k, "line": line} for a, b, k, line in sorted(links) if a != b],
        "entrypoints": entries[:8],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True, help="Exact root of the private source snapshot")
    parser.add_argument("--bridge-graph", type=Path, help="Optional native bridge HTML result; reads its JSON only")
    parser.add_argument("--ranking", type=Path, help="Optional bridge ranking JSON; public entry-point paths only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.snapshot.resolve(strict=True), args.bridge_graph, args.ranking)
    if not result["nodes"] or not result["edges"]:
        parser.error("No inspectable source relationships were found.")
    data = json.dumps(result, ensure_ascii=True, indent=2).replace("<", "\\u003c")
    args.output.write_text("window.SILICON_CODE_MAP = " + data + ";\n", encoding="utf-8", newline="\n")
    print(f"Static projection: {len(result['nodes'])} files and {len(result['edges'])} source relationships.")


if __name__ == "__main__":
    main()
