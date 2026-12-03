const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor() {
    this.value = "";
    this.children = [];
    this.dataset = {};
    this.style = {};
  }
  get options() { return this.children; }
  append(...items) { this.children.push(...items); }
  add(item) { this.append(item); }
  replaceChildren(...items) { this.children = items; }
  insertCell() { const cell = new Element(); this.append(cell); return cell; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener() {}
  querySelectorAll() { return []; }
  focus() {}
  reset() {}
}

const html = fs.readFileSync("web/field_plan.html", "utf8");
const nodes = new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(match => [match[1], new Element()]));
const byId = id => {
  assert(nodes.has(id), `Missing HTML ID: ${id}`);
  return nodes.get(id);
};
for (const [id, keys] of Object.entries({
  "plan-form": ["before", "after", "date_before", "date_after", "budget_min"],
  "fieldwork-visit": ["verdict", "note"],
  "fieldwork-shift": ["operator", "date", "work_minutes", "walking_minutes"],
  "fieldwork-sample": ["seed", "size"],
})) {
  const fields = new Map(keys.map(key => [key, new Element()]));
  if (id === "plan-form") for (const key of ["before", "after"]) fields.get(key).files = [];
  byId(id).elements = {namedItem: key => fields.get(key)};
}
for (const [id, values] of Object.entries({
  strategy: ["time_aware", "priority_only", "without_coverage"],
  "fieldwork-arm": ["time_aware", "priority_only", "practice", "without_coverage"],
  "map-layer": ["", "before", "after"],
})) {
  for (const value of values) byId(id).append({value});
}

const planId = "a".repeat(32);
const caseKey = "before:A-01";
const arm = () => ({
  visits: {}, audit_visits: {}, sample: null, shift: null,
  metrics: {confirmed: 0, findings_per_hour: null, critical_missed: null, critical_unknown: 0, audit_confirmed: 0},
});
const strategy = {visits: [{id: "A-01", block: "A", arrival_minutes: 1}], required_unvisited: [], minutes: 4};
const plan = {
  id: planId, name: "Simulasi", demo: true, dates: ["2026-01-10", "2026-03-10"],
  settings: {budget_min: 13}, paths: [], start: [110, -2], route_mode: "network",
  survey_sources: {before: {name: "Survei uji awal", survey_id: planId}},
  plans: {time_aware: strategy, priority_only: strategy, without_coverage: strategy},
  points: {features: [{properties: {case_key: caseKey, id: "A-01", block: "A", status: "changed",
    area_before_m2: 20, area_after_m2: 9, priority: 0.55, change_pct: -55},
  geometry: {type: "Point", coordinates: [110.001, -2]}}]},
  fieldwork: {inventory: {}, arms: {practice: arm(), time_aware: arm(), priority_only: arm(), without_coverage: arm()}},
};
const endpoint = "/api/field-plan/" + planId;
async function fetch(url, options = {}) {
  let data;
  if (url === "/api/projects") data = {projects: []};
  else if (url === "/api/field-plan") data = {plans: [plan]};
  else if (url === "/api/field-plan/demo" || url === endpoint) data = plan;
  else if (url === "/api/surveys/" + planId + "/preview_georef.json") {
    data = {corners: [[110, -2], [110.01, -2], [110, -2.01], [110.01, -2.01]]};
  }
  else if (url === endpoint + "/visits") {
    const body = JSON.parse(options.body);
    assert.equal(body.arm, "practice");
    assert.equal(body.case_key, caseKey);
    assert.equal(body.verdict, "confirmed");
    plan.fieldwork.inventory[caseKey] = {status: body.verdict, observations: 1};
    plan.fieldwork.arms.practice.visits[caseKey] = {...body, revision: 1};
    plan.fieldwork.arms.practice.metrics.confirmed = 1;
    data = plan.fieldwork;
  } else throw Error(`Unexpected request ${url}`);
  return {ok: true, json: async () => structuredClone(data)};
}

const context = vm.createContext({
  document: {getElementById: byId, createElement: () => new Element()},
  Option: class { constructor(text, value) { this.textContent = text; this.value = value; } },
  ResizeObserver: class { observe() {} },
  Image: class { async decode() {} },
  fetch, Intl, URLSearchParams, window: {}, console,
});
byId("plan-map").clientWidth = 0;
for (const file of ["web/field_work.js", "web/field_plan.js"]) vm.runInContext(fs.readFileSync(file, "utf8"), context);

(async () => {
  await byId("demo").onclick();
  assert.equal(byId("plan-results").hidden, false);
  assert.equal(byId("plan-setup").hidden, true);
  assert.equal(byId("tab-map")["aria-selected"], "true");
  assert.equal(byId("map-layer").options[2].disabled, true);
  byId("map-layer").value = "before";
  await byId("map-layer").onchange();
  assert.equal(byId("map-layer-status").textContent, "Survei uji awal");
  byId("tab-map").onkeydown({key: "ArrowRight", preventDefault() {}});
  assert.equal(byId("panel-inventory").hidden, false);
  byId("fieldwork-arm").value = "practice";
  byId("fieldwork-arm").onchange();
  byId("cases").children[0].children.at(-1).children[1].onclick();
  assert.equal(byId("panel-fieldwork").hidden, false);
  assert.match(byId("visit-title").textContent, /A-01/);
  byId("fieldwork-visit").elements.namedItem("verdict").value = "confirmed";
  byId("fieldwork-visit").onsubmit({preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));
  assert.match(byId("fieldwork-message").textContent, /tersimpan/);
  assert.equal(byId("cases").children[0].children.at(-1).children[0], "Perubahan terkonfirmasi");
  byId("saved-plan").value = planId;
  byId("open-plan-form").onsubmit({preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));
  assert.match(byId("inventory-counts").textContent, /1 terverifikasi/);
  assert.equal(byId("fieldwork-export").href, endpoint + "/export");
  console.log("PASS: demo, fieldwork arm, save, inventory update, reopen and log export link.");
})().catch(error => { console.error(error); process.exitCode = 1; });
