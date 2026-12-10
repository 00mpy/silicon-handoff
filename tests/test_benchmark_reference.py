"""Network-free tests for exact reference prompt loading and explicit fetch."""
from email.message import Message
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
import stat
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import benchmark_reference as ref


TEXTS = {"test-1": "One test <&> \"quoted\".", "test-2": "Another test."}
CASES = {case: ("qa", sha256(text.encode()).hexdigest()) for case, text in TEXTS.items()}


def encode_row(case, text, role="user"):
    return json.dumps(
        {"id": case, "task": "qa", "messages": [{"role": role, "content": text}]},
        separators=(",", ":"),
    )


def synthetic_jsonl():
    # Fixture order intentionally differs from the declared display/benchmark order.
    return "\n".join(encode_row(case, TEXTS[case]) for case in reversed(TEXTS))


class FakeResponse(BytesIO):
    status = 200

    def __init__(self, contents, *, url=ref.REFERENCE_URL, content_type="text/html", length=None):
        super().__init__(contents)
        self._url = url
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        if length is not None:
            self.headers["Content-Length"] = str(length)

    def geturl(self):
        return self._url


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(ref, "REFERENCE_CASES", CASES).start()

    def test_exact_local_file_preserves_text_and_canonical_order(self):
        data = synthetic_jsonl().encode()
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_size=len(data))
        with patch.object(Path, "stat", return_value=info), patch.object(Path, "open", return_value=BytesIO(data)):
            result = ref.load_reference_prompts(Path("unused-fixture.jsonl"))
        self.assertEqual(result, TEXTS)
        self.assertEqual(list(result), list(TEXTS))

    def test_rejects_oversized_local_file_without_opening_it(self):
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_size=ref.MAX_PROMPT_BYTES + 1)
        with patch.object(Path, "stat", return_value=info), patch.object(Path, "open") as opener:
            with self.assertRaisesRegex(ValueError, "small regular"):
                ref.load_reference_prompts(Path("unused-fixture.jsonl"))
            opener.assert_not_called()

    def test_rejects_changed_prompt(self):
        changed = encode_row("test-1", TEXTS["test-1"] + " ")
        with self.assertRaisesRegex(ValueError, "differs"):
            ref._validate_jsonl(changed + "\n" + encode_row("test-2", TEXTS["test-2"]))

    def test_rejects_non_user_message(self):
        with self.assertRaisesRegex(ValueError, "message schema"):
            ref._validate_jsonl(encode_row("test-1", TEXTS["test-1"], role="system"))

    def test_rejects_duplicate_keys_and_missing_cases(self):
        with self.assertRaisesRegex(ValueError, "Invalid reference JSONL"):
            ref._validate_jsonl(synthetic_jsonl().replace('"task":"qa"', '"task":"qa","task":"qa"'))
        with self.assertRaisesRegex(ValueError, "complete"):
            ref._validate_jsonl(encode_row("test-1", TEXTS["test-1"]))

    def test_rejects_unknown_ids_and_case_duplicates(self):
        with self.assertRaisesRegex(ValueError, "Unexpected or repeated"):
            ref._validate_jsonl(encode_row("unknown", "ignored"))
        with self.assertRaisesRegex(ValueError, "Unexpected or repeated"):
            ref._validate_jsonl(synthetic_jsonl() + "\n" + synthetic_jsonl())

    def test_extracts_one_html_block_without_using_body_text(self):
        html = (
            "<section><div>" + escape(synthetic_jsonl()) + "</div>"
            "<pre>Unrelated commands</pre><pre><code class='lang-jsonl'><span>"
            + escape(synthetic_jsonl()).replace("\n", "</span><br/><span>")
            + "</span></code></pre></section>"
        )
        self.assertEqual(ref._prompts_from_html(html), TEXTS)
        with self.assertRaisesRegex(ValueError, "one complete"):
            ref._prompts_from_html(html + html)

    def test_requests_only_canonical_html_without_authentication(self):
        body = ("<pre>" + escape(synthetic_jsonl()) + "</pre>").encode()
        with patch.object(ref, "build_opener") as build:
            build.return_value.open.return_value = FakeResponse(body)
            self.assertEqual(ref.fetch_reference_prompts(), TEXTS)
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, ref.REFERENCE_URL)
        self.assertEqual(request.get_method(), "GET")
        self.assertFalse(any(key.lower() in {"authorization", "cookie"} for key, _ in request.header_items()))
        proxy, redirects = build.call_args.args
        self.assertFalse(proxy.proxies)
        self.assertIsNone(redirects.redirect_request(request, None, 302, "", None, "https://example.invalid/"))

    def test_does_not_accept_wrong_url_content_type_or_oversized_page(self):
        for fixture, reason in (
            (FakeResponse(b"", url="https://example.invalid/"), "plain HTML"),
            (FakeResponse(b"", content_type="application/octet-stream"), "plain HTML"),
            (FakeResponse(b"", length=ref.MAX_PAGE_BYTES + 1), "size limit"),
            (FakeResponse(b" " * (ref.MAX_PAGE_BYTES + 1)), "size limit"),
        ):
            with self.subTest(reason=reason), patch.object(ref, "build_opener") as build:
                build.return_value.open.return_value = fixture
                with self.assertRaisesRegex(ValueError, reason):
                    ref.fetch_reference_prompts()

    def test_http_redirect_is_refused_without_printing_remote_data(self):
        with patch.object(ref, "build_opener") as build:
            build.return_value.open.side_effect = HTTPError(ref.REFERENCE_URL, 302, "unused message", {}, None)
            with self.assertRaisesRegex(ValueError, "canonical reference page"):
                ref.fetch_reference_prompts()
            build.return_value.open.assert_called_once()


if __name__ == "__main__":
    unittest.main()