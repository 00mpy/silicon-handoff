(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const DAY = 86400000;
  const PREVIEW = window.location.protocol === "file:";
  const MAX_ROWS = 20000;
  const KINDS = {
    commit: ["Commit", "Commits"],
    pull: ["Pull request", "Pull requests"],
    issue: ["Issue", "Issues"],
    release: ["Release", "Releases"],
    fork: ["Fork", "Forks"],
  };
  const SOURCES = { commits: "Commits", pulls: "Pull requests", issues: "Issues", releases: "Releases", contributors: "Contributors", forks: "Forks" };
  const dateFormat = new Intl.DateTimeFormat("en", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
  const shortFormat = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" });
  const momentFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
  const number = new Intl.NumberFormat("en");
  const state = { data: null, window: null, historyLimit: 12, contributorLimit: 12, forkLimit: 12 };
  let loading = false;

  function node(name, text = "", className = "") {
    const out = document.createElement(name);
    out.textContent = text;
    if (className) out.className = className;
    return out;
  }
  function text(value, maximum) {
    if (typeof value !== "string" || !value.trim()) throw new Error("Invalid snapshot text");
    return value.trim().slice(0, maximum);
  }
  function timestamp(value) {
    if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value)) throw new Error("Invalid snapshot date");
    const moment = Date.parse(value);
    if (!Number.isFinite(moment)) throw new Error("Invalid snapshot date");
    return moment;
  }
  function count(value) {
    if (!Number.isSafeInteger(value) || value < 0) throw new Error("Invalid snapshot count");
    return value;
  }
  function githubUrl(value) {
    if (PREVIEW || typeof value !== "string" || value.length > 2048) return null;
    try {
      const url = new URL(value);
      return url.origin === "https://github.com" && !url.username && !url.password ? url.href : null;
    } catch {
      return null;
    }
  }
  function rows(list, transform) {
    if (!Array.isArray(list) || list.length > MAX_ROWS) throw new Error("Invalid snapshot list");
    return list.map(transform);
  }
  function snapshot(data) {
    if (!data || data.schema !== 1 || !data.coverage) throw new Error("Unsupported snapshot format");
    const unique = new Set();
    const activity = rows(data.activity, (item) => {
      if (!Object.hasOwn(KINDS, item.kind)) throw new Error("Unknown activity type");
      const id = text(item.id, 96);
      if (unique.has(id)) throw new Error("Duplicate activity ID");
      unique.add(id);
      return { id, kind: item.kind, at: timestamp(item.at), title: text(item.title, 220), actor: text(item.actor || "Unknown actor", 80), url: githubUrl(item.url) };
    }).sort((a,b) => b.at - a.at || a.id.localeCompare(b.id));
    const contributors = rows(data.contributors, (item) => ({ login: text(item.login, 80), commits: count(item.commits), url: githubUrl(item.url) })).sort((a,b) => b.commits - a.commits || a.login.localeCompare(b.login));
    const forks = rows(data.forks, (item) => ({ name: text(item.name, 140), createdAt: timestamp(item.createdAt), updatedAt: timestamp(item.updatedAt), url: githubUrl(item.url) })).sort((a,b) => b.createdAt - a.createdAt || a.name.localeCompare(b.name));
    const coverage = Object.fromEntries(Object.keys(SOURCES).map((key) => [key, text(data.coverage[key], 560)]));
    const partial = data.partial === true || data.truncated === true || Object.values(coverage).some((line) => /\b(?:partial|truncated|capped|could not|unavailable)\b/i.test(line));
    let first = Infinity;
    let last = -Infinity;
    const include = (at) => { first = Math.min(first, at); last = Math.max(last, at); };
    for (const record of activity) include(record.at);
    for (const fork of forks) { include(fork.createdAt); include(fork.updatedAt); }
    const recordDates = Number.isFinite(first) ? [first, last] : null;
    return { repository: text(data.repository, 140), fetchedAt: timestamp(data.fetchedAt), coverage, partial, activity, contributors, forks, recordDates, anonymousCommits: count(data.anonymousCommits) };
  }

  function demoSnapshot() {
    const fetchedAt = "2026-12-08T09:00:00Z";
    const before = (age) => new Date(Date.parse(fetchedAt) - DAY * age).toISOString();
    const stories = {
      commit: ["Add configuration examples", "Check a clean Windows install", "Document the hardware fallback", "Update the workflow guide", "Improve local test output", "Add a diagnostic fixture"],
      pull: ["Refine the Windows setup guide", "Add an offline verification recipe", "Review branch-safety notes", "Make the logs easier to scan"],
      issue: ["Clarify the check-only flag", "Request a portable example", "Report an ambiguous model setting", "Add a troubleshooting note"],
      release: ["Example release 0.4", "Example release 0.3", "Example release 0.2"],
    };
    const actors = ["example-alex", "example-jules", "example-mika", "example-river", "example-sam"];
    const commits = [0,1,1,3,4,7,8,10,12,12,16,21,22,27,29,33,37,38,46,47,53,61,62,68,74,77,80,91,97,110,115,133,146,168,184];
    const pulls = [2,9,12,22,28,39,44,62,74,111,149];
    const issues = [4,11,12,20,27,28,42,53,72,86,107,165];
    const releases = [5,43,117];
    const forks = [
      { name: "example-fern/silicon-handoff", createdAt: before(6), updatedAt: before(2) },
      { name: "example-wren/review-lab", createdAt: before(18), updatedAt: before(1) },
      { name: "example-cedar/handoff-experiments", createdAt: before(48), updatedAt: before(13) },
      { name: "example-lake/windows-ai-notes", createdAt: before(108), updatedAt: before(101) },
    ];
    const activity = Object.entries({ commit: commits, pull: pulls, issue: issues, release: releases }).flatMap(([kind, offsets]) =>
      offsets.map((age, index) => ({ id: kind + index, kind, at: before(age), title: stories[kind][index % stories[kind].length], actor: actors[(index + age) % actors.length] })));
    forks.forEach((fork, index) => activity.push({ id: "fork" + index, kind: "fork", at: fork.createdAt, title: fork.name, actor: fork.name.split("/")[0] }));
    const coverage = Object.fromEntries(Object.keys(SOURCES).map((key) => [key, "Fictional entries for previewing this view. These are not GitHub records."]));
    return { schema: 1, repository: "example/silicon-handoff", fetchedAt, coverage, activity, contributors: actors.map((login, i) => ({ login, commits: [13, 8, 6, 4, 2][i] })), forks, anonymousCommits: 2 };
  }

  function stamp(date, precise = false) {
    const out = node("time", precise ? momentFormat.format(date) + " UTC" : dateFormat.format(date));
    out.dateTime = new Date(date).toISOString();
    return out;
  }
  function label(title, url) {
    const out = node(url ? "a" : "span", title);
    if (url) out.href = url;
    return out;
  }
  function bounds() {
    const newest = Math.max(state.data.fetchedAt, state.data.activity[0]?.at ?? 0);
    const end = (Math.floor(newest / DAY) + 1) * DAY;
    const amount = $("activity-range").value;
    if (amount !== "all") return [end - Number(amount) * DAY, end];
    const oldest = state.data.activity.at(-1)?.at ?? newest;
    return [Math.floor(oldest / DAY) * DAY, end];
  }
  function periodLabel([start, end]) {
    return end - start === DAY ? dateFormat.format(start) : dateFormat.format(start) + " to " + dateFormat.format(end - DAY);
  }
  function filtered([start, end]) {
    const kind = $("activity-kind").value;
    return state.data.activity.filter((item) => item.at >= start && item.at < end && (kind === "all" || item.kind === kind));
  }
  function paintWindow() {
    const graph = $("activity-chart");
    for (const btn of graph.querySelectorAll("button")) btn.setAttribute("aria-pressed", String(state.window !== null && btn.dataset.start === String(state.window[0])));
    $("clear-window").hidden = state.window === null;
  }
  function renderChart() {
    const [start, end] = bounds();
    const days = (end - start) / DAY;
    const length = Math.min(days, 12);
    const bins = Array.from({length}, (_, i) => ({ start: start + Math.floor(i * days / length) * DAY, end: start + Math.floor((i + 1) * days / length) * DAY, kinds: {}, total: 0 }));
    for (const event of filtered([start, end])) {
      const bin = bins.find((part) => event.at >= part.start && event.at < part.end);
      if (bin) { bin.kinds[event.kind] = (bin.kinds[event.kind] || 0) + 1; bin.total++; }
    }
    const scale = Math.max(1, ...bins.map((bin) => bin.total));
    const chart = $("activity-chart");
    chart.style.setProperty("--bins", String(length));
    chart.replaceChildren(...bins.map((bin) => {
      const button = node("button", "", "chart-bin");
      button.type = "button";
      button.dataset.start = String(bin.start);
      const info = Object.keys(KINDS).filter((key) => bin.kinds[key]).map((key) => KINDS[key][1] + " " + bin.kinds[key]);
      const description = periodLabel([bin.start, bin.end]) + ": " + bin.total + (bin.total === 1 ? " update" : " updates") + (info.length ? " (" + info.join(", ") + ")" : "");
      button.setAttribute("aria-label", description);
      button.title = description;
      button.disabled = bin.total === 0;
      Object.keys(KINDS).forEach((kind) => {
        if (!bin.kinds[kind]) return;
        const band = node("span", "", "chart-segment kind-" + kind);
        band.style.height = (100 * bin.kinds[kind] / scale) + "%";
        band.setAttribute("aria-hidden", "true");
        button.append(band);
      });
      button.addEventListener("click", () => {
        state.window = state.window?.[0] === bin.start ? null : [bin.start, bin.end];
        state.historyLimit = 12;
        paintWindow();
        renderHistory();
      });
      return button;
    }));
    $("chart-labels").replaceChildren(node("span", shortFormat.format(start)), node("span", shortFormat.format(end - DAY)));
    paintWindow();
  }
  function renderHistory() {
    const period = state.window || bounds();
    const list = filtered(period);
    $("activity-summary").textContent = (list.length ? number.format(list.length) + (list.length === 1 ? " update" : " updates") : "No matching updates") + " · " + periodLabel(period);
    $("activity-history").replaceChildren(...list.slice(0, state.historyLimit).map((item) => {
      const li = node("li");
      const body = node("div");
      const meta = node("span", "", "activity-muted");
      meta.append(item.actor, " · ", stamp(item.at));
      body.append(label(item.title, item.url), meta);
      li.append(node("span", KINDS[item.kind][0], "activity-kind kind-" + item.kind), body);
      return li;
    }));
    $("show-history").hidden = list.length <= state.historyLimit;
  }
  function renderDirectory(which) {
    const names = which === "contributor";
    const list = names ? state.data.contributors : state.data.forks;
    const query = $(which + "-search").value.trim().toLowerCase();
    const results = list.filter((item) => (names ? item.login : item.name).toLowerCase().includes(query));
    $(which + "-summary").textContent = results.length ? number.format(results.length) + (query ? " matching" : " listed") : query ? "No matches for that search." : names ? "No named contributors in this snapshot." : "No public direct forks in this snapshot.";
    $(which + "-list").replaceChildren(...results.slice(0, names ? state.contributorLimit : state.forkLimit).map((item) => {
      const li = node("li");
      const who = node("span");
      who.append(label(names ? item.login : item.name, item.url));
      if (!names) {
        const changed = node("span", "Last push / creation ", "activity-muted");
        changed.append(stamp(item.updatedAt));
        who.append(changed);
      }
      const meta = names ? node("span", number.format(item.commits) + (item.commits === 1 ? " commit" : " commits"), "activity-muted") : node("span", "Created ", "activity-muted");
      if (!names) meta.append(stamp(item.createdAt));
      li.append(who, meta);
      return li;
    }));
    $(names ? "show-contributors" : "show-forks").hidden = results.length <= (names ? state.contributorLimit : state.forkLimit);
  }
  function renderData() {
    const data = state.data;
    $("activity-overview").hidden = false;
    $("metric-activity").textContent = number.format(data.activity.length);
    $("metric-contributors").textContent = number.format(data.contributors.length);
    $("metric-forks").textContent = number.format(data.forks.length);
    $("anonymous-count").textContent = data.anonymousCommits ? number.format(data.anonymousCommits) + (data.anonymousCommits === 1 ? " commit without named attribution" : " commits without named attribution") : "";
    $("coverage-details").replaceChildren(...Object.entries(SOURCES).flatMap(([key, name]) => [node("dt", name), node("dd", data.coverage[key])]));
    $("coverage-panel").open = data.partial;
    state.window = null;
    state.historyLimit = state.contributorLimit = state.forkLimit = 12;
    renderChart();
    renderHistory();
    renderDirectory("contributor");
    renderDirectory("fork");
  }
  function source(mode, heading, info) {
    $("source-panel").dataset.mode = mode;
    $("source-mode").textContent = heading;
    $("source-status").textContent = info;
    const data = state.data;
    $("snapshot-meta").hidden = !data;
    $("snapshot-scope").hidden = !data;
    if (!data) return;
    $("snapshot-fetch-label").textContent = PREVIEW ? "Example snapshot time" : "Last successful snapshot";
    $("source-age").replaceChildren(stamp(data.fetchedAt, true));
    const dates = $("snapshot-span");
    if (data.recordDates) {
      const [first, last] = data.recordDates;
      dates.replaceChildren(stamp(first));
      if (Math.floor(first / DAY) !== Math.floor(last / DAY)) dates.append(" to ", stamp(last));
    } else {
      dates.textContent = "No dated records";
    }
    $("snapshot-scope").textContent = data.partial
      ? "Dates of available activity and fork records only. Some sources have limited coverage."
      : "Dates of available activity and fork records, regardless of the timeline filters. Not a complete audit log.";
  }
  async function refresh() {
    if (loading || PREVIEW) return;
    loading = true;
    const refreshButton = $("refresh-snapshot");
    refreshButton.disabled = true;
    source("pending", "Repository snapshot", "Checking for the latest published snapshot…");
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(new URL("assets/repo-activity.json", window.location.href), { cache: "no-store", credentials: "omit", redirect: "error", signal: controller.signal });
      if (response.status === 404) {
        if (!state.data) source("unavailable", "Snapshot not available", "No public repository snapshot has been published yet.");
        else source("stale", "Showing the previous snapshot", "A newer snapshot is not available. The previous view remains open.");
        return;
      }
      if (!response.ok) throw new Error("Snapshot request failed");
      state.data = snapshot(await response.json());
      renderData();
      const old = Date.now() - state.data.fetchedAt > 2 * DAY;
      const partial = state.data.partial;
      source(partial ? "partial" : old ? "stale" : "ready",
        partial ? "Limited coverage" : old ? "Older snapshot" : "Public GitHub snapshot",
        state.data.repository + (partial ? " · Some coverage is limited; see details below." : " · These numbers are not live.") + (old ? " The snapshot is more than two days old." : ""));
    } catch {
      if (state.data) source("stale", "Showing the previous snapshot", "The update could not be read. The previous view remains open.");
      else source("unavailable", "Snapshot unavailable", "The public snapshot could not be read. Refresh to try again.");
    } finally {
      window.clearTimeout(timer);
      refreshButton.disabled = false;
      loading = false;
    }
  }

  for (const control of ["activity-range", "activity-kind"]) $(control).addEventListener("change", () => {
    state.window = null;
    state.historyLimit = 12;
    renderChart();
    renderHistory();
  });
  $("clear-window").addEventListener("click", () => {
    state.window = null;
    state.historyLimit = 12;
    paintWindow();
    renderHistory();
    $("activity-range").focus();
  });
  $("show-history").addEventListener("click", () => { state.historyLimit += 12; renderHistory(); });
  $("contributor-search").addEventListener("input", () => { state.contributorLimit = 12; renderDirectory("contributor"); });
  $("fork-search").addEventListener("input", () => { state.forkLimit = 12; renderDirectory("fork"); });
  $("show-contributors").addEventListener("click", () => { state.contributorLimit += 12; renderDirectory("contributor"); });
  $("show-forks").addEventListener("click", () => { state.forkLimit += 12; renderDirectory("fork"); });
  $("refresh-snapshot").addEventListener("click", refresh);

  if (PREVIEW) {
    state.data = snapshot(demoSnapshot());
    source("demo", "Fictional preview", "These example records are not from GitHub. Open a hosted copy after launch to read a published repository snapshot.");
    renderData();
  } else {
    $("refresh-snapshot").hidden = false;
    refresh();
  }
})();
