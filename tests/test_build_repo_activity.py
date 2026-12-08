"""Tests for the offline-safe public repository activity snapshot."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_repo_activity as collector


REPO = "sample-owner/sample-project"
ROOT = f"{collector.API}/repos/{REPO}"
DATE = "2026-10-01T08:30:00Z"
SHA = "a" * 40
EXPECTED_QUERIES = {
    "commits": {},
    "pulls": {"state": "all", "sort": "created", "direction": "desc"},
    "issues": {"state": "all", "sort": "created", "direction": "desc"},
    "releases": {},
    "contributors": {"anon": "1"},
    "forks": {"sort": "newest"},
}
ROWS = {
    "commits": [{"sha": SHA, "author": {"login": "artist"}, "commit": {
        "message": "do not copy this commit body", "committer": {
            "date": DATE, "email": "person" + "@" + "example.test"
        },
    }}],
    "pulls": [{"number": 4, "created_at": DATE, "title": "Public PR",
               "user": {"login": "artist"}, "body": "do not copy this PR body", "html_url": "https://example.test"}],
    "issues": [
        {"number": 4, "pull_request": {}, "title": "Duplicate PR"},
        {"number": 7, "created_at": DATE, "title": "See private" + "@" + "example.test",
         "user": {"login": "bot-name[bot]"}},
    ],
    "releases": [
        {"id": 10, "draft": False, "published_at": DATE, "name": "1.0", "author": {"login": "artist"}},
        {"id": 11, "draft": True, "published_at": DATE, "name": "Do not copy draft release"},
    ],
    "contributors": [
        {"login": "artist", "contributions": 3},
        {"type": "Anonymous", "name": "do not copy this name", "email": "private" + "@" + "example.test",
         "contributions": 2},
    ],
    "forks": [
        {"id": 21, "full_name": "someone/public-fork", "created_at": DATE, "pushed_at": DATE, "private": False},
        {"id": 22, "full_name": "someone/private-fork", "created_at": DATE, "private": True},
    ],
}


class Fixture:
    def __init__(self, *, headers=None, force_failure=None, repository=None):
        self.headers = headers or {}
        self.force_failure = force_failure
        self.calls = []
        self.repository = repository if repository is not None else {
            "private": False, "visibility": "public", "full_name": REPO, "id": 123,
        }

    def fetch(self, url, **_kwargs):
        self.calls.append(url)
        if url == ROOT:
            return self.repository, ""
        target = collector.urlsplit(url)
        endpoint = target.path.rsplit("/", 1)[1]
        if endpoint == self.force_failure:
            raise collector.SnapshotError("fixture returned 429")
        query = collector.parse_qs(target.query)
        expected = {k: [v] for k, v in EXPECTED_QUERIES[endpoint].items()}
        expected["per_page"] = ["100"]
        current = query.pop("page", ["1"])
        if query != expected:
            raise AssertionError(f"Unexpected parameters: {query}")
        if current == ["1"]:
            return ROWS[endpoint], self.headers.get(endpoint, "")
        if current == ["2"] and endpoint == "forks":
            return [{"id": 23, "full_name": "other/public-fork", "created_at": DATE,
                     "pushed_at": None, "private": False}], ""
        raise AssertionError(f"unexpected page {target}")


class SnapshotTests(unittest.TestCase):
    def test_normalizes_only_public_activity_and_omits_sensitive_fields(self):
        fixture = Fixture()
        snap = collector.build_snapshot(REPO, fetch=fixture.fetch)
        self.assertEqual(snap["schema"], 1)
        self.assertEqual(snap["repository"], REPO)
        self.assertEqual(len(fixture.calls), 7)
        self.assertEqual({event["kind"] for event in snap["activity"]}, {"commit", "pull", "issue", "release", "fork"})
        self.assertEqual(len(snap["activity"]), 5)
        self.assertEqual(snap["anonymousCommits"], 2)
        self.assertEqual(snap["contributors"][0]["login"], "artist")
        self.assertEqual(snap["forks"][0]["name"], "someone/public-fork")
        self.assertEqual(snap["forks"][0]["updatedAt"], DATE)
        text = json.dumps(snap)
        self.assertNotIn("example.test", text)
        self.assertNotIn("do not copy", text.lower())
        self.assertNotIn("private-fork", text)
        self.assertNotIn("Duplicate PR", text)
        self.assertNotIn("Public PR", text)
        self.assertEqual(set(snap["coverage"]), set(EXPECTED_QUERIES))

    def test_omits_free_text_titles_names_tags_and_branch_names(self):
        sample_name = "Fictional Exampleperson"
        sample_phone = "+1 (202) 555-0100"
        sample_path = chr(92).join(("C:", "Users", "FictionalExample", "private.txt"))
        fixture = Fixture()
        title_rows = {
            "pulls": [dict(ROWS["pulls"][0], title=sample_name,
                           head={"ref": sample_name}, base={"ref": sample_phone})],
            "issues": [dict(ROWS["issues"][1], title=sample_phone)],
            "releases": [
                dict(ROWS["releases"][0], name=sample_path, tag_name=sample_name),
                {"id": 12, "draft": False, "published_at": DATE, "tag_name": sample_phone},
            ],
        }

        def fetch(url, **kwargs):
            rows, links = fixture.fetch(url, **kwargs)
            endpoint = collector.urlsplit(url).path.rsplit("/", 1)[1]
            return title_rows.get(endpoint, rows), links

        snapshot = collector.build_snapshot(REPO, fetch=fetch)
        events = {row["id"]: row for row in snapshot["activity"]}
        base = f"{collector.WEB}/{REPO}"
        for event_id, title, suffix in (
            ("pull:4", "Pull request #4", "/pull/4"),
            ("issue:7", "Issue #7", "/issues/7"),
            ("release:10", "Release published", "/releases"),
            ("release:12", "Release published", "/releases"),
        ):
            self.assertEqual(events[event_id]["title"], title)
            self.assertEqual(events[event_id]["url"], base + suffix)
            self.assertEqual(events[event_id]["at"], DATE)
        output = json.dumps(snapshot)
        for value in (sample_name, sample_phone, "FictionalExample"):
            self.assertNotIn(value, output)


    def test_pagination_accepts_only_correct_public_numeric_repo_path(self):
        second = f"{collector.API}/repositories/123/forks?sort=newest&per_page=100&page=2"
        fixture = Fixture(headers={"forks": f'<{second}>; rel="next"'})
        snapshot = collector.build_snapshot(REPO, fetch=fixture.fetch)
        self.assertEqual(len(fixture.calls), 8)
        self.assertEqual(len(snapshot["forks"]), 2)
        self.assertEqual({f["updatedAt"] for f in snapshot["forks"]}, {DATE})
        self.assertNotIn("Partial", snapshot["coverage"]["forks"])
        fixture.calls.clear()
        snapshot = collector.build_snapshot(REPO, fetch=fixture.fetch, max_pages=1)
        self.assertEqual(len(fixture.calls), 7)
        self.assertIn("Partial", snapshot["coverage"]["forks"])

    def test_github_issue_cursor_and_page_are_accepted_without_reusing_the_raw_url(self):
        endpoint = "/repositories/123/issues"
        filters = {"per_page": "100", "state": "all", "sort": "created", "direction": "desc"}
        q = "state=all&direction=desc&per_page=100&sort=created&after=Y3Vyc29yOjIy%3D&page=2"
        url = f"{collector.API}{endpoint}?{q}"
        link = collector.next_page(f'<{url}>; rel="next"', {endpoint}, filters, 1)
        self.assertEqual(collector.urlsplit(link).path, endpoint)
        self.assertEqual(collector.parse_qs(collector.urlsplit(link).query)["after"], ["Y3Vyc29yOjIy="])
        malformed = url.replace("Y3Vyc29yOjIy%3D", "abc%0D%0Ahttps%3A")
        with self.assertRaisesRegex(collector.SnapshotError, "invalid next-page cursor"):
            collector.next_page(f'<{malformed}>; rel="next"', {endpoint}, filters, 1)

    def test_hostile_or_out_of_scope_pagination_is_rejected(self):
        params = "?sort=newest&per_page=100&page=2"
        for url in (
            "http://api.github.com/repositories/123/forks" + params,
            "https://api.github.com@example.invalid/repositories/123/forks" + params,
            "https://api.github.com/repositories/999/forks" + params,
            "https://api.github.com/repositories/123/issues" + params,
            "https://api.github.com/repositories/123/forks" + params + "&page=4",
            "https://api.github.com/repositories/123/forks" + params.replace("page=2", "page=9"),
        ):
            fixture = Fixture(headers={"forks": f'<{url}>; rel="next"'})
            with self.subTest(url=url), self.assertRaisesRegex(collector.SnapshotError, "next-page"):
                collector.build_snapshot(REPO, fetch=fixture.fetch)
            self.assertNotIn(url, fixture.calls)

    def test_private_and_internal_repo_fail_before_any_lists(self):
        for private, visibility in [(True, "private"), (False, "internal"), (False, None)]:
            fixture = Fixture(repository={"private": private, "visibility": visibility, "full_name": REPO, "id": 123})
            with self.subTest(visibility=visibility), self.assertRaisesRegex(collector.SnapshotError, "publicly visible"):
                collector.build_snapshot(REPO, fetch=fixture.fetch)
            self.assertEqual(fixture.calls, [ROOT])

    def test_request_error_keeps_previous_snapshot_and_leaves_no_temps(self):
        fixture = Fixture(force_failure="contributors")
        with TemporaryDirectory() as folder, redirect_stderr(StringIO()) as report:
            output = Path(folder) / "activity.json"
            output.write_text('{"old": true}', encoding="utf-8")
            self.assertEqual(collector.main(["--repo", REPO, "--output", str(output)], fetch=fixture.fetch), 1)
            self.assertIn("not replaced", report.getvalue())
            self.assertEqual(json.loads(output.read_text()), {"old": True})
            self.assertEqual(list(Path(folder).iterdir()), [output])

    def test_successfully_replaces_snapshot(self):
        fixture = Fixture()
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            output = Path(folder) / "activity.json"
            output.write_text("before", encoding="utf-8")
            self.assertEqual(collector.main(["--repo", REPO, "--output", str(output)], fetch=fixture.fetch), 0)
            self.assertEqual(json.loads(output.read_text())["repository"], REPO)
            self.assertEqual(list(Path(folder).iterdir()), [output])

    def test_read_only_http_clients_send_no_auth_and_do_not_follow_redirects(self):
        transport = MagicMock()
        response = transport.open.return_value.__enter__.return_value
        response.read.return_value = b'{"private":false}'
        response.headers = {"Link": ""}
        with patch.object(collector, "build_opener", return_value=transport) as opener:
            self.assertEqual(collector.get_json(ROOT), ({"private": False}, ""))
            req = transport.open.call_args.args[0]
            self.assertEqual(req.get_method(), "GET")
            self.assertNotIn("Authorization", req.headers)
            handlers = opener.call_args.args
            self.assertEqual(handlers[0].proxies, {})
            self.assertIsNone(handlers[1].redirect_request(req, None, 302, "", {}, "https://example.test"))
        transport.open.side_effect = HTTPError(ROOT, 429, "", {}, None)
        with patch.object(collector, "build_opener", return_value=transport):
            with self.assertRaisesRegex(collector.SnapshotError, "rate-limited"):
                collector.get_json(ROOT)


if __name__ == "__main__":
    unittest.main()
