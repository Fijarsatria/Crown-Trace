"use strict";

const FieldWork = (() => {
  const labels = {
    pending: "Menunggu pemeriksaan",
    confirmed: "Perubahan terkonfirmasi",
    unchanged: "Tidak ditemukan perubahan",
    inconclusive: "Belum dapat dipastikan",
    inaccessible: "Tidak dapat dijangkau",
    conflict: "Temuan berbeda, perlu ditinjau",
  };
  const armLabels = {
    practice: "Praktik kebun saat ini",
    priority_only: "Skor prioritas",
    time_aware: "Prioritas per menit",
    without_coverage: "Kontrol tanpa filter cakupan",
  };
  const element = id => document.getElementById(id);
  const arm = element("fieldwork-arm");
  const visit = element("fieldwork-visit");
  const shift = element("fieldwork-shift");
  const sample = element("fieldwork-sample");
  const select = element("verification-filter");
  let plan, selected, refresh, notify, request, busy = false, cases = new Map();

  function status(caseKey) {
    return plan?.fieldwork.inventory[caseKey]?.status || "pending";
  }

  function message(content, error = false) {
    element("fieldwork-message").textContent = content;
    element("fieldwork-message").dataset.error = error;
  }

  function edit(caseKey, strategy = arm.value, kind = "visits") {
    if (busy || !cases.has(caseKey)) return;
    arm.value = strategy;
    selected = {caseKey, kind};
    message("");
    render();
    refresh.showVerification();
    element("visit-title").focus();
  }

  function button(label, handler) {
    const node = document.createElement("button");
    node.type = "button";
    node.className = "plan-action";
    node.textContent = label;
    node.onclick = handler;
    return node;
  }

  function cell(row, caseKey, strategy) {
    const td = row.insertCell();
    td.append(labels[status(caseKey)]);
    if (cases.has(caseKey)) td.append(button("Catat hasil", () => edit(caseKey, strategy ?? arm.value)));
    return row;
  }

  function count() {
    const statuses = Object.values(plan.fieldwork.inventory).map(item => item.status);
    const closed = statuses.filter(value => value === "confirmed" || value === "unchanged").length;
    element("inventory-counts").textContent = `${closed} terverifikasi · ${cases.size - statuses.length} menunggu pemeriksaan · ${statuses.length - closed} perlu tindak lanjut`;
  }

  function render() {
    const current = plan.fieldwork.arms[arm.value];
    const stored = current.shift;
    for (const key of ["operator", "date", "work_minutes", "walking_minutes"]) {
      shift.elements.namedItem(key).value = stored?.[key] ?? (key === "date" ? plan.dates[1] : "");
    }
    element("fieldwork-audit").hidden = arm.value === "practice";
    const draw = current.sample;
    sample.hidden = Boolean(draw);
    element("sample-context").textContent = draw ?
      `${draw.case_keys.length} dari ${draw.population} tajuk di luar rute · Seed ${draw.seed}` : "";
    element("sample-cases").replaceChildren(...(draw?.case_keys || []).map(key => {
      const item = document.createElement("li");
      const outcome = current.audit_visits[key]?.verdict || "pending";
      item.append(button(`${cases.get(key).id} · ${labels[outcome]}`, () => edit(key, arm.value, "audit_visits")));
      return item;
    }));
    visit.hidden = element("visit-fields").disabled = !selected;
    element("fieldwork-empty").hidden = Boolean(selected);
    const active = selected ? current[selected.kind][selected.caseKey] : null;
    const title = selected ? cases.get(selected.caseKey).id : "";
    element("visit-title").textContent = selected ?
      `${selected.kind === "audit_visits" ? "Audit" : "Inspeksi"} tajuk ${title}` : "Pilih tajuk dari tabel";
    visit.elements.namedItem("verdict").value = active?.verdict ?? "";
    visit.elements.namedItem("note").value = active?.note ?? "";
    visit.dataset.revision = active?.revision ?? 0;
    shift.dataset.revision = stored?.revision ?? 0;
    count();
    element("fieldwork-metrics").replaceChildren(...Object.entries(armLabels).filter(([key]) =>
      plan.fieldwork.arms[key]).map(([key, label]) => {
      const run = plan.fieldwork.arms[key];
      return refresh.row([
        label, refresh.num(run.metrics.confirmed), refresh.num(run.metrics.findings_per_hour),
        refresh.num(run.shift?.walking_minutes), refresh.num(run.metrics.critical_missed),
        refresh.num(run.metrics.critical_unknown), refresh.num(run.metrics.audit_confirmed),
      ]);
    }));
  }

  function attach(data, options) {
    plan = data;
    refresh = options;
    request = options.request;
    notify = options.notify;
    cases = new Map(data.points.features.map(point => [point.properties.case_key, point.properties]));
    selected = null;
    for (const item of arm.options) item.disabled = item.hidden = !data.fieldwork.arms[item.value];
    arm.value = data.fieldwork.arms.time_aware ? "time_aware" : "priority_only";
    sample.reset();
    message("");
    element("fieldwork-export").href = `/api/field-plan/${plan.id}/export`;
    render();
  }

  async function save(action, values, success) {
    if (busy || !plan) return;
    busy = true;
    notify(true);
    const controls = [arm, ...element("fieldwork").querySelectorAll('button[type="submit"]')];
    controls.forEach(control => { control.disabled = true; });
    try {
      plan.fieldwork = await request(`/api/field-plan/${plan.id}/${action}`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...values, arm: arm.value}),
      });
      render();
      refresh.changed();
      message(success);
    } catch (error) {
      message(error.message, true);
    } finally {
      controls.forEach(control => { control.disabled = false; });
      notify(false);
      busy = false;
    }
  }

  arm.onchange = () => {
    selected = null;
    sample.reset();
    message("");
    render();
  };
  visit.onsubmit = event => {
    event.preventDefault();
    if (!selected) return;
    save(selected.kind, {case_key: selected.caseKey, revision: Number(visit.dataset.revision),
      verdict: visit.elements.namedItem("verdict").value, note: visit.elements.namedItem("note").value},
    "Hasil pemeriksaan tersimpan di inventaris.");
  };
  shift.onsubmit = event => {
    event.preventDefault();
    const get = key => shift.elements.namedItem(key);
    save("shift", {date: get("date").value, operator: get("operator").value,
      work_minutes: get("work_minutes").valueAsNumber, walking_minutes: get("walking_minutes").valueAsNumber,
      revision: Number(shift.dataset.revision)}, "Durasi giliran tersimpan.");
  };
  sample.onsubmit = event => {
    event.preventDefault();
    save("sample", {seed: sample.elements.namedItem("seed").value, size: sample.elements.namedItem("size").valueAsNumber},
      "Sampel ditetapkan. Pilih ID untuk mencatat hasil audit.");
  };
  for (const [value, label] of Object.entries(labels)) select.add(new Option(label, value));

  return {attach, cell, edit, label: caseKey => labels[status(caseKey)], status,
    entry: caseKey => plan.fieldwork.inventory[caseKey]};
})();
