"""Write or check the shared, static navigation on every documentation page."""

from argparse import ArgumentParser
from html import escape
from pathlib import Path
from posixpath import relpath
import re

DOCS = Path(__file__).resolve().parents[1] / "docs"
MENU = (
    ("index.html", "Home"),
    ("learn.html", "Documentation"),
    ("workflow.html", "Workflow map"),
    ("hardware.html", "Windows setup"),
    ("activity.html", "Activity"),
    ("why.html", "About the project"),
)
HEADER = re.compile(r"<header\b[^>]*>.*?</header>", re.S)
NAV = re.compile(r"<nav\b[^>]*>.*?</nav>", re.S)


def navigation(current):
    directory = current.rpartition("/")[0] or "."
    links = []
    for target, label in MENU:
        marker = ""
        if current == target:
            marker = ' aria-current="page"'
        elif target == "learn.html" and (current.startswith("components/") or current == "code-graph.html"):
            marker = ' aria-current="location"'
        href = escape(relpath(target, directory), quote=True)
        links.append(f'<a href="{href}"{marker}>{escape(label)}</a>')
    return '<nav aria-label="Project pages">' + "".join(links) + "</nav>"


def with_navigation(html, page):
    first = HEADER.search(html)
    if not first:
        raise ValueError("No site header")
    updated, count = NAV.subn(lambda _: navigation(page), first[0])
    if count != 1:
        raise ValueError("Expected one primary navigation in the site header")
    return html[:first.start()] + updated + html[first.end():]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update static HTML; default is a drift check.")
    args = parser.parse_args()
    missing = [path for path, _ in MENU if not (DOCS / path).is_file()]
    if missing:
        parser.error(f"Missing menu pages: {', '.join(missing)}")
    updates = []
    for file in sorted(DOCS.rglob("*.html")):
        page = file.relative_to(DOCS).as_posix()
        old = file.read_text(encoding="utf-8")
        try:
            new = with_navigation(old, page)
        except ValueError as error:
            parser.error(f"{page}: {error}")
        if old != new:
            updates.append((file, page, new))
    if args.write:
        for file, _, updated in updates:
            file.write_text(updated, encoding="utf-8", newline="\n")
        print(f"Applied shared navigation on {len(updates)} pages.")
    elif updates:
        for _, page, _ in updates:
            print(f"{page}: primary navigation differs; rerun with --write.")
        raise SystemExit(1)
    else:
        print("PASS: All pages use the shared navigation with matching context.")


if __name__ == "__main__":
    main()
