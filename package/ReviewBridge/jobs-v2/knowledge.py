"""Resolve optional, repository-authored decision references against a frozen source snapshot."""
import json
import re
import unicodedata
from itertools import zip_longest


MANIFEST = "guides/knowledge-graph.json"
MAX_MANIFEST = 16_384  # UTF-8 bytes
MAX_DECISIONS = 24
MAX_KEYWORDS = 8
MAX_REFS_PER_KIND = 4
MAX_HITS = 4
MAX_FOCUS = 8_192
MAX_SOURCE = 240_000  # the bridge snapshot already has this per-file bound
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_WORD = re.compile(r"[^\W_]+")
_STOP = frozenset(("a", "an", "and", "at", "by", "for", "from", "in", "is",
                   "of", "on", "or", "the", "to", "with"))


def _result(status, hits=None, matched=0, stale=0):
    return {"status": status, "hits": [] if hits is None else hits,
            "matched": matched, "stale": stale}


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON member")
    return result


def _reject_constant(_value):
    raise ValueError("Non-standard JSON constant")


def _field(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and value == value.strip() and value.isprintable())


def _tokens(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    return _WORD.findall(value)


def _phrases(keywords):
    if not isinstance(keywords, list) or not 1 <= len(keywords) <= MAX_KEYWORDS:
        raise ValueError("Invalid keywords")
    seen = set()
    for item in keywords:
        if not _field(item, 80):
            raise ValueError("Invalid keyword")
        terms = _tokens(item)
        meaningful = [term for term in terms if term not in _STOP and len(term) >= 2]
        phrase = " " + " ".join(terms) + " "
        if (len(meaningful) < 2 or sum(map(len, meaningful)) < 6
                or phrase in seen):
            raise ValueError("Ambiguous or duplicate keyword")
        seen.add(phrase)
    return tuple(sorted(seen, key=lambda phrase: (-len(phrase), phrase)))


def _path(value):
    return (_field(value, 229) and value != MANIFEST
            and not any(char in value for char in '\\:*?"<>|')
            and all(part and not part.startswith(".") and part.rstrip(" .") == part
                    for part in value.split("/")))


def _refs(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_REFS_PER_KIND:
        raise ValueError("Invalid references")
    result = []
    for ref in value:
        if not isinstance(ref, dict) or set(ref) != {"path", "anchor"}:
            raise ValueError("Invalid reference")
        if not _path(ref["path"]) or not _field(ref["anchor"], 120):
            raise ValueError("Invalid path or anchor")
        result.append((ref["path"], ref["anchor"]))
    return result


def _decisions(manifest):
    if (not isinstance(manifest, str) or len(manifest) > MAX_MANIFEST
            or len(manifest.encode("utf-8")) > MAX_MANIFEST):
        raise ValueError("Manifest exceeds its bounds")
    root = json.loads(manifest, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    if (not isinstance(root, dict) or set(root) != {"version", "decisions"}
            or type(root["version"]) is not int or root["version"] != 1
            or not isinstance(root["decisions"], list) or len(root["decisions"]) > MAX_DECISIONS):
        raise ValueError("Invalid decision manifest")
    ids = set()
    for entry in root["decisions"]:
        if not isinstance(entry, dict) or set(entry) != {"id", "title", "keywords", "source", "tests"}:
            raise ValueError("Invalid decision")
        ident = entry["id"]
        if (not _field(ident, 64) or not _ID.fullmatch(ident)
                or ident in ids or not _field(entry["title"], 120)):
            raise ValueError("Invalid or duplicate decision")
        ids.add(ident)
        source, tests = _refs(entry["source"]), _refs(entry["tests"])
        if len(set(source + tests)) != len(source) + len(tests):
            raise ValueError("Duplicate reference")
        # Interleave so the first available slots include a test, not just implementation.
        refs = tuple(ref for pair in zip_longest(source, tests) for ref in pair if ref is not None)
        yield ident, _phrases(entry["keywords"]), refs


def _line_candidates(text, anchor):
    """An anchor must occur on exactly one line; return only its line number."""
    line = None
    for i, content in enumerate(text.splitlines(), 1):
        if anchor in content:
            if line is not None:
                return None
            line = i
    return line


def select(manifest, sources, focus, changed):
    """Return bounded reference locations, never manifest text or source excerpts.

    The caller owns source eligibility. Only exact keys in the supplied frozen
    source map can resolve. A stale count covers activated decisions only.
    """
    if manifest is None:
        return _result("missing")
    try:
        decisions = tuple(_decisions(manifest))
    except (ValueError, RecursionError):
        return _result("invalid")
    terms = " " + " ".join(_tokens(focus[:MAX_FOCUS])) + " "
    changed_paths = set(changed)
    relevant = []
    for ident, phrases, refs in decisions:
        overlap = sum(path in changed_paths for path in {path for path, _anchor in refs})
        specificity = max((len(phrase) for phrase in phrases if phrase in terms), default=0)
        if overlap or specificity:
            relevant.append((-overlap, -specificity, ident, refs))
    if not relevant:
        return _result("no-match")
    matched = stale = 0
    hits, seen, lines = [], set(), {}
    for _overlap, _specificity, _ident, refs in sorted(relevant):
        resolved = []
        for ref in refs:
            path, anchor = ref
            if ref not in lines:
                source = sources.get(path)
                lines[ref] = (_line_candidates(source, anchor)
                              if isinstance(source, str) and len(source) <= MAX_SOURCE else None)
            if lines[ref] is None:
                stale += 1
                break
            resolved.append((path, lines[ref], None))
        else:
            matched += 1
            for hit in resolved:
                if hit not in seen and len(hits) < MAX_HITS:
                    seen.add(hit)
                    hits.append(hit)
    return _result("matched" if matched else "no-match", hits, matched, stale)
