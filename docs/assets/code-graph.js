(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const EDGE_TYPES = {
    import: ["Import", "#8ce2e5"],
    script: ["Script reference", "#ffcc8b"],
    asset: ["Asset reference", "#c9b1ff"],
    call: ["Resolved call", "#aff8c7"]
  };
  const PER_PAGE = 60;
  const get = (id) => document.getElementById(id);
  const mobile = window.matchMedia("(max-width: 38rem)");
  const collate = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const text = (value, limit) => typeof value === "string" ? Array.from(value).slice(0, limit).join("") : "";
  const count = (n) => Number.isSafeInteger(n) && n >= 0 ? n : null;
  const elem = (tag, contents, cssClass) => {
    const node = document.createElement(tag);
    if (contents !== undefined) node.textContent = contents;
    if (cssClass) node.className = cssClass;
    return node;
  };
  const svg = (tag, attrs, contents) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (contents !== undefined) node.textContent = contents;
    return node;
  };

  function validPath(path) {
    return typeof path === "string" && path.length > 0 && path.length <= 235 &&
      !/[:\\\x00-\x1f]/.test(path) && !path.split("/").some((part) => !part || part === "." || part === "..");
  }

  function model(raw) {
    if (!raw || raw.schema !== 1 || !Array.isArray(raw.nodes) || !Array.isArray(raw.edges)) return null;
    const nodes = new Map();
    raw.nodes.slice(0, 5000).forEach((row) => {
      if (!row || typeof row.id !== "string" || !row.id || row.id.length > 250 ||
          nodes.has(row.id) || !validPath(row.path)) return;
      nodes.set(row.id, {
        id: row.id, path: row.path, label: text(row.label, 110) || row.path.split("/").pop(),
        area: text(row.area, 75) || "Other", symbols: count(row.symbols), incoming: [], outgoing: []
      });
    });
    if (nodes.size === 0) return null;
    const seen = new Set();
    let edges = 0;
    raw.edges.slice(0, 50000).forEach((row) => {
      if (!row || !nodes.has(row.from) || !nodes.has(row.to) ||
          !Object.hasOwn(EDGE_TYPES, row.kind)) return;
      const line = count(row.line) || null;
      const key = JSON.stringify([row.from, row.to, row.kind, line]);
      if (seen.has(key)) return;
      seen.add(key);
      nodes.get(row.from).outgoing.push({ id: row.to, kind: row.kind, line });
      nodes.get(row.to).incoming.push({ id: row.from, kind: row.kind, line });
      edges++;
    });
    const files = [...nodes.values()].sort((a, b) => collate.compare(a.area, b.area) || collate.compare(a.path, b.path));
    const entries = Array.isArray(raw.entrypoints) ? [...new Set(raw.entrypoints.filter((id) => nodes.has(id)))].slice(0, 8) : [];
    return { nodes, files, entries, edges, label: text(raw.label, 150), summary: text(raw.summary, 500) };
  }

  const data = model(window.SILICON_CODE_MAP);
  if (!data) {
    get("graph-source-status").textContent = "No source graph is available in this copy of the site.";
    return;
  }
  const state = {
    id: data.entries[0] || [...data.files].sort((a, b) => degree(b) - degree(a))[0].id,
    shown: PER_PAGE
  };
  function degree(n) { return n.incoming.length + n.outgoing.length; }
  function trunc(value, limit) {
    const chars = Array.from(value);
    return chars.length <= limit ? value : chars.slice(0, limit - 1).join("") + "…";
  }

  function fileButton(n, kind, cssClass, action) {
    const btn = elem("button", undefined, cssClass);
    btn.type = "button";
    btn.append(elem("span", n.label, "graph-file-label"));
    btn.append(elem("span", kind || n.area + " · " + n.path, "graph-file-area"));
    btn.addEventListener("click", action);
    return btn;
  }

  function directory() {
    const q = get("graph-filter").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const area = get("graph-area").value;
    const filtered = data.files.filter((n) =>
      (!area || n.area === area) && q.every((term) => (n.label + " " + n.path + " " + n.area).toLowerCase().includes(term))
    );
    const fragment = document.createDocumentFragment();
    filtered.slice(0, state.shown).forEach((n) => {
      const li = elem("li");
      const b = fileButton(n, "", "", () => choose(n.id, false));
      b.dataset.file = n.id;
      b.setAttribute("aria-pressed", String(state.id === n.id));
      li.append(b);
      fragment.append(li);
    });
    get("graph-files").replaceChildren(fragment);
    get("graph-more").hidden = filtered.length <= state.shown;
    get("graph-results").textContent = filtered.length
      ? filtered.length + (filtered.length === 1 ? " file" : " files") +
        (filtered.length > state.shown ? " · showing " + state.shown : "")
      : "No files match these filters.";
  }

  function groups(edges) {
    const requested = get("graph-kind").value;
    const grouped = new Map();
    edges.forEach((e) => {
      if (requested && requested !== e.kind) return;
      if (!grouped.has(e.id)) grouped.set(e.id, { node: data.nodes.get(e.id), evidence: new Map() });
      const byType = grouped.get(e.id).evidence;
      if (!byType.has(e.kind)) byType.set(e.kind, new Set());
      if (e.line) byType.get(e.kind).add(e.line);
    });
    return [...grouped.values()].sort((a, b) => collate.compare(a.node.path, b.node.path));
  }

  function evidenceLabel(group) {
    return [...group.evidence.entries()].map(([kind, lines]) => {
      const sorted = [...lines].sort((a, b) => a - b);
      const label = EDGE_TYPES[kind][0];
      return sorted.length ? label + " · " + (sorted.length === 1 ? "line " : "lines ") +
        sorted.slice(0, 4).join(", ") + (sorted.length > 4 ? ", …" : "") : label;
    }).join("; ");
  }

  function connectedList(id, items, hint) {
    const target = get(id);
    if (!items.length) {
      target.replaceChildren(elem("li", hint, "graph-muted"));
      return;
    }
    const fragment = document.createDocumentFragment();
    items.forEach((group) => {
      const li = elem("li");
      const b = fileButton(group.node, group.node.path, "", () => choose(group.node.id, true));
      b.append(elem("span", evidenceLabel(group), "graph-edge-evidence"));
      li.append(b);
      fragment.append(li);
    });
    target.replaceChildren(fragment);
  }

  function diagram(selected, ins, outs) {
    const narrow = mobile.matches;
    const slices = narrow ? 2 : 4;
    const incoming = ins.slice(0, slices);
    const outgoing = outs.slice(0, slices);
    const canvas = get("graph-canvas");
    canvas.setAttribute("viewBox", narrow ? "0 0 340 284" : "0 0 720 302");
    canvas.replaceChildren();
    const defs = svg("defs", {});
    for (const [k, [label, color]] of Object.entries(EDGE_TYPES)) {
      const marker = svg("marker", {
        id: "code-graph-arrow-" + k, markerWidth: 7, markerHeight: 7,
        refX: 7, refY: 3, orient: "auto", viewBox: "0 0 7 6"
      });
      marker.append(svg("path", { d: "M 0 0 L 7 3 L 0 6 Z", fill: color }));
      defs.append(marker);
    }
    canvas.append(defs);
    const center = narrow ? [80, 110, 180, 49] : [263, 123, 194, 55];
    function coordinates(inbound, index, total) {
      if (narrow) return [total === 1 ? 97 : 6 + index * 173, inbound ? 40 : 200, 146, 41];
      const y = total === 1 ? 127 : 35 + index * 64;
      return [inbound ? 8 : 556, y, 156, 43];
    }
    function link(from, to, kind) {
      let d;
      if (narrow) {
        const [a, b, w, h] = from, [x, y, v] = to;
        const cx = a + w / 2, cy = b + h, tx = x + v / 2, my = (cy + y) / 2;
        d = "M " + cx + " " + cy + " C " + cx + " " + my + " " + tx + " " + my + " " + tx + " " + y;
      } else {
        const [x, y, w, h] = from, [u, v, , z] = to;
        const sx = x + w, sy = y + h / 2, ty = v + z / 2, mid = (sx + u) / 2;
        d = "M " + sx + " " + sy + " C " + mid + " " + sy + " " + mid + " " + ty + " " + u + " " + ty;
      }
      canvas.append(svg("path", { d, class: "graph-edge edge-" + kind,
        "marker-end": "url(#code-graph-arrow-" + kind + ")", "aria-hidden": "true" }));
    }
    function box(n, rect, focus, direction) {
      const [x, y, w, h] = rect;
      const group = svg("g", { class: focus ? "graph-focal" : "graph-neighbour" });
      group.append(svg("title", {}, n.path));
      group.append(svg("rect", { class: "graph-box", x, y, width: w, height: h, rx: 7 }));
      group.append(svg("text", { x: x + w / 2, y: y + h / 2, dy: ".34em", "aria-hidden": "true" }, trunc(n.label, focus ? 22 : 18)));
      if (focus) {
        group.setAttribute("role", "img");
        group.setAttribute("aria-label", "Selected file: " + n.path);
      } else {
        group.setAttribute("role", "button");
        group.setAttribute("tabindex", "0");
        group.setAttribute("aria-label", direction + ": " + n.path + ". Show this file.");
        group.addEventListener("click", () => choose(n.id, true));
        group.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            choose(n.id, true);
          }
        });
      }
      canvas.append(group);
    }
    const inLabel = narrow ? [170, 24] : [85, 18];
    const outLabel = narrow ? [170, 268] : [634, 18];
    canvas.append(svg("text", { class: "graph-direction", x: inLabel[0], y: inLabel[1] }, "REFERENCED BY"));
    canvas.append(svg("text", { class: "graph-direction", x: outLabel[0], y: outLabel[1] }, "REFERENCES"));
    incoming.forEach((g, i) => link(coordinates(true, i, incoming.length), center, g.evidence.keys().next().value));
    outgoing.forEach((g, i) => link(center, coordinates(false, i, outgoing.length), g.evidence.keys().next().value));
    incoming.forEach((g, i) => box(g.node, coordinates(true, i, incoming.length), false, "Referenced by"));
    outgoing.forEach((g, i) => box(g.node, coordinates(false, i, outgoing.length), false, "References"));
    box(selected, center, true);
    const omitted = ins.length + outs.length - incoming.length - outgoing.length;
    get("graph-caption").textContent = !ins.length && !outs.length
      ? "No matching relationships for this file. Try changing the relationship filter or choosing another file."
      : "Arrows point toward the referenced file. A line shows one relationship type for that pair." +
        (omitted ? " " + omitted + " more connected " + (omitted === 1 ? "file is" : "files are") + " listed below." :
          " The lists below show all matching evidence.");
  }

  function show(announce) {
    const n = data.nodes.get(state.id);
    const incoming = groups(n.incoming), outgoing = groups(n.outgoing);
    get("graph-map-heading").textContent = n.label;
    get("graph-node-path").textContent = n.path;
    get("graph-node-meta").textContent = n.area + (n.symbols === null ? "" : " · " + n.symbols +
      (n.symbols === 1 ? " indexed symbol" : " indexed symbols"));
    for (const b of get("graph-files").querySelectorAll("button")) {
      b.setAttribute("aria-pressed", String(b.dataset.file === state.id));
    }
    diagram(n, incoming, outgoing);
    connectedList("graph-incoming", incoming, "No matching incoming relationships.");
    connectedList("graph-outgoing", outgoing, "No matching outgoing relationships.");
    if (announce) get("graph-announcement").textContent =
      n.label + ": " + incoming.length + " incoming, " + outgoing.length + " outgoing.";
  }

  function choose(id, focusHeading) {
    if (!data.nodes.has(id)) return;
    state.id = id;
    show(true);
    if (focusHeading) get("graph-map-heading").focus({ preventScroll: true });
  }

  get("graph-source-label").textContent = data.label || "Static source map";
  get("graph-source-status").textContent = data.summary || "Relationships extracted from the local source snapshot.";
  get("graph-files-total").textContent = data.nodes.size.toLocaleString();
  get("graph-edges-total").textContent = data.edges.toLocaleString();
  get("graph-totals").hidden = false;
  get("graph-explorer").hidden = false;
  [...new Set(data.files.map((n) => n.area))].sort(collate.compare).forEach((area) => {
    const option = elem("option", area);
    option.value = area;
    get("graph-area").append(option);
  });
  data.entries.forEach((id) => {
    const btn = elem("button", data.nodes.get(id).label, "graph-button");
    btn.type = "button";
    btn.addEventListener("click", () => choose(id, false));
    get("graph-entry-links").append(btn);
  });
  get("graph-entries").hidden = !data.entries.length;
  get("graph-filter").addEventListener("input", () => { state.shown = PER_PAGE; directory(); });
  get("graph-area").addEventListener("change", () => { state.shown = PER_PAGE; directory(); });
  get("graph-kind").addEventListener("change", () => show(true));
  get("graph-more").addEventListener("click", () => { state.shown += PER_PAGE; directory(); });
  mobile.addEventListener("change", () => show(false));
  directory();
  show(false);
})();
