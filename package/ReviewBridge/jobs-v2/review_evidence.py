"""Bounded, read-only test-to-source links for Python review excerpts."""
from __future__ import annotations

import ast
from pathlib import PurePosixPath

MAX_SOURCE_CHARS = 64_000
MAX_TEST_FILES = 3
MAX_TARGETS = 3
MAX_MODULE_PROBES = 12


def numbered_excerpt(lines, first, limit):
    """Keep complete lines with their original 1-based file numbers."""
    rows, used = [], 0
    for i, line in enumerate(lines, first):
        # Measure separators as part of the same bounded context budget.
        row = f"{i} | {line}"
        cost = len(row) + bool(rows)
        if used + cost > limit:
            break
        rows.append(row)
        used += cost
    return "\n".join(rows), len(rows)


def is_python_test(path):
    p = PurePosixPath(path)
    return p.suffix == ".py" and (
        p.name.startswith("test_") or p.name.endswith("_test.py")
        or any(part in {"test", "tests"} for part in p.parts[:-1])
    )


def _parse(sources, path, cache):
    if path not in cache:
        text = sources.get(path, "")
        try:
            cache[path] = ast.parse(text) if 0 < len(text) <= MAX_SOURCE_CHARS else None
        except (SyntaxError, ValueError, RecursionError):
            cache[path] = None
    return cache[path]


def _module_path(sources, path, module, level):
    if not module or any(not part.isidentifier() for part in module.split(".")):
        return None
    suffix = module.replace(".", "/")
    if level:
        package = list(PurePosixPath(path).parts[:-1])
        if level > len(package):
            return None
        stems = ["/".join(package[:len(package) - level + 1] + [suffix])]
    else:
        stems = [suffix, "src/" + suffix]
    candidates = [name for stem in stems
                  for name in (stem + ".py", stem + "/__init__.py")
                  if name in sources and not is_python_test(name)]
    return candidates[0] if len(candidates) == 1 else None


def _imports(sources, path, tree):
    bindings, ambiguous = {}, set()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for item in node.names:
                if isinstance(node, ast.ImportFrom):
                    if item.name == "*":
                        continue
                    binding = item.asname or item.name
                    module = _module_path(sources, path, node.module, node.level)
                    link = (module, item.name)
                else:
                    binding = item.asname or item.name.split(".")[0]
                    # A dotted unaliased import has a multi-attribute call path.
                    if not item.asname and "." in item.name:
                        continue
                    link = (_module_path(sources, path, item.name, 0), None)
                if binding in bindings:
                    ambiguous.add(binding)
                bindings[binding] = link
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            ambiguous.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                ambiguous.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
    return {k:v for k,v in bindings.items() if k not in ambiguous and v[0]}


def linked_python_windows(sources, windows):
    """Find source definitions called by already-selected test windows.

    Read only text from the existing frozen snapshot. Ambiguous modules, dynamic
    imports and unresolved calls are not looked up outside the snapshot.
    """
    cache, tests, emitted, probed = {}, {}, set(), set()
    for path, first, last in windows:
        if not is_python_test(path):
            continue
        if path not in tests:
            if len(tests) >= MAX_TEST_FILES:
                continue
            tree = _parse(sources, path, cache)
            tests[path] = (_imports(sources, path, tree) if tree else {},
                           sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call)),
                                  key=lambda n:(n.lineno,n.col_offset)) if tree else ())
        bindings, calls = tests[path]
        for call in calls:
            if not first <= call.lineno <= last:
                continue
            fn = call.func
            module = symbol = None
            if isinstance(fn, ast.Name):
                module, symbol = bindings.get(fn.id, (None, None))
            elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                module, imported = bindings.get(fn.value.id, (None, None))
                if imported is None:
                    symbol = fn.attr
            if not module or not symbol:
                continue
            if module not in probed and len(probed) >= MAX_MODULE_PROBES:
                continue
            probed.add(module)
            target = _parse(sources, module, cache)
            if not target:
                continue
            matches = [node for node in target.body
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                       and node.name == symbol]
            if len(matches) != 1:
                continue
            node = matches[0]
            key = module, node.lineno
            if key in emitted:
                continue
            emitted.add(key)
            yield (path, call.lineno, module, node.lineno)
            if len(emitted) == MAX_TARGETS:
                return
