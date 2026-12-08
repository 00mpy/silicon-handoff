"""Render the compact component guide map. Run with --write to update the HTML."""
from __future__ import annotations

import argparse
from html import escape
from pathlib import Path


COMPONENTS = Path(__file__).resolve().parents[1] / "docs" / "components"
START = "<!-- BEGIN GENERATED COMPONENT MAP -->"
END = "<!-- END GENERATED COMPONENT MAP -->"
STYLE = '<link rel="stylesheet" href="../assets/component-map.css">'
OLD_LAYOUT = '<div class="container band"><article class="doc-body">'
MAP_LAYOUT = '<div class="container band component-with-map">'
ARTICLE = '<article class="doc-body">'
# Compact counterpart of workflow.html: positions and labels are in reading order.
NODES = {
    "online": (5, 25, 98, "Optional online help", ("Online", "help")),
    "handoff": (121, 25, 109, "Local review bridge", ("Local", "bridge")),
    "controller": (382, 25, 109, "Windows control panel", ("Control", "panel")),
    "routing": (121, 103, 109, "Task routing", ("Task", "routing")),
    "code-map": (250, 81, 109, "CPU code map", ("CPU", "code map")),
    "knowledge-graph": (121, 173, 109, "Knowledge graph", ("Knowledge", "graph")),
    "npu": (250, 153, 109, "Intel NPU retrieval", ("NPU", "retrieval")),
    "opencode": (382, 112, 109, "OpenCode", ("OpenCode",)),
    "model-checks": (5, 226, 98, "Model checks", ("Model", "checks")),
    "gpu": (250, 226, 109, "GPU generation", ("GPU", "generation")),
    "bonsai": (382, 226, 109, "Bonsai on Arc", ("Bonsai", "on Arc")),
    "review-gate": (121, 295, 109, "Review gate", ("Review", "gate")),
}
OPTIONAL = {"online", "model-checks"}
HEIGHT = 48
ARROWS = (
    "M175 73v27", "M230 127h10v-22h7", "M230 127h10v50h7",
    "M359 105h11v21h9", "M359 177h11v-31h9",
    "M436 73v36", "M436 160v63", "M121 141h-5v109h131",
    "M175 151v19", "M230 194h17",
    "M382 250H362", "M491 136h7v183H233",
)
OPTIONAL_ARROWS = ("M103 49h15", "M54 226V76")


def shape(x, y, width, lines, active=False):
    text_x, text_y = x + width / 2, y + (30 if len(lines) == 1 else 20)
    spans = "".join(
        f'<tspan x="{text_x:g}" dy="{0 if i == 0 else 19}">{escape(line)}</tspan>'
        for i, line in enumerate(lines)
    )
    # The outlined corner marks the active node independently of the fill colour.
    corner = (f'<path class="mini-map-corner" d="M{x + 10} {y + 16}v-6h6"/>'
              if active else "")
    return (
        f'<rect class="mini-map-node" x="{x}" y="{y}" width="{width}" '
        f'height="{HEIGHT}" rx="7"/>{corner}'
        f'<text x="{text_x:g}" y="{text_y}" text-anchor="middle">{spans}</text>'
    )


def render(current):
    links = []
    for key, (x, y, width, label, lines) in NODES.items():
        style = "mini-map-optional" if key in OPTIONAL else "mini-map-review" if key == "review-gate" else ""
        css_class = f' class="{style}"' if style else ""
        selected = ' aria-current="page"' if key == current else ""
        links.append(
            f'<a href="{key}.html"{css_class}{selected} aria-label="{escape(label)}">'
            f'{shape(x, y, width, lines, key == current)}</a>'
        )
    local_edges = "\n".join(f'<path d="{line}"/>' for line in ARROWS)
    optional_edges = "\n".join(f'<path d="{line}"/>' for line in OPTIONAL_ARROWS)
    nodes = "\n".join(links)
    label = escape(NODES[current][3])
    return f"""{START}
<figure class="mini-map" aria-labelledby="mini-map-caption">
<figcaption id="mini-map-caption">
<span class="eyebrow">Workflow position</span>
<strong>You are here: {label}</strong>
</figcaption>
<svg viewBox="0 0 507 350" xmlns="http://www.w3.org/2000/svg" role="group" aria-labelledby="mini-map-title mini-map-description">
<title id="mini-map-title">Compact workflow map</title>
<desc id="mini-map-description">The local bridge uses the CPU to build the code map and can check authored knowledge graph references before ranking. The Intel NPU can rank candidates; the GPU is the default for generation. OpenCode calls Bonsai on Arc, which runs on that GPU. OpenCode sends findings or a proposed patch to the review gate, where a reviewer checks them before use. Dashed arrows mark optional help and model checks. Select a component to read its guide.</desc>
<defs>
<marker id="mini-map-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0l8 4-8 4z" fill="#4BBCFF"/></marker>
<marker id="mini-map-optional-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0l8 4-8 4z" fill="#FFD586"/></marker>
</defs>
<rect class="mini-map-local" x="112" y="3" width="393" height="344" rx="10"/>
<text class="mini-map-zone mini-map-zone-optional" x="8" y="17">BY REQUEST</text>
<text class="mini-map-zone" x="122" y="17">ON THIS WINDOWS WORKSTATION</text>
<g class="mini-map-edges" marker-end="url(#mini-map-arrow)" aria-hidden="true">
{local_edges}
</g>
<g class="mini-map-edges mini-map-optional-edges" marker-end="url(#mini-map-optional-arrow)" aria-hidden="true">
{optional_edges}
</g>
{nodes}
</svg>
<p class="mini-map-footer"><span>Dashed lines: optional handoffs.</span><a href="../workflow.html">Full workflow map</a></p>
</figure>
{END}"""


def update(html, current):
    block = render(current)
    if START in html:
        begin = html.index(START)
        end = html.index(END, begin) + len(END)
        return html[:begin] + block + html[end:]
    css = '<link rel="stylesheet" href="../assets/docs.css">'
    if html.count(OLD_LAYOUT) != 1 or html.count(css) != 1:
        raise ValueError(f"Cannot locate the component layout: {current}")
    html = html.replace(css, css + "\n" + STYLE, 1)
    return html.replace(OLD_LAYOUT, f"{MAP_LAYOUT}\n{block}\n{ARTICLE}", 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update all component guides.")
    args = parser.parse_args()
    stale = []
    for component in NODES:
        path = COMPONENTS / f"{component}.html"
        # Keep the existing newline style and leave all non-map content intact.
        with path.open(encoding="utf-8", newline="") as file:
            original = file.read()
        new = update(original.replace("\r\n", "\n"), component)
        if "\r\n" in original:
            new = new.replace("\n", "\r\n")
        if new != original:
            stale.append(path.name)
            if args.write:
                with path.open("w", encoding="utf-8", newline="") as file:
                    file.write(new)
    if stale and not args.write:
        parser.exit(1, "Stale component maps: " + ", ".join(stale) + ". Run with --write.\n")
    print(f"{'Updated' if stale else 'Verified'} {len(NODES)} component maps.")


if __name__ == "__main__":
    main()
