"""Verify the local static site without requiring a network connection."""
import argparse
from collections import Counter, deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
import json

ROOT = Path(__file__).resolve().parents[1] / "docs"
BASE = "https://00mpy.github.io/silicon-handoff/"
HOME_SECTIONS = {"workflow.html", "hardware.html", "why.html"}

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.ids, self.headings = [], [], []
        self.header_links, self.non_footer_links = set(), set()
        self.header = self.nav = self.footer = 0
        self.in_head = False
        self.metas, self.canonical, self.lang, self.title, self.jsonld = {}, "", "", "", []
        self.buffer = None
        self.parts = []
    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "head":
            self.in_head = True
        if tag == "header":
            self.header += 1
        elif tag == "nav":
            self.nav += 1
        elif tag == "footer":
            self.footer += 1
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "html":
            self.lang = attrs.get("lang", "")
        if tag == "meta":
            self.metas[attrs.get("name", attrs.get("property"))] = attrs.get("content")
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href", "")
        if tag == "a" and attrs.get("href"):
            href = attrs["href"]
            self.links.append(href)
            if self.header and self.nav:
                self.header_links.add(href)
            if not self.footer:
                self.non_footer_links.add(href)
        elif tag == "img" or (tag == "link" and attrs.get("rel") in {"stylesheet", "icon"}):
            if tag == "img" and "alt" not in attrs:
                raise ValueError("image without alt attribute")
            asset = attrs.get("src" if tag == "img" else "href")
            if not asset:
                raise ValueError("missing asset URL")
            self.links.append(asset)
        if tag == "script" and attrs.get("src"):
            self.links.append(attrs["src"])
        if tag == "h1" or (tag == "title" and self.in_head):
            self.buffer, self.parts = tag, []
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self.buffer, self.parts = tag, []
    def handle_data(self, data):
        if self.buffer:
            self.parts.append(data)
    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "header":
            self.header = max(0, self.header - 1)
        elif tag == "nav":
            self.nav = max(0, self.nav - 1)
        elif tag == "footer":
            self.footer = max(0, self.footer - 1)
        if self.buffer != tag:
            return
        content = "".join(self.parts).strip()
        if tag == "h1":
            self.headings.append(content)
        elif tag == "title":
            self.title = content
        elif tag == "script":
            self.jsonld.append(json.loads(content))
        self.buffer, self.parts = None, []

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-sitemap", action="store_true",
                        help="Generate sitemap.txt after the site passes all other checks.")
    args = parser.parse_args()
    pages = {}
    errors = []
    for path in sorted(ROOT.rglob("*.html")):
        p = Page()
        try:
            p.feed(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as err:
            errors.append((path.relative_to(ROOT), str(err)))
            continue
        pages[path] = p
        relative = path.relative_to(ROOT).as_posix()
        expected = BASE + ("" if relative == "index.html" else relative)
        if not (p.lang and p.title and p.metas.get("description") and len(p.headings) == 1
                and p.jsonld and p.canonical == expected and p.metas.get("og:url") == expected):
            errors.append((relative, "Missing or inconsistent metadata, language, or H1"))
        duplicates = [i for i, n in Counter(p.ids).items() if n > 1]
        if duplicates:
            errors.append((relative, f"Duplicate IDs: {duplicates}"))

    titles = Counter(p.title for p in pages.values())
    descriptions = Counter(p.metas.get("description") for p in pages.values())
    if max(titles.values(), default=0) != 1 or max(descriptions.values(), default=0) != 1:
        errors.append(("site", "Titles or descriptions are not unique"))

    edges = {path: set() for path in pages}
    link_count = 0
    for path, p in pages.items():
        for href in p.links:
            u = urlsplit(href)
            if u.scheme or u.netloc:
                continue
            link_count += 1
            target = (path.parent / unquote(u.path)).resolve() if u.path else path
            if target.is_dir():
                target /= "index.html"
            if not target.is_relative_to(ROOT) or not target.is_file():
                errors.append((path.relative_to(ROOT), f"Broken local link: {href}"))
            elif target in pages:
                edges[path].add(target)
                if u.fragment and unquote(u.fragment) not in pages[target].ids:
                    errors.append((path.relative_to(ROOT), f"Missing fragment: {href}"))

    home = ROOT / "index.html"
    if home not in pages:
        errors.append(("index.html", "Missing or invalid homepage"))
    else:
        for href, label in (("learn.html", "Documentation"), ("activity.html", "Activity")):
            if href not in pages[home].header_links:
                errors.append(("index.html", f"Missing {label} link in the header navigation"))
        for section in sorted(HOME_SECTIONS - pages[home].non_footer_links):
            errors.append(("index.html", f"Missing direct homepage link outside the footer: {section}"))
    for path in pages.keys() - {home}:
        if home not in edges[path]:
            errors.append((path.relative_to(ROOT), "Missing direct return link to the homepage"))
    todo, reachable = deque([home]), set()
    while todo:
        path = todo.popleft()
        if path in reachable:
            continue
        reachable.add(path)
        todo.extend(edges.get(path, ()))
    for path in pages.keys() - reachable:
        errors.append((path.relative_to(ROOT), "No crawlable path from the homepage"))

    sitemap_path = ROOT / "sitemap.txt"
    canonical_urls = {p.canonical for p in pages.values()}
    if not args.write_sitemap:
        try:
            sitemap = sitemap_path.read_text(encoding="utf-8").splitlines()
            if len(sitemap) != len(pages) or set(sitemap) != canonical_urls:
                errors.append(("sitemap.txt", "Sitemap/canonical mismatch"))
        except (OSError, UnicodeError):
            errors.append(("sitemap.txt", "Sitemap is missing or unreadable"))
    for path, reason in errors:
        print(f"{path}: {reason}")
    if errors:
        raise SystemExit(1)
    if args.write_sitemap:
        urls = sorted(canonical_urls, key=lambda url: (url[len(BASE):].count("/"), url))
        sitemap_path.write_text("\n".join(urls) + "\n", encoding="utf-8", newline="\n")
        print("Regenerated sitemap.txt from verified URLs.")
    print(f"PASS: {len(pages)} pages with homepage navigation, {link_count} working local links, and sitemap/metadata agreement.")

if __name__ == "__main__":
    main()
