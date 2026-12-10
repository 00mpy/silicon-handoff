"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const source = byId("bench-source");
  const snapshot = byId("bench-snapshot-date");
  const coverage = byId("bench-coverage");
  const filters = byId("bench-filters");
  const count = byId("bench-count");
  const view = byId("bench-runs");
  const model = byId("bench-model");
  const engine = byId("bench-engine");
  const scenario = byId("bench-scenario");
  const status = byId("bench-state");
  const labels = Object.freeze({
    planned: "Scheduled", unsupported: "Unsupported", measured: "Measured",
    partial: "Partial", failed: "Failed", invalid: "Invalid"
  });
  const models = Object.freeze({
    "bonsai-ptq1": "Bonsai 2.5 27B PTQ1_0", "bonsai-ptq1-mtp": "Bonsai 2.5 27B PTQ1_0 · official MTP",
    "bonsai-q2": "Bonsai 2.5 27B Q2_0", "bonsai-q2-mtp": "Bonsai 2.5 27B Q2_0 · official MTP",
    "qwen-iq2-s": "Qwen3.8 27B UD-IQ2_S", "qwen-iq2-xs": "Qwen3.8 27B UD-IQ2_XS",
    "qwen-iq2-xxs": "Qwen3.8 27B UD-IQ2_XXS"
  });
  const devices = Object.freeze({
    none: "None", cpu: "CPU", arc: "Arc GPU", gpu: "Arc GPU", mixed: "CPU/Arc split",
    npu: "NPU", sycl: "SYCL", auto: "Auto"
  });
  const key = (value) => typeof value === "string" && /^[A-Za-z0-9_+\-]{1,60}$/.test(value) ? value : "";
  const deviceName = (value) => Object.hasOwn(devices, value) ? devices[value] : value;
  const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
  const numeric = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0;
  const renderNumber = (value) => numeric(value) ? number.format(value) : "Not recorded";
  const localDate = (value) => {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T.*Z$/.test(value)) return "";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : date.toISOString().replace("T", " ").slice(0, 16) + " UTC";
  };
  const tag = (name, text, parent, className) => {
    const element = document.createElement(name);
    if (text) element.textContent = text;
    if (className) element.className = className;
    parent.append(element);
    return element;
  };

  function rowFrom(value) {
    if (!value || typeof value !== "object" || !Object.hasOwn(labels, value.state) ||
      !Object.hasOwn(models, value.model_id) || !key(value.suite) || !key(value.case_id)) return null;
    return {
      name: models[value.model_id], model: value.model_id, suite: value.suite,
      scenario: value.suite === "review" ? "Review handoff" : "Raw generation",
      caseId: value.case_id, requested: value.config || {}, actual: value.actual || {},
      cohort: Number.isSafeInteger(value.cohort) && value.cohort > 0 ? value.cohort : null,
      fixture: value.test_kind === "synthetic-review-fixture",
      state: value.state, repetitions: value.repetitions || {}, timings: value.timings || {},
      quality: value.quality || {}, reasons: Array.isArray(value.reasons) ? value.reasons.filter(key) : []
    };
  }

  function setOptions(select, pairs) {
    [...new Map(pairs).entries()].sort((a, b) => a[1].localeCompare(b[1]))
      .forEach(([value, label]) => {
        const item = tag("option", label, select);
        item.value = value;
      });
  }

  function displayValue(value, name) {
    if (typeof value === "boolean") return value ? "on" : "off";
    if (numeric(value)) return renderNumber(value);
    if (!key(value)) return "";
    return ["Generation", "Ranking"].includes(name) ? deviceName(value) : value;
  }

  function describe(route, fields) {
    return fields.map(([name, field]) => [name, displayValue(route[field], name)])
      .filter(([, value]) => value).map(([name, value]) => name + ": " + value).join(" · ") || "Not recorded";
  }

  function metric(stat, scale = 1, unit = "") {
    if (!stat || !numeric(stat.median) || !Number.isInteger(stat.n) || stat.n < 1) return "Not recorded";
    const fmt = (value) => number.format(value * scale) + unit;
    const middle = fmt(stat.median);
    const range = numeric(stat.min) && numeric(stat.max) && stat.min < stat.max
      ? "; " + fmt(stat.min) + " – " + fmt(stat.max) : "";
    return middle + " (" + stat.n + " valid" + range + ")";
  }

  function showCard(row) {
    const card = tag("article", "", view, "run-card");
    tag("h3", row.name, card);
    const pill = tag("p", labels[row.state], card, "run-state");
    pill.dataset.state = row.state;
    tag("p", row.scenario + " · case " + row.caseId, card);
    const route = [["Generation", "device"], ["NPU", "npu"], ["Graph", "knowledge"]];
    const build = [["GPU layers", "gpu_layers"], ["Context", "context"], ["Threads", "threads"], ["MTP", "spec"]];
    tag("p", "Requested: " + describe(row.requested, route), card, "bench-run-detail");
    tag("p", "Actual: " + describe(row.actual, route), card, "bench-run-detail");
    const evidence = [["Ranking", "ranking_device"], ["MTP observed", "mtp"],
      ["GPU backend", "gpu_backend"], ["GPU layers offloaded", "gpu_layers_offloaded"],
      ["GPU layers total", "gpu_layers_total"], ["Warm model", "warm_model"], ["Fresh prompt", "fresh_prompt"]];
    if (evidence.some(([, field]) => displayValue(row.actual[field], field))) {
      tag("p", describe(row.actual, evidence), card, "bench-run-detail");
    }
    if (build.some(([, field]) => displayValue(row.requested[field], field))) {
      tag("p", describe(row.requested, build), card, "bench-run-detail");
    }
    const r = row.repetitions;
    if (numeric(r.measured) && numeric(r.total)) {
      tag("p", renderNumber(r.measured) + " of " + renderNumber(r.total) + " repetitions measured", card, "bench-run-detail");
      const other = ["failed", "unsupported", "invalid"].filter((state) => numeric(r[state]) && r[state] > 0);
      if (other.length) tag("p", other.map((state) => renderNumber(r[state]) + " " + state).join(" · "), card, "bench-run-detail");
    }
    if (row.state === "measured" || row.state === "partial") {
      const t = row.timings;
      const values = [
        ["Quality score", metric(row.quality.score, 100, "%")],
        ["Median whole job", row.suite === "review" ? metric(t.total_ms, 0.001, " s") : metric(t.wall_seconds, 1, " s")],
        ["Median first token", metric(t.ttft_seconds, 1, " s")],
        ["Prompt tok/s", metric(t.prompt_tokens_per_second)],
        ["Output tok/s", metric(t.decode_tokens_per_second)],
        ["Draft acceptance", metric(t.draft_acceptance_pct, 1, "%")]
      ];
      if (row.suite === "review") {
        [["Median before model", t.until_model_ms], ["Median ranking", t.rank_ms],
          ["Median knowledge lookup", t.knowledge_lookup_ms]].forEach(([name, stat]) => {
          if (stat && numeric(stat.median) && stat.n > 0) values.push([name, metric(stat, 0.001, " s")]);
        });
      }
      const dl = tag("dl", "", card);
      values.forEach(([name, val]) => {
        const group = tag("div", "", dl);
        tag("dt", name, group);
        tag("dd", val, group);
      });
    }
    if (row.fixture || row.cohort) {
      const evidenceType = row.fixture ? "Synthetic review fixture" : "Reference prompts";
      tag("p", evidenceType + (row.cohort ? "; measurement cohort " + row.cohort : "") + ".", card, "bench-run-detail");
    }
    if (row.reasons.length) tag("p", "Status codes: " + row.reasons.join(", "), card, "bench-run-detail");
  }

  async function boot() {
    try {
      const response = await fetch("assets/benchmark-results.json", {credentials: "omit"});
      if (!response.ok) throw new Error("Snapshot unavailable");
      const data = await response.json();
      if (data?.schema_version !== 1 || data.report_type !== "warm-benchmark" ||
        !Array.isArray(data.rows) || data.rows.length > 5000) throw new Error("Unsupported snapshot");
      const rows = data.rows.map(rowFrom).filter(Boolean);
      if (rows.length !== data.rows.length) throw new Error("Unverified snapshot structure");
      const date = localDate(data.updated_utc);
      if (date) {
        snapshot.hidden = false;
        snapshot.textContent = "Report generated " + date + ". This is not the date every test ran.";
      }
      const c = data.coverage;
      const isCount = (value) => Number.isSafeInteger(value) && value >= 0;
      if (c && [c.measured, c.failed, c.unsupported, c.invalid].every(isCount)) {
        const cells = [[c.measured, "verified warm trials"], [c.failed, "failed"],
          [c.unsupported, "unsupported"], [c.invalid, "invalid"]];
        const plan = c.planned_trials;
        if (plan && [plan.planned, plan.plan_records_observed].every(isCount)) {
          cells.unshift([plan.plan_records_observed, "of " + renderNumber(plan.planned) + " planned trials recorded"]);
        }
        if (isCount(c.conflicting_trials) && c.conflicting_trials > 0) cells.push([c.conflicting_trials, "conflicting trials excluded"]);
        coverage.textContent = cells.map(([value, label]) => renderNumber(value) + " " + label).join(" · ") + ".";
        coverage.hidden = false;
      }
      if (!rows.length) return;
      const measured = rows.filter((item) => item.state === "measured" || item.state === "partial").length;
      source.textContent = measured
        ? renderNumber(measured) + " case rows with valid samples in this reviewed snapshot."
        : "This snapshot has no verified local timing samples.";
      const configFields = [["Generation", "device"], ["Context", "context"], ["Threads", "threads"],
        ["GPU layers", "gpu_layers"], ["MTP", "spec"], ["NPU", "npu"], ["Graph", "knowledge"]];
      const configKey = (row) => configFields.map(([name, field]) => displayValue(row.requested[field], name)).join("|");
      const configLabel = (row) => describe(row.requested, configFields);
      setOptions(model, rows.map((item) => [item.model, item.name]));
      setOptions(engine, rows.map((item) => [configKey(item), configLabel(item)]));
      setOptions(scenario, rows.map((item) => [item.suite, item.scenario]));
      setOptions(status, rows.map((item) => [item.state, labels[item.state]]));
      filters.hidden = false;
      count.hidden = false;
      const update = () => {
        const matching = rows.filter((item) =>
          (!model.value || item.model === model.value) &&
          (!engine.value || configKey(item) === engine.value) &&
          (!scenario.value || item.suite === scenario.value) &&
          (!status.value || item.state === status.value));
        view.replaceChildren();
        matching.slice(0, 100).forEach(showCard);
        count.textContent = matching.length > 100
          ? "First 100 of " + renderNumber(matching.length) + " matching rows. Filter further to see a smaller group."
          : matching.length ? renderNumber(matching.length) + " of " + renderNumber(rows.length) + " case rows shown."
          : "No case rows match these filters.";
      };
      [model, engine, scenario, status].forEach((select) => select.addEventListener("change", update));
      update();
    } catch {
      source.textContent = "The local snapshot could not be loaded. The independent reference and test plan below are still available.";
    }
  }

  boot();
})();
