"""Load the published reference cases without vendoring their text.

The timed runner should call load_reference_prompts() on an already prepared
local JSONL snapshot. Fetching is a separate, explicitly requested operation.
"""

from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import stat
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

REFERENCE_URL = "https://grigio.org/openset-llm-bonsai-2-27b-benchmark-on-intel-arc-b390/"
REFERENCE_CASES = {
    "short-1": ("qa", "d58aabac70794a3dfc7e44fb590c3c8711957a6519c95189b36c46d86b8d4d19"),
    "short-2": ("qa", "4355fb472af5fa723d3f0710f2a0000e0a95a2981dc01b222569996b9943e376"),
    "code-1": ("code", "26e445306fa37f407ba196e7901a8d1679e735e0753028040ee8a70f9f9ce4f8"),
    "code-2": ("code", "2f0f8a69e293ac7df2e97600cf59f9284c2b7ccd10d648cde12a5d1720810d87"),
    "math-1": ("math", "2e6ab4f5c8054dcb8ad7d8c1d90fd53da6b88f44fff5c0f89412623d8324d705"),
    "short-3": ("qa", "465768e7c2bfb0ccebf3e556af6580e218a2e41911ca22225596ffb725dc19a1"),
}
MAX_PROMPT_BYTES = 16 * 1024
MAX_PAGE_BYTES = 512 * 1024
SOCKET_TIMEOUT = 8
PAGE_DEADLINE = 20


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    row: dict[str, object] = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("Duplicate JSON object key.")
        row[key] = value
    return row


def _validate_jsonl(text: str) -> dict[str, str]:
    prompts: dict[str, str] = {}
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=_unique_pairs)
        except (ValueError, RecursionError):
            raise ValueError(f"Invalid reference JSONL at line {line_number}.") from None
        if not isinstance(row, dict) or row.keys() != {"id", "task", "messages"}:
            raise ValueError(f"Invalid reference case schema at line {line_number}.")
        case = row["id"]
        if not isinstance(case, str) or case not in REFERENCE_CASES or case in prompts:
            raise ValueError(f"Unexpected or repeated reference case at line {line_number}.")
        category, digest = REFERENCE_CASES[case]
        messages = row["messages"]
        if (
            row["task"] != category
            or not isinstance(messages, list)
            or len(messages) != 1
            or not isinstance(messages[0], dict)
            or messages[0].keys() != {"role", "content"}
            or messages[0]["role"] != "user"
            or not isinstance(messages[0]["content"], str)
        ):
            raise ValueError(f"Invalid reference message schema at line {line_number}.")
        content = messages[0]["content"]
        try:
            actual = hashlib.sha256(content.encode("utf-8")).hexdigest()
        except UnicodeError:
            raise ValueError(f"Invalid reference prompt encoding at line {line_number}.") from None
        if actual != digest:
            raise ValueError(f"Reference prompt {case} differs from the published input pin.")
        prompts[case] = content
    if prompts.keys() != REFERENCE_CASES.keys():
        raise ValueError("The complete pinned reference prompt set was not found.")
    return {case: prompts[case] for case in REFERENCE_CASES}


def load_reference_prompts(path: Path) -> dict[str, str]:
    """Load a bounded, local JSONL file and return validated cases in source order."""
    path = Path(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PROMPT_BYTES:
        raise ValueError("The reference prompt input must be a small regular JSONL file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_PROMPT_BYTES + 1)
    if len(raw) > MAX_PROMPT_BYTES:
        raise ValueError("The reference prompt file exceeds its size limit.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("The reference prompt file must be UTF-8.") from None
    return _validate_jsonl(text)


class _PreBlocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._parts: list[str] | None = None
        self._size = 0
        self._oversized = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "pre":
            self._parts = []
            self._size = 0
            self._oversized = False
        elif tag == "br" and self._parts is not None:
            self.handle_data("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre" and self._parts is not None:
            if not self._oversized:
                self.blocks.append("".join(self._parts))
            self._parts = None

    def handle_data(self, data: str) -> None:
        if self._parts is not None and not self._oversized:
            self._size += len(data)
            if self._size > MAX_PROMPT_BYTES:
                self._oversized = True
                self._parts.clear()
            else:
                self._parts.append(data)


def _prompts_from_html(html: str) -> dict[str, str]:
    parser = _PreBlocks()
    parser.feed(html)
    parser.close()
    matches = []
    for block in parser.blocks:
        if len(block.encode("utf-8")) > MAX_PROMPT_BYTES:
            continue
        try:
            matches.append(_validate_jsonl(block))
        except ValueError:
            continue
    if len(matches) != 1:
        raise ValueError("Expected one complete pinned JSONL block on the reference page.")
    return matches[0]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The caller selected exactly one host and one document.
        return None


def fetch_reference_prompts() -> dict[str, str]:
    """Fetch only the canonical article, with no proxy, redirects or credentials."""
    request = Request(
        REFERENCE_URL,
        headers={
            "Accept": "text/html",
            "Accept-Encoding": "identity",
            "User-Agent": "Silicon-Handoff-reference-prompts/1",
        },
        method="GET",
    )
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    deadline = time.monotonic() + PAGE_DEADLINE
    page = bytearray()
    try:
        with opener.open(request, timeout=SOCKET_TIMEOUT) as response:
            if (
                response.status != 200
                or response.geturl() != REFERENCE_URL
                or response.headers.get_content_type() != "text/html"
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"
            ):
                raise ValueError("The canonical reference URL did not return a plain HTML page.")
            size = response.headers.get("Content-Length")
            if size is not None and (not size.isdecimal() or int(size) > MAX_PAGE_BYTES):
                raise ValueError("The reference page exceeds its size limit.")
            while True:
                if time.monotonic() >= deadline:
                    raise ValueError("The reference page download timed out.")
                chunk = response.read1(min(16384, MAX_PAGE_BYTES + 1 - len(page)))
                if not chunk:
                    break
                page.extend(chunk)
                if len(page) > MAX_PAGE_BYTES:
                    raise ValueError("The reference page exceeds its size limit.")
    except HTTPError as exc:
        # Redirects and HTTP failures may still carry a response stream.
        exc.close()
        raise ValueError("Could not fetch the canonical reference page directly over HTTPS.") from None
    except (OSError, URLError):
        raise ValueError("Could not fetch the canonical reference page directly over HTTPS.") from None
    try:
        html = page.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("The reference page was not UTF-8.") from None
    return _prompts_from_html(html)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fetch", type=Path, metavar="NEW_LOCAL_JSONL", help="explicitly fetch and save the pinned cases")
    modes.add_argument("--verify", type=Path, metavar="LOCAL_JSONL", help="verify an existing prompt file without networking")
    options = parser.parse_args()
    try:
        if options.fetch is not None:
            if options.fetch.exists():
                raise ValueError("Choose a new local output file; existing files are not overwritten.")
            prompts = fetch_reference_prompts()
            body = "".join(
                json.dumps(
                    {"id": case, "task": REFERENCE_CASES[case][0], "messages": [{"role": "user", "content": value}]},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
                for case, value in prompts.items()
            )
            with options.fetch.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(body)
        else:
            prompts = load_reference_prompts(options.verify)
    except (ValueError, OSError) as exc:
        print(f"Reference prompts were not prepared: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {len(prompts)} published reference prompts. Keep prompt files out of published results.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())