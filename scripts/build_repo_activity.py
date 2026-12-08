"""Build a public-only GitHub activity snapshot. No credentials or writes to GitHub."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


API = "https://api.github.com"
WEB = "https://github.com"
REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}\Z")
LOGIN = re.compile(r"[A-Za-z0-9-]{1,100}(?:\[bot\])?\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z", re.IGNORECASE)
MAX_BYTES = 12 * 1024 * 1024
PER_PAGE = 100
SOURCES = {
    "commits": ({}, "Default-branch commit history; dated by committer time. Commit messages are omitted."),
    "pulls": ({"state": "all", "sort": "created", "direction": "desc"}, "Public pull requests in all states, dated when opened. Original titles are omitted."),
    "issues": ({"state": "all", "sort": "created", "direction": "desc"}, "Public issues in all states, dated when opened. Original titles are omitted and pull requests are not counted again."),
    "releases": ({}, "Published releases, excluding drafts, dated when published. Names and tags are omitted."),
    "contributors": ({"anon": "1"}, "Accounts GitHub attributes commits to; anonymous commits are counted without names or emails. GitHub may cache these figures and only links the first 500 author emails to accounts."),
    "forks": ({"sort": "newest"}, "Currently visible direct public forks, dated when created. Deleted, private and indirect forks are not tracked. Last activity uses last push when available; otherwise creation."),
}


class SnapshotError(ValueError):
    """A source did not return a safe, usable snapshot."""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        return None


def valid_repo(value):
    return (isinstance(value, str) and REPO.fullmatch(value)
            and value.split("/")[1] not in {".", ".."})


def get_json(url, *, empty_commits=False):
    # No ambient netrc, token, cookie or proxy credentials. Never follow redirects.
    opener = build_opener(ProxyHandler({}), NoRedirects())
    request = Request(url, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Silicon-Handoff-Activity",
    }, method="GET")
    try:
        with opener.open(request, timeout=15) as response:
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise SnapshotError("GitHub response exceeded the allowed size.")
            return json.loads(raw), response.headers.get("Link", "")
    except HTTPError as exc:
        code = exc.code
        try:
            if code == 409 and empty_commits:
                payload = json.loads(exc.read(4096))
                if isinstance(payload, dict) and payload.get("message") == "Git Repository is empty.":
                    return [], ""
        except (ValueError, UnicodeError, OSError, RecursionError):
            pass
        finally:
            exc.close()
        if code in {403, 429}:
            raise SnapshotError("GitHub denied or rate-limited a request; retry later.") from None
        raise SnapshotError(f"GitHub returned HTTP {code}; no snapshot was replaced.") from None
    except (ValueError, UnicodeError, RecursionError, URLError, TimeoutError, OSError) as exc:
        if isinstance(exc, SnapshotError):
            raise
        raise SnapshotError("A GitHub request failed or returned invalid JSON.") from None


def next_page(header, paths, filters, current_page):
    # GitHub may switch from /repos/owner/name to /repositories/numeric-id.
    links = re.findall(r'<([^>]+)>\s*;\s*rel="([^"]+)"', header)
    urls = [url for url, rel in links if "next" in rel.split()]
    if not urls:
        if re.search(r'rel\s*=\s*"?next\b', header):
            raise SnapshotError("Malformed next-page link.")
        return None
    if len(urls) != 1 or any(c.isspace() for c in urls[0]):
        raise SnapshotError("Ambiguous next-page link.")
    try:
        url = urlsplit(urls[0])
        query = parse_qs(url.query, strict_parsing=True, keep_blank_values=True,
                         max_num_fields=12)
    except ValueError:
        raise SnapshotError("Invalid next-page link.") from None
    paging = {}
    cursor = query.pop("after", None)
    page = query.pop("page", None)
    if cursor is not None:
        if len(cursor) != 1 or not re.fullmatch(r"[A-Za-z0-9_+/=-]{1,512}", cursor[0]):
            raise SnapshotError("GitHub returned an invalid next-page cursor.")
        paging["after"] = cursor[0]
    if page is not None:
        if page != [str(current_page + 1)]:
            raise SnapshotError("GitHub returned an unexpected next-page number.")
        paging["page"] = page[0]
    if (url.scheme != "https" or url.netloc != "api.github.com"
            or url.path not in paths or url.fragment or not paging
            or query != {k: [v] for k, v in filters.items()}):
        raise SnapshotError("GitHub returned an unexpected next-page link.")
    # Rebuild from the approved origin, exact endpoint/filters, and a bounded cursor.
    return f"{API}{url.path}?{urlencode({**filters, **paging})}"


def fetch_list(fetch, repository, repo_id, source, query, max_pages):
    filters = {"per_page": str(PER_PAGE), **query}
    path = f"/repos/{repository}/{source}"
    url = f"{API}{path}?{urlencode(filters)}"
    paths = {path, f"/repositories/{repo_id}/{source}"}
    rows = []
    for page in range(1, max_pages + 1):
        result, header = fetch(url, empty_commits=source == "commits" and page == 1)
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise SnapshotError(f"GitHub did not return a valid {source} list.")
        if len(result) > PER_PAGE:
            raise SnapshotError(f"GitHub returned too many {source} rows in one page.")
        rows.extend(result)
        url = next_page(header, paths, filters, page)
        if url is None:
            return rows, False
    return rows, True


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise SnapshotError("GitHub returned a missing or invalid timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError("timestamp has no UTC offset")
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise SnapshotError("GitHub returned an invalid timestamp.") from None


def positive(value, label, zero_allowed=False):
    if type(value) is not int or value < (0 if zero_allowed else 1):
        raise SnapshotError(f"Missing or invalid {label}.")
    return value


def login(value, fallback="Unattributed"):
    return value if isinstance(value, str) and LOGIN.fullmatch(value) else fallback


def actor(row, field="user"):
    member = row.get(field)
    return login(member.get("login") if isinstance(member, dict) else None)


def entries(data, repository):
    base = f"{WEB}/{repository}"
    timeline, accounts, forks = {}, {}, {}
    anon = 0

    def add(key, kind, at, title, who, url):
        timeline.setdefault(key, {
            "id": key, "kind": kind, "at": timestamp(at),
            "title": title, "actor": who, "url": url,
        })

    for row in data["commits"]:
        sha = row.get("sha")
        commit = row.get("commit")
        if not isinstance(sha, str) or not SHA.fullmatch(sha) or not isinstance(commit, dict):
            raise SnapshotError("GitHub returned an invalid commit.")
        committer = commit.get("committer")
        if not isinstance(committer, dict):
            raise SnapshotError("GitHub returned an invalid committer timestamp.")
        add(f"commit:{sha}", "commit", committer.get("date"), f"Commit {sha[:8]}",
            actor(row, "author"), f"{base}/commit/{sha}")

    for source, kind, label in (("pulls", "pull", "Pull request"), ("issues", "issue", "Issue")):
        for row in data[source]:
            if source == "issues" and "pull_request" in row:
                continue
            number = positive(row.get("number"), f"{kind} number")
            endpoint = "pull" if kind == "pull" else "issues"
            add(f"{kind}:{number}", kind, row.get("created_at"),
                f"{label} #{number}", actor(row),
                f"{base}/{endpoint}/{number}")

    for row in data["releases"]:
        if row.get("draft") is not False or not row.get("published_at"):
            continue
        ident = positive(row.get("id"), "release ID")
        add(f"release:{ident}", "release", row["published_at"],
            "Release published",
            actor(row, "author"), f"{base}/releases")

    for row in data["contributors"]:
        commits = positive(row.get("contributions"), "contributor count", zero_allowed=True)
        who = login(row.get("login"), "")
        if not who:
            anon += commits
        else:
            # Do not synthesize URLs using untrusted API-provided values.
            accounts.setdefault(who.casefold(), {"login": who, "commits": commits, "url": f"{WEB}/{who}"})

    for row in data["forks"]:
        if row.get("private") is not False:
            continue
        ident = positive(row.get("id"), "fork ID")
        name = row.get("full_name")
        if not valid_repo(name):
            raise SnapshotError("GitHub returned an invalid public fork name.")
        url = f"{WEB}/{name}"
        created = timestamp(row.get("created_at"))
        forks.setdefault(ident, {"name": name, "createdAt": created,
                                 "updatedAt": timestamp(row.get("pushed_at") or created), "url": url})
        add(f"fork:{ident}", "fork", created, f"Fork created: {name}", name.split("/")[0], url)

    return {
        "activity": sorted(timeline.values(), key=lambda v: (v["at"], v["id"]), reverse=True),
        "contributors": sorted(accounts.values(), key=lambda v: (-v["commits"], v["login"].casefold())),
        "forks": sorted(forks.values(), key=lambda v: (v["createdAt"], v["name"]), reverse=True),
        "anonymousCommits": anon,
    }


def build_snapshot(repository, *, max_pages=5, fetch=get_json):
    if not valid_repo(repository):
        raise SnapshotError("Use a GitHub repository name in owner/repository form.")
    if type(max_pages) is not int or not 1 <= max_pages <= 9:
        raise SnapshotError("The per-source page limit must be from 1 to 9.")
    public, _ = fetch(f"{API}/repos/{repository}")
    if (not isinstance(public, dict) or public.get("private") is not False
            or public.get("visibility") != "public"
            or not isinstance(public.get("full_name"), str)
            or public["full_name"].casefold() != repository.casefold()):
        raise SnapshotError("The requested repository was not confirmed publicly visible.")
    repo_id = positive(public.get("id"), "repository ID")
    canonical = public["full_name"]
    data, coverage = {}, {}
    for source, (query, description) in SOURCES.items():
        data[source], capped = fetch_list(fetch, canonical, repo_id, source, query, max_pages)
        if capped:
            description += f" Partial: stopped at the {max_pages}-page limit; more rows are available."
        coverage[source] = description
    return {
        "schema": 1, "repository": canonical, "fetchedAt": timestamp(datetime.now(timezone.utc).isoformat()),
        "coverage": coverage, **entries(data, canonical),
    }


def write_snapshot(output, snapshot):
    # Replace only after successful fetch/validation and serialisation.
    fd, name = tempfile.mkstemp(prefix=".repo-activity-", suffix=".tmp", dir=output.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(snapshot, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, output)
    finally:
        Path(name).unlink(missing_ok=True)


def main(argv=None, *, fetch=get_json):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, metavar="OWNER/REPO")
    parser.add_argument("--output", required=True, type=Path, help="Explicit JSON output file (parent must exist).")
    parser.add_argument("--max-pages", type=int, default=5, metavar="1-9",
                        help="Maximum pages of 100 entries per source; default 5. Capped sources are labelled.")
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".json" or not args.output.parent.is_dir():
        parser.error("--output must name a JSON file in an existing directory.")
    try:
        snapshot = build_snapshot(args.repo, max_pages=args.max_pages, fetch=fetch)
        write_snapshot(args.output, snapshot)
    except (SnapshotError, OSError, UnicodeError) as exc:
        detail = str(exc) if isinstance(exc, SnapshotError) else "Could not write the output file."
        print(f"{detail} The previous snapshot was not replaced.", file=sys.stderr)
        return 1
    print(f"Public snapshot generated with {len(snapshot['activity'])} activity entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
